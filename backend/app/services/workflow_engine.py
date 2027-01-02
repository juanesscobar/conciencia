"""Workflow Engine — ejecuta steps declarativos (secuenciales o en paralelo).

Cada step puede:
- requerir un agente (por id) o capabilities (matching posterior)
- ser un BLOQUE PARALELO: `{"name": ..., "parallel": true, "steps": [...]}`
  → los children corren concurrentemente (fan-out) y el bloque espera a todos
  (fan-in). El output agrega los resultados; si un child falla, el bloque
  falla pero conserva los outputs parciales.
- resolver agentes DENTRO de un team (team_id) antes que el registry global
- forzar runtime en el matching (step.runtime)
- requerir aprobación humana (approval: true → status waiting_approval)

Observabilidad (Fase H): cada ejecución produce un timeline estructurado en
`run.events` [{ts, type, step, agent, runtime, provider, model, tokens, cost,
duration_ms, actions, tool_calls, error}] y `step_results` enriquecidos con
tokens/runtime/provider/model/duration — un operador entiende exactamente qué
hizo la misión (DoD Phase H).

Nota (paralelismo + SQLAlchemy): cada child corre en su PROPIA sesión ligada
al mismo bind del engine (los threads no comparten sesión). Limitación: en
SQLite in-memory cada conexión vería una DB vacía; tests y dev usan archivo
(test.db / missioncontrol.db), prod usa Postgres → OK.
"""

import copy
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, sessionmaker

from app.models.workflow import Workflow, WorkflowRun, start_run

log = logging.getLogger("workflows")


def execute_workflow(db: Session, workflow_id: str, run_id: str | None = None,
                     team_id: str | None = None,
                     harness_id: str | None = None,
                     mission_ctx: Optional[dict] = None,
                     agent_pool: Optional[List[str]] = None,
                     actor=None,
                     authorization_actor=None,
                     budget_reservation_id: Optional[str] = None,
                     mission_id=None,
                     mission_run_id=None,
                     approval_policy: Optional[dict] = None) -> WorkflowRun:
    """Ejecuta un workflow sincrónicamente (o continúa un run existente).

    team_id: contexto de team para resolver steps por capabilities dentro del
    team primero (Fase F — Mission coordina agentes de un team).
    harness_id: Harness versionado que formaliza CÓMO ejecutan los agentes
    (Fase G — instructions/context/tools/guardrails/runtime/output contract).
    agent_pool: IDs de agentes que la misión seleccionó explícitamente — se
    prefieren en el matching por capabilities (después del team, antes del
    registry global).
    """
    wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
    if not wf:
        raise ValueError("Workflow not found")

    harness = _load_harness(db, harness_id)
    if harness_id and not harness:
        raise ValueError(f"harness {harness_id} no encontrado")
    run = db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first() if run_id else None
    if not run:
        run = start_run(db, wf)
        _log_event(run, wf, "workflow_started", step=None)

    steps = wf.definition or []
    # deepcopy: si los dicts internos son los mismos objetos, SQLAlchemy no detecta el cambio JSON
    results = copy.deepcopy(run.step_results or [])

    for idx in range(run.current_step, len(steps)):
        if run.status == "cancelled":
            return run
        if run.status == "paused":
            run.paused_at = datetime.utcnow()
            db.commit()
            return run

        step = steps[idx]
        step_name = step.get("name", f"step_{idx + 1}")
        run.current_step = idx
        db.commit()
        _log_event(run, wf, "step_started", step=step_name, step_index=idx,
                   parallel=bool(step.get("parallel")))

        # approval gate
        if step.get("approval"):
            gate_entry = {
                "step_index": idx,
                "step_name": step_name,
                "status": "waiting_approval",
                "output": None,
                "error": None,
                "cost": 0,
                "approval_token": uuid.uuid4().hex[:16],
            }
            # G3: bind the approval gate to the canonical action of the following
            # step (target, tool identity, canonical parameters -> RFC 8785 digest).
            binding = _propose_gate_authorization(
                db, wf=wf, run=run, gate_index=idx, steps=steps,
                mission_id=mission_id, mission_run_id=mission_run_id,
                actor=actor, budget_reservation_id=budget_reservation_id,
                approval_policy=approval_policy,
            )
            if binding.get("error"):
                gate_entry["status"] = "failed"
                gate_entry["error"] = f"authorization_binding_failed: {binding['error']}"
                results.append(gate_entry)
                run.step_results = results
                run.status = "failed"
                run.error = gate_entry["error"]
                wf.status = "failed"
                wf.error = run.error
                wf.completed_at = datetime.utcnow()
                db.commit()
                _log_event(run, wf, "step_failed", step=step_name, step_index=idx,
                           error=run.error)
                return run
            gate_entry.update(binding)
            results.append(gate_entry)
            run.step_results = results
            run.status = "paused"  # espera aprobación humana
            wf.status = "paused"
            run.paused_at = datetime.utcnow()
            db.commit()
            _log_event(run, wf, "approval_required", step=step_name, step_index=idx)
            log.info(f"workflow {wf.id} pausado en step {idx} ({step_name}) — aprobación requerida")
            return run

        # G3: execution-boundary authorization for steps bound to an approved gate.
        consumed_auth = None
        bound_gate = _bound_gate_for_step(results, idx)
        if bound_gate is not None:
            snapshot, auth_error = _consume_bound_authorization(
                db, wf, steps, idx, bound_gate, authorization_actor, run_id=run.id,
            )
            if auth_error:
                run.status = "failed"
                run.error = f"{step_name}: {auth_error}"
                wf.status = "failed"
                wf.error = run.error
                wf.completed_at = datetime.utcnow()
                db.commit()
                _log_event(run, wf, "step_failed", step=step_name, step_index=idx,
                           error=run.error)
                _log_event(run, wf, "workflow_failed", step=step_name, error=run.error)
                return run
            consumed_auth = snapshot
            # Dispatch the immutable validated snapshot, not live mutable state.
            step = copy.deepcopy(snapshot["action_payload"]["parameters"])
            step_name = step.get("name", step_name)

        # bloque paralelo (fan-out → fan-in)
        if step.get("parallel") and step.get("steps"):
            output, error, cost, children = _run_parallel_block(db, step, wf, team_id, harness, mission_ctx, agent_pool)
            entry = {
                "step_index": idx,
                "step_name": step_name,
                "status": "completed" if not error else "failed",
                "output": output,
                "error": error,
                "cost": cost,
                "parallel": True,
                "children": children,
            }
            _attach_authorization_refs(entry, consumed_auth)
            results.append(entry)
            run.step_results = results
            run.current_step = idx + 1
            if consumed_auth is not None:
                _record_consumed_outcome(db, consumed_auth, error=error, cost=cost)
            if error:
                run.status = "failed"
                run.error = f"{step_name}: {error}"
                wf.status = "failed"
                wf.error = run.error
                wf.completed_at = datetime.utcnow()
                db.commit()
                _log_event(run, wf, "step_failed", step=step_name, step_index=idx,
                           error=run.error, cost=cost)
                _log_event(run, wf, "workflow_failed", step=step_name, error=run.error)
                return run
            _log_event(run, wf, "parallel_completed", step=step_name, step_index=idx,
                       cost=cost, children_ok=sum(1 for c in children if c["status"] == "completed"),
                       children_total=len(children))
            db.commit()
            continue

        # ejecutar el step (si tiene agente o task_text)
        output, error, cost, meta = _run_step(db, step, wf, team_id=team_id, harness=harness,
                                              mission_ctx=mission_ctx, agent_pool=agent_pool)
        entry = {
            "step_index": idx,
            "step_name": step_name,
            "status": "completed" if not error else "failed",
            "output": output,
            "error": error,
            "cost": cost,
        }
        entry.update(meta)
        _attach_authorization_refs(entry, consumed_auth)
        results.append(entry)
        run.step_results = results
        run.current_step = idx + 1
        if consumed_auth is not None:
            _record_consumed_outcome(db, consumed_auth, error=error, cost=cost)
        if error:
            run.status = "failed"
            run.error = f"{step_name}: {error}"
            wf.status = "failed"
            wf.error = run.error
            wf.completed_at = datetime.utcnow()
            db.commit()
            _log_event(run, wf, "step_failed", step=step_name, step_index=idx,
                       error=run.error, cost=cost, **{k: v for k, v in meta.items() if k != "error"})
            _log_event(run, wf, "workflow_failed", step=step_name, error=run.error)
            return run
        _log_event(run, wf, "step_completed", step=step_name, step_index=idx, cost=cost, **meta)
        db.commit()

    run.status = "completed"
    run.completed_at = datetime.utcnow()
    wf.status = "completed"
    wf.completed_at = datetime.utcnow()
    db.commit()
    _log_event(run, wf, "workflow_completed", step=None)
    return run


