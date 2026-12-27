"""MissionService — orquesta Missions reusando workflow_engine y AgentExecution.

Principio (master prompt §3/§6): NO duplicar capacidades existentes.
Una Mission referencia un Workflow (definición declarativa) y produce
MissionRuns que envuelven WorkflowRun/AgentExecution para observabilidad.
"""

import logging
import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.mission import Mission, MissionRun, MISSION_TYPES
from app.models.workflow import Workflow, WorkflowRun
from app.services import workflow_engine
from app.services.workflow_registry import WORKFLOW_REGISTRY, resolve_workflow

log = logging.getLogger("missions")

# G1 (P0-A): explicit allowed mission state transitions for starting a run.
MISSION_ACTIVE_STATUSES = frozenset({"running", "waiting_approval", "paused"})
MISSION_STARTABLE_STATUSES = frozenset({"draft", "planned", "ready", "failed", "cancelled"})
MISSION_RERUNNABLE_STATUSES = frozenset({"completed"})


class MissionConflictError(ValueError):
    """Raised when a concurrent transition already claimed the mission state (single winner)."""

# Tipo de misión → workflow por defecto (steps declarativos, reusados por workflow_engine)
# Compatibility export for callers predating the central registry.
DEFAULT_WORKFLOWS = WORKFLOW_REGISTRY


def _coerce_uuid(value, field: str):
    """Return a uuid.UUID or None; raise ValueError on malformed values."""
    if value is None or value == "":
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"{field} inválido (UUID esperado): {value}") from exc


def _validate_approval_policy(policy) -> dict:
    """G3/P4: explicit, fail-closed validation of Mission.approval_policy.

    Missing/empty policy -> explicit default (no extra approval required at
    mission level; workflow gates still apply). Invalid policy -> fail closed.
    """
    if policy in (None, {}):
        return {"require_approval": False, "approvers": []}
    if not isinstance(policy, dict):
        raise ValueError(
            "approval_policy inválida: debe ser un objeto JSON (fail closed)"
        )
    require = policy.get("require_approval", False)
    if not isinstance(require, bool):
        raise ValueError(
            "approval_policy inválida: require_approval debe ser booleano (fail closed)"
        )
    approvers = policy.get("approvers", [])
    if approvers is None:
        approvers = []
    if not isinstance(approvers, list) or any(
        not isinstance(a, str) or not a.strip() for a in approvers
    ):
        raise ValueError(
            "approval_policy inválida: approvers debe ser una lista de usernames (fail closed)"
        )
    normalized = dict(policy)
    normalized["require_approval"] = require
    normalized["approvers"] = [a.strip() for a in approvers]
    return normalized


def _workflow_has_approval_gate(wf: Workflow) -> bool:
    """True when the workflow definition declares at least one approval gate."""
    def walk(steps) -> bool:
        for st in steps or []:
            if not isinstance(st, dict):
                continue
            if st.get("approval"):
                return True
            if st.get("steps") and walk(st.get("steps")):
                return True
        return False

    return walk(wf.definition or [])