def _run_step(db: Session, step: dict, wf: Workflow,
              team_id: Optional[str] = None,
              harness: Optional[Any] = None,
              mission_ctx: Optional[dict] = None,
              agent_pool: Optional[List[str]] = None) -> Tuple[Optional[str], Optional[str], float, dict]:
    """Ejecuta un step. Devuelve (output, error, cost, meta_observabilidad).

    Resolución de agente (en orden):
      1. agent_id explícito
      2. capabilities dentro del team (si team_id y el team cubre >= 50%)
      3. capabilities dentro del pool de la misión (si agent_pool)
      4. capabilities global (registry)
    step.runtime (si existe) filtra el matching por runtime.
    harness: Harness versionado (Fase G) que formaliza instructions/context/
    tools/guardrails/runtime/output contract. step.harness_id overridea.
    """
    empty_meta: dict = {"runtime": None, "provider": None, "model": None,
                        "tokens": {}, "duration_ms": None, "simulated": False,
                        "actions": [], "tool_calls": [], "agent_name": None, "agent_id": None}
    if step.get("deterministic") == "workspace.audit":
        try:
            from app.services import scheduler_service as _sch

            audit = _sch._workspace_audit(db)
            meta = {"runtime": "deterministic-workspace", "provider": "none", "model": "deterministic",
                    "tokens": {}, "duration_ms": 0, "simulated": False,
                    "actions": ["workspace.audit"], "tool_calls": [],
                    "agent_name": "workspace-audit", "agent_id": None, "audit": audit}
            return ("workspace audit completed: " + audit["digest"], None, 0.0, meta)
        except Exception as exc:  # noqa: BLE001
            return None, f"workspace audit failed: {type(exc).__name__}: {exc}", 0.0, {
                "runtime": "deterministic-workspace", "provider": "none", "model": "deterministic",
                "tokens": {}, "duration_ms": 0, "simulated": False, "actions": [], "tool_calls": [],
                "agent_name": "workspace-audit", "agent_id": None}
    task_text = step.get("task") or step.get("task_text")
    agent_id = step.get("agent_id")
    runtime_hint = step.get("runtime") or None

    # El override de step debe resolverse antes de cualquier dispatch, incluido WebMCP.
    active_harness = harness
    step_harness_id = step.get("harness_id")
    if step_harness_id and (
        not harness or str(getattr(harness, "id", "")) != str(step_harness_id)
    ):
        active_harness = _load_harness(db, step_harness_id)
        if not active_harness:
            return None, f"harness {step_harness_id} no encontrado", 0.0, empty_meta
    if active_harness and getattr(active_harness, "status", "active") != "active":
        return None, (f"harness '{active_harness.name}' no está activo "
                      f"(status={active_harness.status}) — activalo antes de ejecutar"), 0.0, empty_meta

    # --- Fase K: step WebMCP (tool/adapter — sin agente) ---
    if step.get("webmcp"):
        policy_error = _tool_policy_error(active_harness, "webmcp")
        if policy_error:
            return None, policy_error, 0.0, empty_meta
        return _run_webmcp_step(db, step)

    # Capability matching: team primero, registry global como fallback.
    # - required_capabilities (duro): sin agente → error (steps explícitos)
    # - capabilities (blando, default workflows): sin agente → declarativo
    hard_caps = step.get("required_capabilities")
    soft_caps = step.get("capabilities") if not hard_caps else None
    if not agent_id and (hard_caps or soft_caps):
        caps = hard_caps or soft_caps
        best = None
        if team_id:
            from app.services import team_service

            best = team_service.best_agent_in_team(
                db,
                team_id=team_id,
                required_capabilities=caps,
                runtime=runtime_hint,
            )
        if not best:
            from app.services.capability_matching import match_agents, best_agent

            if agent_pool:
                pool = set(agent_pool)
                for cand in match_agents(db, required_capabilities=caps, runtime=runtime_hint, min_score=50):
                    if cand["agent_id"] in pool:
                        best = cand
                        break
            if not best:
                best = best_agent(db, required_capabilities=caps, runtime=runtime_hint)
        if not best:
            if hard_caps:
                return None, f"No hay agente que cubra >=50% de {hard_caps}", 0.0, empty_meta
            return f"[{step.get('name','step')}] sin agente disponible (declarativo)", None, 0.0, empty_meta
        agent_id = best["agent_id"]

    if not task_text and not agent_id:
        return f"[{step.get('name','step')}] sin ejecución (declarativo)", None, 0.0, empty_meta

    if not agent_id:
        return None, "step define task pero no agent_id (capability matching pendiente)", 0.0, empty_meta

    # ejecutar vía adapter del agente
    from app.models.agent import Agent
    from app.adapters.registry import get_adapter
    from app.adapters.base import AgentIdentity
    from app.services.agent_soul import load_agent_persona

    agent = db.query(Agent).filter(Agent.id == uuid.UUID(str(agent_id))).first()
    if not agent:
        return None, f"agent {agent_id} no encontrado", 0.0, empty_meta

    runtime = getattr(agent, "runtime", "generic")
    runtime_name = runtime.value if hasattr(runtime, "value") else runtime
    adapter = get_adapter(runtime_name)
    if not adapter:
        return None, f"runtime {runtime_name} sin adapter", 0.0, empty_meta

    provider = getattr(agent, "provider", "deepseek")
    provider_name = provider.value if hasattr(provider, "value") else provider

    identity = AgentIdentity(
        agent_id=str(agent.id), name=agent.name,
        role=agent.role.value if hasattr(agent.role, "value") else str(agent.role),
        runtime=runtime_name, provider=provider_name, model=getattr(agent, "model", None),
        system_prompt=load_agent_persona(agent.role.value) or agent.system_prompt or "",
        capabilities=agent.capabilities or [], config=agent.config or {},
    )

    # --- Fase G: aplicar harness (step-level overridea el de la misión) ---
    final_context = step.get("context")
    if active_harness:
        from app.services import harness_service

        patch, herrors = harness_service.apply_harness(
            active_harness, agent, mission_context=mission_ctx or {}
        )
        if herrors:
            return None, "; ".join(herrors), 0.0, empty_meta
        if patch.get("system_prompt"):
            identity.system_prompt = patch["system_prompt"]
        if patch.get("context"):
            final_context = "\n\n".join(x for x in [final_context, patch["context"]] if x) or None
        identity.config = {**identity.config, **(patch.get("config") or {})}

    start = time.time()
    result = adapter.dispatch_task(identity, task_text, final_context)
    duration_ms = result.duration_ms or int((time.time() - start) * 1000)
    cost = 0.0
    tokens = {}
    if result.usage:
        tokens = {
            "prompt": result.usage.get("prompt_tokens") or 0,
            "completion": result.usage.get("completion_tokens") or 0,
            "total": result.usage.get("total_tokens") or 0,
        }
        if result.usage.get("cost_estimate_usd"):
            cost = float(result.usage["cost_estimate_usd"])

    meta = {
        "runtime": result.runtime or runtime_name,
        "provider": result.provider or provider_name,
        "model": result.model or getattr(agent, "model", None),
        "tokens": tokens,
        "duration_ms": duration_ms,
        "simulated": bool(result.simulated),
        "actions": list(result.meta.get("actions") or []),
        "tool_calls": list(result.meta.get("tool_calls") or []),
        "agent_name": agent.name,
        "agent_id": str(agent.id),
    }
    # Audit §22: provenance del harness usado (id + versión) para receipts
    if active_harness:
        meta["harness_id"] = str(active_harness.id)
        meta["harness_version"] = active_harness.version

    if result.status == "failed":
        return None, result.error, cost, meta

    # --- Fase G: validar output contra el contrato del harness ---
    if active_harness:
        from app.services import harness_service

        vok, verrors = harness_service.validate_output(active_harness, result.output)
        if not vok:
            return None, f"validación de harness ({active_harness.name} v{active_harness.version}): {'; '.join(verrors)}", cost, meta
    return result.output, None, cost, meta


def _run_webmcp_step(db: Session, step: dict) -> Tuple[Optional[str], Optional[str], float, dict]:
    """Ejecuta un step de tipo webmcp: interactúa con una app WebMCP-enabled.

    step.webmcp = {url, actions: [{type, selector, value}, ...], max_actions}
    Devuelve (output=snapshot renderizado, error, cost=0, meta con
    webmcp_evidence: action log + snapshot → evidencia preservada).
    """
    from app.services.webmcp import client as wm, render_snapshot

    spec = step.get("webmcp") or {}
    url = (spec.get("url") or "").strip()
    if not url:
        return None, "step webmcp sin 'url' (app WebMCP-enabled)", 0.0, {
            "runtime": "webmcp", "provider": None, "model": None, "tokens": {},
            "duration_ms": None, "simulated": False,
            "actions": [], "tool_calls": [], "agent_name": None, "agent_id": None,
        }
    actions = spec.get("actions") or []
    if not actions:
        return None, "step webmcp sin 'actions'", 0.0, {}

    start = time.time()
    try:
        evidence = wm.run_script(url, actions)
    except wm.WebMCPError as e:
        return None, f"webmcp: {e}", 0.0, {
            "runtime": "webmcp", "provider": None, "model": None, "tokens": {},
            "duration_ms": int((time.time() - start) * 1000), "simulated": False,
            "actions": [a.get("action") for a in actions],
            "tool_calls": [f"webmcp:{a.get('type')}:{a.get('selector')}" for a in actions],
            "agent_name": None, "agent_id": None,
            "webmcp_evidence": {"url": url, "actions_count": len(actions), "error": str(e)},
        }

    output = render_snapshot(evidence.get("snapshot") or {})
    meta = {
        "runtime": "webmcp", "provider": None, "model": None, "tokens": {},
        "duration_ms": int((time.time() - start) * 1000), "simulated": False,
        "actions": [a.get("action") for a in actions],
        "tool_calls": [f"webmcp:{a.get('type')}:{a.get('selector')}" for a in actions],
        "agent_name": None, "agent_id": None,
        "webmcp_evidence": evidence,
    }
    # acciones fallidas → el step falla (conserva la evidencia parcial)
    failed = [a for a in evidence.get("action_log") or [] if not a.get("ok")]
    if failed:
        err = "; ".join(f"{a['action']}: {a.get('error')}" for a in failed)
        return None, f"webmcp: {err}", 0.0, meta
    return output, None, 0.0, meta