def create_mission(
    db: Session,
    *,
    name: str,
    objective: str,
    description: Optional[str] = None,
    type: str = "research",
    project_id: Optional[str] = None,
    requester_id: Optional[str] = None,
    agent_ids: Optional[List[str]] = None,
    team_id: Optional[str] = None,
    harness_id: Optional[str] = None,
    context_pack_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    runtime: str = "generic",
    budget: Optional[dict] = None,
    approval_policy: Optional[dict] = None,
    success_criteria: Optional[List[str]] = None,
) -> Mission:
    if type not in MISSION_TYPES:
        raise ValueError(f"Tipo de misión inválido: {type}. Válidos: {', '.join(MISSION_TYPES)}")

    # Fase F: si la misión apunta a un team → runtime default del team y
    # agent_ids se pueblan con los miembros (a menos que vengan explícitos).
    team_members: List[str] = []
    if team_id:
        from app.services import team_service

        team = team_service.get_team(db, team_id)
        if not team:
            raise ValueError(f"Team no encontrado: {team_id}")
        if team.status != "active":
            raise ValueError(f"Team '{team.name}' no está activo (status: {team.status})")
        if not runtime or runtime == "generic":
            runtime = team.default_runtime or "generic"
        team_members = [str(m) for m in (team.member_ids or [])]

    # Fase G: validar harness existente y activo
    if harness_id:
        from app.services import harness_service

        harness = harness_service.get_harness(db, harness_id)
        if not harness:
            raise ValueError(f"Harness no encontrado: {harness_id}")
        if harness.status != "active":
            raise ValueError(f"Harness '{harness.name}' no está activo (status: {harness.status})")

    if context_pack_id:
        from app.models.context_pack import ContextPack

        pack = db.query(ContextPack).filter(ContextPack.id == context_pack_id).first()
        if not pack:
            raise ValueError(f"Context Pack no encontrado: {context_pack_id}")
        if (pack.project_id or project_id) and str(pack.project_id or "") != str(project_id or ""):
            raise ValueError(
                f"Context Pack {context_pack_id} no pertenece al proyecto de la misión"
            )

    # Fase K: la misión puede referenciar un workflow existente (custom)
    if workflow_id:
        from app.models.workflow import Workflow

        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            raise ValueError(f"Workflow no encontrado: {workflow_id}")

    resolution = resolve_workflow(type, workflow_id)
    if not resolution.resolvable:
        raise ValueError(f"No hay workflow resoluble para tipo '{type}': {resolution.reason}")

    # FK columns are SQLAlchemy Uuid: coerce string input (API/CLI) to UUID so it
    # binds on SQLite and PostgreSQL alike (SQLite has no implicit cast).
    project_uuid = _coerce_uuid(project_id, "project_id")
    requester_uuid = _coerce_uuid(requester_id, "requester_id")
    if project_uuid is not None:
        from app.models.project import Project

        if not db.query(Project).filter(Project.id == project_uuid).first():
            raise ValueError(f"Proyecto no encontrado: {project_id}")

    mission = Mission(
        name=name,
        objective=objective,
        description=description,
        type=type,
        status="draft",
        project_id=project_uuid,
        requester_id=requester_uuid,
        agent_ids=agent_ids or team_members or [],
        team_id=team_id,
        harness_id=harness_id,
        context_pack_id=context_pack_id,
        workflow_id=workflow_id,
        runtime=runtime,
        budget=budget or {},
        approval_policy=approval_policy or {},
        success_criteria=success_criteria or [],
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return mission


def plan_mission(db: Session, mission: Mission) -> Mission:
    """Genera el workflow por defecto para el tipo de misión (si no tiene uno)."""
    if mission.workflow_id:
        return mission
    resolution = resolve_workflow(mission.type)
    if not resolution.resolvable:
        raise ValueError(f"No hay workflow resoluble para tipo '{mission.type}': {resolution.reason}")
    steps = list(resolution.steps)
    wf = Workflow(name=f"{mission.name} · {mission.type}", project_id=str(mission.project_id) if mission.project_id else None, definition=steps)
    db.add(wf)
    db.commit()
    db.refresh(wf)
    mission.workflow_id = wf.id
    mission.status = "planned"
    db.commit()
    db.refresh(mission)
    return mission


def run_mission(
    db: Session,
    mission: Mission,
    *,
    rerun: bool = False,
    actor=None,
    idempotency_key: Optional[str] = None,
) -> MissionRun:
    """Ejecuta la misión: crea MissionRun + corre el workflow (sincrónico).

    CP-001.04: budget_service wiring - authorize before execution, commit actual cost
    after the run, release on failure; denied budget stops before provider spend.

    G1 (P0-A): atomic mission start via compare-and-set UPDATE on the mission row
    (single winner under concurrency), explicit allowed state transitions,
    request-level idempotency (`mission_runs.idempotency_key`, unique), explicit
    authorized rerun semantics (`rerun=True` + approver-role actor). The row lock
    is held only for the transition commit, never during external execution.
    """
    from app.services import approval_service, budget_service

    actor_norm = approval_service.normalize_actor(actor)

    # --- 0) request-level idempotency: an existing run for the same key wins ---
    if idempotency_key:
        existing = (
            db.query(MissionRun)
            .filter(MissionRun.idempotency_key == idempotency_key)
            .first()
        )
        if existing is not None:
            if str(existing.mission_id) != str(mission.id):
                raise ValueError(
                    f"Idempotency-Key ya utilizado para otra misión ({existing.mission_id})"
                )
            return existing

    if not mission.workflow_id:
        plan_mission(db, mission)

    db.refresh(mission)
    current_status = mission.status

    if rerun:
        approval_service.require_rerun_authority(actor_norm)
        if current_status not in MISSION_RERUNNABLE_STATUSES:
            raise ValueError(
                f"Solo se puede re-ejecutar una misión completada (status={current_status})"
            )
        allowed = tuple(MISSION_RERUNNABLE_STATUSES)
        transition_reason = "mission_rerun"
    else:
        if current_status in MISSION_ACTIVE_STATUSES:
            raise ValueError(
                f"La misión ya tiene una ejecución activa (status={current_status})"
            )
        if current_status in MISSION_RERUNNABLE_STATUSES:
            raise ValueError(
                "La misión ya está completada; se requiere un rerun explícito autorizado"
            )
        if current_status not in MISSION_STARTABLE_STATUSES:
            raise ValueError(
                f"Estado de misión no permite iniciar una ejecución: {current_status}"
            )
        allowed = tuple(MISSION_STARTABLE_STATUSES)
        transition_reason = "mission_start"

    wf = db.query(Workflow).filter(Workflow.id == mission.workflow_id).first()
    if not wf:
        raise ValueError(f"Workflow no encontrado: {mission.workflow_id}")

    # G3 (P4): Mission.approval_policy enforcement. Explicit, fail-closed.
    approval_policy = _validate_approval_policy(mission.approval_policy)
    if (approval_policy.get("require_approval") or approval_policy.get("approvers")):
        if not _workflow_has_approval_gate(wf):
            raise ValueError(
                "approval_policy exige aprobación humana pero el workflow de la misión "
                "no declara ningún approval gate; se rechaza (fail closed)"
            )

    budget_dict = mission.budget or {}
    estimate_usd = 0.0
    for key in ("estimate_usd", "estimated_usd", "estimated_cost_usd"):
        raw_value = budget_dict.get(key)
        if raw_value not in (None, ""):
            try:
                estimate_usd = max(0.0, float(raw_value))
            except (TypeError, ValueError):
                estimate_usd = 0.0
            break

    # --- 1) atomic compare-and-set transition + MissionRun creation -----------
    now = datetime.utcnow()
    res = db.execute(
        sa_update(Mission)
        .where(Mission.id == mission.id, Mission.status.in_(allowed))
        .values(status="running", started_at=now)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        db.rollback()
        if idempotency_key:
            existing = (
                db.query(MissionRun)
                .filter(MissionRun.idempotency_key == idempotency_key)
                .first()
            )
            if existing is not None and str(existing.mission_id) == str(mission.id):
                return existing
        raise MissionConflictError(
            "La misión cambió de estado durante el inicio; no se creó una ejecución duplicada"
        )

    run = MissionRun(
        mission_id=mission.id,
        status="running",
        idempotency_key=idempotency_key,
    )
    db.add(run)
    # correlation_id column is VARCHAR(50): keep it short (truncate explicit keys).
    correlation = (str(idempotency_key)[:50] if idempotency_key else f"mrun:{run.id}")
    try:
        from app.models.audit import audit

        audit(
            db,
            event_type="mission_state_changed",
            actor=(actor_norm or {}).get("username") or "system",
            actor_type="user" if actor_norm else "system",
            metadata={
                "mission_id": str(mission.id),
                "previous_state": current_status,
                "resulting_state": "running",
                "reason": transition_reason,
                "rerun": bool(rerun),
                "idempotency_key": idempotency_key,
            },
            correlation_id=correlation,
            commit=False,
        )
    except Exception:  # noqa: BLE001
        log.warning("mission start audit failed", exc_info=True)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            existing = (
                db.query(MissionRun)
                .filter(MissionRun.idempotency_key == idempotency_key)
                .first()
            )
            if existing is not None and str(existing.mission_id) == str(mission.id):
                return existing
        raise
    db.refresh(run)
    db.refresh(mission)

    reservation_id = None
    try:
        reservation = budget_service.authorize(
            db,
            mission.id,
            estimate_usd,
            idempotency_key=f"mission-run:{mission.id}:{run.id}",
            note=f"authorize run {run.id}",
            actor_id=(actor_norm or {}).get("id"),
            meta={"mission_id": str(mission.id), "mission_run_id": str(run.id)},
        )
        reservation_id = reservation["id"]
    except budget_service.BudgetDenied as e:
        run.status = "failed"
        run.error = f"budget_denied: {e}"
        previous_status = mission.status
        mission.status = "waiting_approval"
        try:
            from app.models.audit import audit

            audit(
                db,
                event_type="mission_state_changed",
                actor=(actor_norm or {}).get("username") or "system",
                actor_type="user" if actor_norm else "system",
                metadata={
                    "mission_id": str(mission.id),
                    "previous_state": previous_status,
                    "resulting_state": "waiting_approval",
                    "reason": "budget_denied",
                    "idempotency_key": idempotency_key,
                },
                correlation_id=correlation,
                commit=False,
            )
        except Exception:  # noqa: BLE001
            log.warning("mission budget-denied audit failed", exc_info=True)
        db.commit()
        db.refresh(run)
        db.refresh(mission)
        return run
    except budget_service.BudgetError as e:
        run.status = "failed"
        run.error = f"budget_error: {e}"
        mission.status = "failed"
        db.commit()
        db.refresh(run)
        db.refresh(mission)
        return run

    try:
        mission_ctx = _mission_context(db, mission)
        wf_run = workflow_engine.execute_workflow(
            db, wf.id, team_id=mission.team_id,
            harness_id=mission.harness_id, mission_ctx=mission_ctx,
            agent_pool=[str(a) for a in (mission.agent_ids or [])] or None,
            actor=actor_norm, authorization_actor=actor_norm,
            budget_reservation_id=reservation_id,
            mission_id=mission.id, mission_run_id=run.id,
            approval_policy=approval_policy,
        )
        _sync_mission_run(db, mission, run, wf_run, mission_ctx)

        if run.status == "completed":
            try:
                from app.services import signal_service

                signal_service.extract_from_mission(db, mission, mission_run=run)
            except Exception:  # noqa: BLE001
                log.warning("signal extraction failed", exc_info=True)
        if run.status in ("completed", "waiting_approval"):
            try:
                from app.services.webmcp import promote_step_evidence

                promote_step_evidence(db, mission, wf_run)
            except Exception:  # noqa: BLE001
                log.warning("webmcp evidence promotion failed", exc_info=True)

        if reservation_id:
            actual = 0.0
            cost = run.cost_usd or {}
            if isinstance(cost, dict):
                try:
                    actual = max(0.0, float(cost.get("total", 0.0) or 0.0))
                except (TypeError, ValueError):
                    actual = 0.0
            if run.status == "failed":
                if budget_service.is_ambiguous_error(run.error or ""):
                    # G3/P5: unknown dispatch outcome preserves uncertainty.
                    budget_service.mark_uncertain(
                        db, reservation_id, reason=(run.error or "")[:200],
                    )
                else:
                    budget_service.release(db, reservation_id, note="mission run failed")
            elif run.status == "waiting_approval":
                # G2: keep the reservation held while paused at an approval gate;
                # it is settled/released when the approval path completes the run.
                pass
            else:
                budget_service.commit(
                    db, reservation_id, actual, note=f"run {run.id} status={run.status}",
                    attribution={"mission_id": str(mission.id), "mission_run_id": str(run.id)},
                )
    except Exception as e:  # noqa: BLE001
        log.exception("Mission run failed")
        run.status = "failed"
        run.error = str(e)
        mission.status = "failed"
        db.commit()
        if reservation_id:
            try:
                if budget_service.is_ambiguous_error(e):
                    budget_service.mark_uncertain(db, reservation_id, reason=str(e)[:200])
                else:
                    budget_service.release(db, reservation_id, note=f"run exception: {e}")
            except Exception:  # noqa: BLE001
                log.warning("budget release failed", exc_info=True)
    except KeyboardInterrupt:
        log.warning("Mission run interrupted")
        run.status = "failed"
        run.error = "interrupted"
        mission.status = "failed"
        db.commit()
        if reservation_id:
            try:
                budget_service.release(db, reservation_id, note="run interrupted")
            except Exception:  # noqa: BLE001
                log.warning("budget release failed", exc_info=True)
        raise

    db.refresh(run)
    db.refresh(mission)
    return run


def approve_mission_step(
    db: Session,
    mission_id: str,
    step_index: int,
    approved: bool = True,
    *,
    actor=None,
    idempotency_key: Optional[str] = None,
) -> MissionRun:
    """Aprueba/rechaza el step waiting_approval actual del workflow de la misión.

    G1 (P0-B): requires an authenticated approver actor (centralized RBAC in
    approval_service); atomic consumption lives in workflow_engine.approve_step.
    """
    from app.services import approval_service

    actor_norm = approval_service.require_approver(actor, action="approve" if approved else "reject")

    mission = db.query(Mission).filter(Mission.id == uuid.UUID(str(mission_id))).first()
    if not mission:
        raise ValueError("Mission no encontrada")
    if not mission.workflow_id:
        raise ValueError("La misión no tiene workflow")
    wf = db.query(Workflow).filter(Workflow.id == mission.workflow_id).first()
    if not wf:
        raise ValueError("Workflow no encontrado")
    # Último run activo
    run = (
        db.query(MissionRun)
        .filter(MissionRun.mission_id == mission.id)
        .order_by(MissionRun.started_at.desc())
        .first()
    )
    if not run or not run.workflow_run_id:
        raise ValueError("La misión no tiene runs activos")
    wf_run = db.query(WorkflowRun).filter(WorkflowRun.id == run.workflow_run_id).first()
    if not wf_run:
        raise ValueError("WorkflowRun no encontrado")

    correlation = (str(idempotency_key)[:50] if idempotency_key else f"appr:{wf_run.id}:{step_index}")[:50]
    workflow_engine.approve_step(
        db, wf_run, step_index, approved,
        team_id=mission.team_id,
        harness_id=mission.harness_id,
        mission_ctx=_mission_context(db, mission),
        agent_pool=[str(a) for a in (mission.agent_ids or [])] or None,
        actor=actor_norm,
        idempotency_key=idempotency_key,
        mission_id=mission.id,
        mission_run_id=run.id,
        approval_policy=_validate_approval_policy(mission.approval_policy),
    )
    # approve_step ya re-ejecuta el workflow internamente si approved
    db.refresh(wf_run)
    mission_ctx = _mission_context(db, mission)
    _sync_mission_run(
        db, mission, run, wf_run, mission_ctx,
        actor=actor_norm, audit_transitions=True, correlation_id=correlation,
    )
    if run.status == "completed":
        from app.services import signal_service
        from app.services.webmcp import promote_step_evidence

        signal_service.extract_from_mission(db, mission, mission_run=run)
        promote_step_evidence(db, mission, wf_run)

    # G2: settle/release the budget reservation held while the mission waited for approval.
    try:
        from app.models.budget import BudgetReservation

        key = f"mission-run:{mission.id}:{run.id}"
        r = db.query(BudgetReservation).filter(BudgetReservation.idempotency_key == key).first()
        if r is not None:
            from app.services import budget_service

            if r.status in ("reserved", "uncertain"):
                if run.status == "waiting_approval":
                    pass
                elif run.status == "cancelled":
                    budget_service.release(db, str(r.id), note="approval rejected")
                elif run.status == "failed":
                    if budget_service.is_ambiguous_error(run.error or ""):
                        budget_service.mark_uncertain(db, str(r.id), reason=(run.error or "")[:200])
                    else:
                        budget_service.release(db, str(r.id), note="mission run failed after approval")
                else:
                    actual = float((run.cost_usd or {}).get("total", 0.0) or 0.0)
                    budget_service.settle(
                        db, str(r.id), actual,
                        attribution={"mission_id": str(mission.id), "mission_run_id": str(run.id)},
                    )
    except Exception:  # noqa: BLE001
        log.warning("budget settlement after approval failed", exc_info=True)

    db.refresh(run)
    return run


def list_missions(db: Session, status: Optional[str] = None, type: Optional[str] = None, limit: int = 50) -> List[Mission]:
    q = db.query(Mission).order_by(Mission.created_at.desc())
    if status:
        q = q.filter(Mission.status == status)
    if type:
        q = q.filter(Mission.type == type)
    return q.limit(limit).all()


def _event_to_log(e: dict) -> str:
    """Evento estructurado → línea legible de log."""
    parts = [f"[{e.get('type')}]"]
    if e.get("step"):
        parts.append(f"step={e.get('step')}")
    if e.get("agent_name"):
        parts.append(f"agent={e.get('agent_name')}")
    if e.get("runtime"):
        parts.append(f"runtime={e.get('runtime')}")
    if e.get("tokens") and (e.get("tokens") or {}).get("total"):
        parts.append(f"tokens={e['tokens']['total']}")
    if e.get("cost") is not None:
        parts.append(f"cost=${e.get('cost')}")
    if e.get("error"):
        parts.append(f"error={str(e['error'])[:120]}")
    return " ".join(parts)


def _step_tokens(step: dict) -> list:
    """Tokens de un step (incluye children de bloques paralelos)."""
    out = []
    if step.get("tokens"):
        out.append(step["tokens"])
    for child in step.get("children") or []:
        if child.get("tokens"):
            out.append(child["tokens"])
    return out


def _sync_mission_run(
    db: Session,
    mission: Mission,
    run: MissionRun,
    wf_run: WorkflowRun,
    mission_ctx: dict,
    *,
    actor=None,
    audit_transitions: bool = False,
    correlation_id: Optional[str] = None,
) -> None:
    """Sincroniza estado y agregados desde el WorkflowRun canónico."""
    previous_status = mission.status
    run.workflow_run_id = wf_run.id
    run.status = "waiting_approval" if wf_run.status == "paused" else wf_run.status
    run.logs = [
        {
            "ts": e.get("ts"),
            "level": "error" if e.get("type") in ("step_failed", "workflow_failed") else "info",
            "message": _event_to_log(e),
        }
        for e in (wf_run.events or [])
    ]
    packs_used = mission_ctx.get("context_packs") or []
    if packs_used:
        run.logs.insert(0, {
            "ts": datetime.utcnow().isoformat() + "Z",
            "level": "info",
            "message": "[context_packs] " + ", ".join(p.get("title", "?") for p in packs_used),
        })

    totals = {"prompt": 0, "completion": 0, "total": 0}
    for step in (wf_run.step_results or []):
        for tokens in _step_tokens(step):
            for key in totals:
                totals[key] += tokens.get(key) or 0
    run.tokens = totals
    llm_cost = round(sum(float(step.get("cost") or 0.0) for step in (wf_run.step_results or [])), 4)
    run.cost_usd = {"llm": llm_cost, "tools": 0.0, "total": llm_cost}
    run.error = wf_run.error

    if run.status == "waiting_approval":
        mission.status = "waiting_approval"
        run.completed_at = None
    elif run.status in ("completed", "failed", "cancelled"):
        mission.status = run.status
        completed_at = wf_run.completed_at or datetime.utcnow()
        mission.completed_at = completed_at
        run.completed_at = completed_at
    else:
        mission.status = "running"

    # G1 (P0-C): mission state transition audit in the same transaction as the change.
    if audit_transitions and mission.status != previous_status:
        try:
            from app.models.audit import audit

            actor_norm = actor or {}
            audit(
                db,
                event_type="mission_state_changed",
                actor=actor_norm.get("username") or "system",
                actor_type="user" if actor_norm else "system",
                metadata={
                    "mission_id": str(mission.id),
                    "previous_state": previous_status,
                    "resulting_state": mission.status,
                    "reason": "approval_decision",
                    "workflow_run_id": wf_run.id if wf_run else None,
                    "correlation_id": correlation_id,
                },
                correlation_id=correlation_id,
                commit=False,
            )
        except Exception:  # noqa: BLE001
            log.warning("mission transition audit failed", exc_info=True)
    db.commit()


def _mission_context(db: Session, mission: Mission) -> dict:
    """Contexto para templates del harness: objective/description/project/context_pack."""
    from app.services import harness_service

    project_name = None
    project_id = str(mission.project_id) if mission.project_id else None
    if mission.project_id:
        from app.models.project import Project

        proj = db.query(Project).filter(Project.id == uuid.UUID(str(mission.project_id))).first()
        if proj:
            project_name = proj.name
    return harness_service.build_mission_context(
        db,
        objective=mission.objective,
        description=mission.description,
        project_name=project_name,
        project_id=project_id,
        context_pack_id=mission.context_pack_id,
    )