def _load_harness(db: Session, harness_id: Optional[str]):
    """Carga el harness por id; devuelve None si falta o el id es inválido."""
    if not harness_id:
        return None
    from app.services.harness_service import get_harness

    try:
        return get_harness(db, harness_id)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# G3: action authorization binding (approval gate -> canonical action)
# ---------------------------------------------------------------------------

def _tool_identity_for_step(step: dict) -> str:
    """Deterministic tool identity for a workflow step (bound in the digest)."""
    if step.get("webmcp"):
        return "webmcp:" + str((step.get("webmcp") or {}).get("url") or "")
    if step.get("parallel") and step.get("steps"):
        return "parallel_block"
    if step.get("agent_id"):
        return f"agent:{step.get('agent_id')}:runtime:{step.get('runtime') or 'auto'}"
    return f"runtime:{step.get('runtime') or 'capability-matched'}"


def _descriptor_for_step(wf: Workflow, step: dict, index: int) -> dict:
    """Canonical action descriptor for a workflow step (RFC 8785 digestible)."""
    from app.services import authorization_service

    return authorization_service.build_action_descriptor(
        action_type="webmcp_action" if step.get("webmcp") else "agent_step_dispatch",
        tool_identity=_tool_identity_for_step(step),
        target_resource=f"workflow:{wf.id}:step:{index}",
        parameters=copy.deepcopy(step),
        workflow_id=wf.id,
        step_index=index,
    )


def _propose_gate_authorization(
    db: Session,
    *,
    wf: Workflow,
    run: WorkflowRun,
    gate_index: int,
    steps: List[dict],
    mission_id=None,
    mission_run_id=None,
    actor=None,
    budget_reservation_id: Optional[str] = None,
    approval_policy: Optional[dict] = None,
) -> dict:
    """Create the ActionAuthorization bound to the step following the gate.

    Fail-closed: any canonicalization / persistence error returns ``{"error": ...}``
    and the caller fails the run instead of leaving an unbound gate.
    """
    from app.services import approval_service, authorization_service

    bound_idx = gate_index + 1 if gate_index + 1 < len(steps) else None
    if bound_idx is None:
        return {}
    try:
        descriptor = _descriptor_for_step(wf, steps[bound_idx], bound_idx)
        requester = approval_service.normalize_actor(actor) or {
            "id": "system", "username": "system", "role": "system",
        }
        ceiling = steps[bound_idx].get("max_cost")
        ceiling_usd = (
            float(ceiling)
            if isinstance(ceiling, (int, float)) and not isinstance(ceiling, bool)
            else None
        )
        snapshot = dict(approval_policy or {})
        snapshot.setdefault("source", "workflow_gate")
        snapshot["gate_step_index"] = gate_index
        snapshot["bound_step_index"] = bound_idx
        authz = authorization_service.propose_authorization(
            db,
            action_payload=descriptor,
            requesting_actor=requester,
            mission_id=mission_id,
            mission_run_id=mission_run_id,
            workflow_id=wf.id,
            workflow_run_id=run.id,
            step_index=gate_index,
            budget_reservation_id=budget_reservation_id,
            spending_ceiling_usd=ceiling_usd,
            policy_snapshot=snapshot,
            correlation_id=f"wfr:{run.id}:gate:{gate_index}",
        )
        return {
            "authorization_id": authz.id,
            "authorization_digest": authz.payload_digest,
            "authorization_expires_at": (
                authz.expires_at.isoformat() + "Z" if authz.expires_at else None
            ),
            "bound_step_index": bound_idx,
            "bound_target_resource": authz.target_resource,
        }
    except Exception as exc:  # noqa: BLE001 — fail closed, caller fails the run
        return {"error": str(exc)[:300]}


def _bound_gate_for_step(results: List[dict], idx: int) -> Optional[dict]:
    """Return the approved gate entry bound to this step, if any."""
    for r in results or []:
        if r.get("bound_step_index") == idx and r.get("status") == "approved":
            return r
    return None


def _consume_bound_authorization(
    db: Session,
    wf: Workflow,
    steps: List[dict],
    idx: int,
    gate: dict,
    authorization_actor=None,
    run_id: Optional[str] = None,
) -> Tuple[Optional[dict], Optional[str]]:
    """Validate + atomically consume the authorization for the actual dispatch."""
    from app.services import approval_service, authorization_service, execution_service

    auth_id = gate.get("authorization_id")
    if not auth_id:
        return None, "el step está ligado a un gate sin autorización registrada (fail closed)"
    actor = authorization_actor or gate.get("approved_by")
    if not actor:
        return None, "gate aprobado sin actor aprobador registrado"
    descriptor = _descriptor_for_step(wf, steps[idx], idx)
    evidence_ref = f"workflow_run:{run_id}:step:{idx}" if run_id else None
    try:
        snapshot = authorization_service.consume_authorization(
            db,
            auth_id,
            actor=actor,
            dispatch_payload=descriptor,
            action_type=descriptor["action_type"],
            tool_identity=descriptor["tool_identity"],
            target_resource=descriptor["target_resource"],
            evidence_ref=evidence_ref,
        )
    except authorization_service.AuthorizationError as exc:
        return None, f"authorization_denied: {exc}"
    except Exception as exc:  # noqa: BLE001 — storage errors fail closed
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None, f"authorization_unavailable: {exc}"

    # G4: claim + fence the durable execution intent before dispatch
    # (the external call never runs inside the claim transaction).
    intent_id = snapshot.get("execution_intent_id")
    if not intent_id:
        return None, "authorization_consumed_without_execution_intent"
    worker_id = f"workflow_engine:{run_id or wf.id}:{idx}"
    try:
        intent = execution_service.claim_intent(db, intent_id, worker_id)
        fencing_token = intent.fencing_token
        execution_service.mark_dispatching(db, intent_id, worker_id, fencing_token)
    except Exception as exc:  # noqa: BLE001 — fail closed before dispatch
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None, f"execution_intent_unavailable: {exc}"
    snapshot = dict(snapshot)
    snapshot["worker_id"] = worker_id
    snapshot["fencing_token"] = fencing_token
    return snapshot, None


def _attach_authorization_refs(entry: dict, consumed_auth: Optional[dict]) -> None:
    """Persist explicit authorization-to-execution and evidence references."""
    if not consumed_auth:
        return
    entry["authorization_id"] = consumed_auth.get("authorization_id")
    entry["authorization_digest"] = consumed_auth.get("payload_digest")
    entry["execution_intent_id"] = consumed_auth.get("execution_intent_id")
    entry["authorization_execution_state"] = "dispatched"
    entry["evidence_ref"] = f"workflow_run:{consumed_auth.get('workflow_run_id')}:step:{entry.get('step_index')}"


def _record_consumed_outcome(db: Session, consumed_auth: dict, *, error: Optional[str],
                             cost: float) -> None:
    """Record the dispatch outcome through the execution outbox (G4).

    Unknown outcomes preserve uncertainty (intent -> uncertain, authorization
    outcome_unknown, budget reservation -> uncertain, never auto-released).
    """
    from app.services import authorization_service, budget_service, execution_service

    ambiguous = bool(error and budget_service.is_ambiguous_error(error))
    state = "executed" if not error else ("uncertain" if ambiguous else "failed_confirmed")
    intent_id = consumed_auth.get("execution_intent_id")
    worker_id = consumed_auth.get("worker_id")
    fencing_token = consumed_auth.get("fencing_token")
    if intent_id and worker_id is not None and fencing_token is not None:
        try:
            execution_service.record_execution_outcome(
                db,
                intent_id,
                worker_id,
                fencing_token,
                state=state,
                error=error,
                outcome={
                    "status": "completed" if not error else "failed",
                    "cost_usd": float(cost or 0.0),
                },
                actual_cost_usd=float(cost or 0.0) if state == "executed" else None,
            )
        except Exception:  # noqa: BLE001 — outcome recording must not mask step outcome
            log.warning("record_execution_outcome failed for intent %s", intent_id, exc_info=True)
        return

    # Legacy fallback (no durable intent attached): keep G3 behavior.
    auth_id = consumed_auth.get("authorization_id")
    if not auth_id:
        return
    try:
        authorization_service.record_dispatch_outcome(
            db,
            auth_id,
            known=not ambiguous,
            outcome={
                "status": "completed" if not error else "failed",
                "cost_usd": float(cost or 0.0),
            },
            error=error,
        )
        if ambiguous:
            reservation_id = consumed_auth.get("budget_reservation_id")
            if reservation_id:
                try:
                    budget_service.mark_uncertain(
                        db, reservation_id, reason=(error or "ambiguous_provider_outcome")[:200],
                    )
                except Exception:  # noqa: BLE001
                    log.warning("mark_uncertain after ambiguous dispatch failed", exc_info=True)
    except Exception:  # noqa: BLE001 — outcome recording must not mask step outcome
        log.warning("record_dispatch_outcome failed for %s", auth_id, exc_info=True)


def _estimate_remaining_usd(wf: Workflow, from_index: int) -> float:
    total = 0.0

    def walk(steps):
        nonlocal total
        for st in steps or []:
            if not isinstance(st, dict):
                continue
            mc = st.get("max_cost")
            if isinstance(mc, (int, float)) and not isinstance(mc, bool):
                total += float(mc)
            if st.get("steps"):
                walk(st.get("steps"))

    walk((wf.definition or [])[from_index:])
    return round(total, 6)


def _ensure_continuation_reservation(
    db: Session,
    wf: Workflow,
    run: WorkflowRun,
    step_index: int,
    target: dict,
    actor_norm: dict,
) -> Optional[str]:
    """Non-mission workflow resumption: ensure an active budget reservation.

    Reuses an active reservation already bound to the authorization or to this
    workflow run; otherwise creates a continuation reservation estimated from
    the remaining steps' max_cost (G2 authorize_dispatch, scope workflow:<id>).
    Raises AuthorizationBudgetError on denial (fail closed, approval not granted).
    """
    from app.models.budget import BudgetReservation
    from app.services import authorization_service, budget_service

    auth_id = target.get("authorization_id")
    if auth_id:
        authz = authorization_service.get_authorization(db, auth_id)
        if authz is not None and authz.budget_reservation_id:
            try:
                rid = uuid.UUID(str(authz.budget_reservation_id))
            except (ValueError, TypeError, AttributeError):
                rid = None
            r = (
                db.query(BudgetReservation)
                .filter(BudgetReservation.id == rid)
                .first()
            ) if rid is not None else None
            if r is not None and r.status in ("reserved", "uncertain"):
                return str(r.id)

    active = (
        db.query(BudgetReservation)
        .filter(
            BudgetReservation.scope_key == f"workflow:{wf.id}",
            BudgetReservation.status.in_(("reserved", "uncertain")),
        )
        .all()
    )
    for r in active:
        meta = r.meta_data or {}
        if (str(meta.get("workflow_run_id") or "") == str(run.id)
                or r.idempotency_key in (
                    f"workflow-run:{wf.id}:{run.id}",
                    f"workflow-resume:{run.id}:{step_index}",
                )):
            return str(r.id)

    estimate = _estimate_remaining_usd(wf, step_index + 1)
    try:
        res = budget_service.authorize_dispatch(
            db,
            estimate_usd=estimate,
            operation="workflow_resume",
            scope_key=f"workflow:{wf.id}",
            actor_id=actor_norm.get("id"),
            idempotency_key=f"workflow-resume:{run.id}:{step_index}",
            note=f"workflow resume after approval gate step {step_index}",
            meta={
                "workflow_id": wf.id,
                "workflow_run_id": run.id,
                "gate_step_index": step_index,
            },
        )
        return str(res["id"])
    except budget_service.BudgetDenied as exc:
        raise authorization_service.AuthorizationBudgetError(f"budget_denied: {exc}") from exc
    except budget_service.BudgetError as exc:
        raise authorization_service.AuthorizationBudgetError(f"budget_error: {exc}") from exc


def _finalize_continuation_reservation(db: Session, run: WorkflowRun,
                                       reservation_id: Optional[str]) -> None:
    """Settle/release the non-mission continuation reservation after resume."""
    if not reservation_id:
        return
    from app.services import budget_service

    try:
        db.refresh(run)
        actual = round(
            sum(float(step.get("cost") or 0.0) for step in (run.step_results or [])), 6
        )
        if run.status == "completed":
            budget_service.settle(
                db, reservation_id, actual,
                attribution={"workflow_id": run.workflow_id, "workflow_run_id": run.id},
            )
        elif run.status == "paused":
            pass  # another approval gate: keep the hold
        elif run.status == "cancelled":
            budget_service.release(db, reservation_id, note="approval rejected")
        elif run.status == "failed":
            if budget_service.is_ambiguous_error(run.error or ""):
                budget_service.mark_uncertain(
                    db, reservation_id, reason=(run.error or "")[:200],
                )
            else:
                budget_service.release(db, reservation_id,
                                       note="workflow run failed after approval")
    except Exception:  # noqa: BLE001
        log.warning("continuation reservation finalization failed", exc_info=True)


def _tool_policy_error(harness: Optional[Any], tool_name: str) -> Optional[str]:
    """Aplica allow/deny del Harness antes de invocar un tool directo."""
    if not harness:
        return None
    policy = ((harness.spec or {}).get("tools") or {})
    allowed = {str(v).strip().lower() for v in policy.get("allow") or []}
    denied = {str(v).strip().lower() for v in policy.get("deny") or []}
    name = tool_name.strip().lower()
    if name in denied or "*" in denied:
        return f"tool '{tool_name}' denegado por harness '{harness.name}'"
    if allowed and name not in allowed and "*" not in allowed:
        return f"tool '{tool_name}' no permitido por harness '{harness.name}'"
    return None


# ---------------------------------------------------------------------------
# Bloques paralelos (Fase F)
# ---------------------------------------------------------------------------

def _new_session(db: Session) -> Session:
    """Sesión nueva ligada al MISMO bind que la sesión padre (thread-safe)."""
    return sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False)()


def _run_parallel_block(db: Session, step: dict, wf: Workflow,
                        team_id: Optional[str],
                        harness: Optional[Any] = None,
                        mission_ctx: Optional[dict] = None,
                        agent_pool: Optional[List[str]] = None) -> Tuple[str, Optional[str], float, List[dict]]:
    """Fan-out: corre los children del bloque en threads y espera a todos.

    Devuelve (output_summary, error, cost_total, children_results).
    Si algún child falla, el bloque falla pero conserva outputs parciales.
    """
    children: List[dict] = step.get("steps") or []
    total_cost = 0.0
    child_results: List[dict] = []

    if not children:
        return "[parallel] sin steps", None, 0.0, []

    def _run_child(child: dict) -> dict:
        child_session = _new_session(db)
        try:
            output, error, cost, meta = _run_step(child_session, child, wf, team_id=team_id,
                                                  harness=harness, mission_ctx=mission_ctx,
                                                  agent_pool=agent_pool)
            return {
                "name": child.get("name", "child"),
                "status": "completed" if not error else "failed",
                "output": output,
                "error": error,
                "cost": cost,
                **meta,
            }
        except Exception as e:  # noqa: BLE001 — un child no debe matar al bloque
            return {
                "name": child.get("name", "child"),
                "status": "failed",
                "output": None,
                "error": str(e)[:300],
                "cost": 0.0,
                "tokens": {}, "runtime": None, "duration_ms": None, "simulated": False,
            }
        finally:
            child_session.close()

    max_workers = min(len(children), int(step.get("max_parallel") or len(children)) or len(children))
    # SQLite engines share one connection (tests: StaticPool in-memory; local demo:
    # single file). Concurrent child sessions on that connection interleave
    # statements/transactions and fail non-deterministically, so serialize
    # fan-out for SQLite only. PostgreSQL keeps true parallelism.
    bind = db.get_bind()
    dialect = getattr(bind, "dialect", None)
    if dialect is not None and dialect.name == "sqlite":
        max_workers = 1
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_run_child, c) for c in children]
        child_results = [f.result() for f in futures]

    ok = 0
    errors: List[str] = []
    for r in child_results:
        total_cost += float(r.get("cost") or 0.0)
        if r["status"] == "completed":
            ok += 1
        else:
            errors.append(f"{r['name']}: {r['error']}")

    summary = f"[parallel] {ok}/{len(child_results)} steps completados"
    error = "; ".join(errors) if errors else None
    return summary, error, round(total_cost, 4), child_results


# ---------------------------------------------------------------------------
# Observabilidad (Fase H): timeline estructurado
# ---------------------------------------------------------------------------

def _log_event(run: WorkflowRun, wf: Workflow, etype: str, **kw: Any) -> None:
    """Agrega un evento estructurado al timeline del run (persistido)."""
    events = list(run.events or [])
    events.append({
        "ts": datetime.utcnow().isoformat() + "Z",
        "type": etype,
        "workflow_id": str(wf.id),
        **kw,
    })
    run.events = events
    try:
        from sqlalchemy.orm.session import object_session
        s = object_session(run)
        if s is not None:
            s.commit()
    except Exception:  # noqa: BLE001 — observabilidad nunca rompe la ejecución
        log.warning("no se pudo persistir evento %s", etype, exc_info=True)


# ---------------------------------------------------------------------------
# Control de runs
# ---------------------------------------------------------------------------

def approve_step(db: Session, run: WorkflowRun, step_index: int, approved: bool,
                 team_id: Optional[str] = None,
                 harness_id: Optional[str] = None,
                 mission_ctx: Optional[dict] = None,
                 agent_pool: Optional[List[str]] = None,
                 *, actor=None, idempotency_key: Optional[str] = None,
                 mission_id=None, mission_run_id=None,
                 approval_policy: Optional[dict] = None) -> WorkflowRun:
    """Aprueba/rechaza el step que esperaba aprobación y continúa.

    Guard (audit §12): solo runs PAUSADOS esperando aprobación pueden aprobarse.
    Aprobar un run ya completado/failed/cancelled sería re-ejecutarlo — se
    rechaza con error claro (evita ejecuciones duplicadas).

    G1: actor identity + RBAC (centralized approval_service), row-level lock
    (SELECT ... FOR UPDATE + populate_existing) for atomic single-winner
    consumption, idempotent duplicate handling, and an AuditEvent written in
    the same DB transaction as the state change.
    """
    from app.services import approval_service

    actor_norm = approval_service.require_approver(actor, action="approve" if approved else "reject")

    # Lock the workflow_run row for the duration of the decision transaction.
    locked = (
        db.query(WorkflowRun)
        .filter(WorkflowRun.id == run.id)
        .with_for_update()
        .populate_existing()
        .first()
    )
    if locked is None:
        raise ValueError(f"el run {run.id} no existe")

    previous_state = locked.status
    results = copy.deepcopy(locked.step_results or [])

    # Idempotent duplicate request: same idempotency key + same decision on a step
    # already decided -> return without re-consuming or re-executing.
    if idempotency_key:
        for r in results:
            if (
                r.get("step_index") == step_index
                and r.get("status") in ("approved", "rejected")
                and r.get("approval_idempotency_key") == idempotency_key
            ):
                same_actor = (r.get("approved_by") or {}).get("id") == actor_norm.get("id")
                if same_actor and (r.get("status") == "approved") == bool(approved):
                    db.commit()
                    return locked
                raise ValueError("Idempotency-Key reutilizada con distinto actor o decisión")

    if locked.status != "paused":
        raise ValueError(f"el run {locked.id} no está esperando aprobación (status={locked.status})")

    wf = db.query(Workflow).filter(Workflow.id == locked.workflow_id).first()
    target = None
    for r in results:
        if r.get("step_index") == step_index and r.get("status") == "waiting_approval":
            target = r
            break
    if target is None:
        raise ValueError(f"step {step_index} no está esperando aprobación en el run {locked.id}")

    # --- G3: approval bound to the canonical action + lifecycle -------------
    from app.models.mission import MissionRun
    from app.services import authorization_service

    mr = db.query(MissionRun).filter(MissionRun.workflow_run_id == locked.id).first()
    auth_id = target.get("authorization_id")
    continuation_reservation_id: Optional[str] = None
    if auth_id:
        if approved:
            bound_idx = target.get("bound_step_index")
            if bound_idx is not None and wf is not None:
                bound_idx = int(bound_idx)
                steps_now = wf.definition or []
                if bound_idx >= len(steps_now):
                    raise authorization_service.AuthorizationMismatch(
                        "el step autorizado ya no existe en la definición del workflow"
                    )
                current_descriptor = _descriptor_for_step(wf, steps_now[bound_idx], bound_idx)
                _, current_digest = authorization_service.canonical_action(current_descriptor)
                stored = target.get("authorization_digest")
                if stored and current_digest != stored:
                    from app.models.audit import audit as _audit

                    _audit(
                        db,
                        event_type="authorization_digest_mismatch",
                        actor=actor_norm.get("username") or actor_norm.get("id") or "unknown",
                        actor_type="user",
                        metadata={
                            "authorization_id": auth_id,
                            "workflow_run_id": locked.id,
                            "step_index": step_index,
                            "bound_step_index": bound_idx,
                            "expected_digest": stored,
                            "actual_digest": current_digest,
                            "reason": "action_changed_after_approval_proposal",
                        },
                        correlation_id=f"appr:{locked.id}:{step_index}"[:50],
                        commit=False,
                    )
                    db.commit()
                    raise authorization_service.AuthorizationMismatch(
                        "la acción cambió desde que se propuso la aprobación: "
                        "se requiere una nueva aprobación (digest distinto)"
                    )
            # Non-mission workflow resumption: ensure an active budget reservation
            # for the continuation before granting approval (P10 / G3.5).
            if mr is None:
                continuation_reservation_id = _ensure_continuation_reservation(
                    db, wf, locked, step_index, target, actor_norm,
                )
            authorization_service.approve_authorization(
                db, auth_id, actor=actor_norm, idempotency_key=idempotency_key,
                budget_reservation_id=continuation_reservation_id,
            )
        else:
            authorization_service.reject_authorization(
                db, auth_id, actor=actor_norm, reason="approval gate rejected",
                idempotency_key=idempotency_key,
            )
            if mr is None:
                # Non-mission workflow rejected: release any reservation held for the
                # paused run so it does not stay reserved forever.
                from app.services import budget_service as _budget

                authz = authorization_service.get_authorization(db, auth_id)
                if authz is not None and authz.budget_reservation_id:
                    try:
                        _budget.release(
                            db, authz.budget_reservation_id,
                            note="approval gate rejected",
                        )
                    except Exception:  # noqa: BLE001
                        log.warning("release on rejected gate failed", exc_info=True)

    decided_at = datetime.utcnow().isoformat()
    target["status"] = "approved" if approved else "rejected"
    target["approved_at"] = decided_at
    target["approved_by"] = {
        "id": actor_norm.get("id"),
        "username": actor_norm.get("username"),
        "role": actor_norm.get("role"),
    }
    if idempotency_key:
        target["approval_idempotency_key"] = idempotency_key
    locked.step_results = results
    locked.status = "running" if approved else "cancelled"
    locked.paused_at = None
    # avanzar el puntero para que execute_workflow continúe DESPUÉS del step aprobado
    locked.current_step = step_index + 1

    if wf:
        if approved:
            wf.status = "running"
            wf.current_step = step_index + 1
        else:
            wf.status = "cancelled"
            wf.completed_at = datetime.utcnow()

    # G1 (P0-C): approval decisions and mission/workflow state transitions are
    # audited in the SAME transaction as the state change (commit=False, then a
    # single db.commit()). A rollback leaves no misleading audit row.
    try:
        from app.models.audit import audit

        correlation = (str(idempotency_key)[:50] if idempotency_key else f"appr:{locked.id}:{step_index}")[:50]
        audit(
            db,
            event_type="approval_granted" if approved else "approval_rejected",
            actor=actor_norm.get("username") or actor_norm.get("id") or "unknown",
            actor_type="user",
            metadata={
                "mission_id": str(mr.mission_id) if mr else None,
                "workflow_run_id": locked.id,
                "workflow_id": locked.workflow_id,
                "step_index": step_index,
                "step_name": target.get("step_name"),
                "approval_ref": f"workflow_run:{locked.id}:step:{step_index}",
                "decision": "approved" if approved else "rejected",
                "previous_state": previous_state,
                "resulting_state": locked.status,
                "actor": actor_norm,
                "decided_at": decided_at,
                "idempotency_key": idempotency_key,
                "authorization_id": auth_id,
                "authorization_digest": target.get("authorization_digest"),
            },
            correlation_id=correlation,
            commit=False,
        )
    except Exception:  # noqa: BLE001 — audit must not silently skip state change
        db.rollback()
        raise

    # Commit state change + audit atomically, then release the row lock before
    # any external execution (execute_workflow below runs without the lock held).
    db.commit()

    _log_event(locked, wf, "approval_approved" if approved else "approval_rejected",
               step_index=step_index)
    if approved:
        execute_workflow(db, locked.workflow_id, locked.id, team_id=team_id,
                         harness_id=harness_id, mission_ctx=mission_ctx,
                         agent_pool=agent_pool, actor=actor_norm,
                         authorization_actor=actor_norm,
                         budget_reservation_id=continuation_reservation_id,
                         mission_id=mission_id, mission_run_id=mission_run_id,
                         approval_policy=approval_policy)
        if mr is None:
            _finalize_continuation_reservation(db, locked, continuation_reservation_id)
    return locked


def pause_run(db: Session, run: WorkflowRun) -> WorkflowRun:
    run.status = "paused"
    run.paused_at = datetime.utcnow()
    wf = db.query(Workflow).filter(Workflow.id == run.workflow_id).first()
    if wf:
        wf.status = "paused"
    db.commit()
    return run


def cancel_run(db: Session, run: WorkflowRun) -> WorkflowRun:
    run.status = "cancelled"
    run.completed_at = datetime.utcnow()
    wf = db.query(Workflow).filter(Workflow.id == run.workflow_id).first()
    if wf:
        wf.status = "cancelled"
        wf.completed_at = datetime.utcnow()
    db.commit()
    return run
