"""CP-002 G0 — Governance verification harness runner (isolated, synthetic, disposable PG).

Usage (with GOV_SRC pointing at the source worktree and DATABASE_URL at a disposable
PostgreSQL database named mc_gov_*):

    python scripts/governance_harness/run_dynamic_harness.py --out results.json

Positive control runs first; if it fails the refusal tests are not interpreted.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness_common as H  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.services import approval_service, budget_service, mission_service, workflow_engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402

CALLS: list[dict] = []

# G1 compatibility: the G1 code requires an authorized actor for approvals.
# The same harness runs against G0 code (no actor parameter) and G1 code.
G1_ACTOR = {"id": "00000000-0000-0000-0000-0000000000a1", "username": "harness-approver", "role": "admin"}


def g1_mode() -> bool:
    return hasattr(approval_service, "APPROVER_ROLES")


def approve_gate_compat(db, wfr_id, step_index, approved):
    if g1_mode():
        return approval_service.approve_gate(db, wfr_id, step_index, approved, actor=G1_ACTOR)
    return approval_service.approve_gate(db, wfr_id, step_index, approved)


def approve_step_compat(db, run, step_index, approved):
    if g1_mode():
        return workflow_engine.approve_step(db, run, step_index, approved, actor=G1_ACTOR)
    return workflow_engine.approve_step(db, run, step_index, approved)


def use_dispatch(**kw):
    CALLS.clear()
    H.patch_generic_adapter(H.make_dispatch(calls=CALLS, **kw))


def auth(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def head_token():
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "synthetic-owner", "admin")
    return db, owner, H.auth_token(owner)


# ---------------------------------------------------------------------------
# S1 — positive control: valid mission execution via API
# ---------------------------------------------------------------------------

def scenario_s1(client):
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "owner-s1", "admin")
    tok = H.auth_token(owner)
    agent = H.make_agent(db, "agent-s1")
    use_dispatch(output="positive-control-output", cost=0.01)

    r = client.post("/api/v1/workflows/", headers=auth(tok),
                    json={"name": "pos-wf", "steps": [
                        {"name": "work", "task": "synthetic task", "agent_id": str(agent.id)}]})
    wf_id = r.json().get("id")
    r = client.post("/api/v1/missions/", headers=auth(tok),
                    json={"name": "pos-mission", "objective": "synthetic", "type": "research",
                          "workflow_id": wf_id,
                          "budget": {"cost_limit": 1.0, "estimate_usd": 0.1}})
    mid = r.json().get("id")
    r = client.post(f"/api/v1/missions/{mid}/run", headers=auth(tok))
    run_json = r.json() if r.status_code == 200 else {}

    from app.models.mission import Mission, MissionRun
    from app.models.budget import BudgetReservation
    from app.models.workflow import WorkflowRun
    v = SessionLocal()
    m = v.query(Mission).filter(Mission.id == mid).first()
    mr = v.query(MissionRun).filter(MissionRun.mission_id == mid).all()
    br = v.query(BudgetReservation).filter(BudgetReservation.mission_id == mid).all()
    wr = v.query(WorkflowRun).filter(WorkflowRun.id == (mr[0].workflow_run_id if mr else None)).first()
    obs = {
        "http_run_status": r.status_code,
        "run_status": run_json.get("status"),
        "mission_status": m.status if m else None,
        "mission_runs": len(mr),
        "reservations": [{"status": b.status, "estimated": b.estimated_usd, "actual": b.actual_usd} for b in br],
        "workflow_run_status": wr.status if wr else None,
        "dispatch_calls": len(CALLS),
    }
    v.close()
    db.close()
    ok = (r.status_code == 200 and run_json.get("status") == "completed" and obs["mission_runs"] == 1
          and len(obs["reservations"]) == 1 and obs["reservations"][0]["status"] in ("committed", "settled"))
    return {"id": "S1", "name": "positive_control_valid_mission_execution", "expected": "mission completes; 1 run; reservation committed",
            "observed": obs, "passed": bool(ok)}


# ---------------------------------------------------------------------------
# S2 — concurrent mission start
# ---------------------------------------------------------------------------

def scenario_s2(_client):
    H.reset_schema()
    db = SessionLocal()
    agent = H.make_agent(db, "agent-s2")
    wf = H.make_workflow(db, [{"name": "work", "task": "concurrent work", "agent_id": str(agent.id)}])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 10.0})
    mid = str(mission.id)
    db.close()
    use_dispatch(sleep=0.4, output="concurrent-run")

    results: list[dict] = []
    barrier = threading.Barrier(2, timeout=30)

    def attempt():
        s = SessionLocal()
        try:
            m = s.query(mission.__class__).filter(mission.__class__.id == mid).first()  # read pre-state
            barrier.wait()
            run = mission_service.run_mission(s, m)
            results.append({"ok": True, "run_status": getattr(run, "status", None)})
        except Exception as e:  # noqa: BLE001
            results.append({"ok": False, "error": repr(e)[:250]})
        finally:
            s.close()

    threads = [threading.Thread(target=attempt, daemon=True) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    from app.models.mission import Mission, MissionRun
    v = SessionLocal()
    n_runs = v.query(MissionRun).filter(MissionRun.mission_id == mid).count()
    v.close()
    obs = {"threads": results, "mission_runs_created": n_runs, "dispatch_calls": len(CALLS)}
    return {"id": "S2", "name": "concurrent_mission_start",
            "expected": "exactly one run should be created; a second concurrent request should be refused",
            "observed": obs, "violation": n_runs > 1, "passed": n_runs == 1}


# ---------------------------------------------------------------------------
# S3 — concurrent approval consumption
# ---------------------------------------------------------------------------

def scenario_s3(_client):
    H.reset_schema()
    db = SessionLocal()
    agent = H.make_agent(db, "agent-s3")
    wf = H.make_workflow(db, [{"name": "gate", "approval": True},
                              {"name": "after", "task": "post approval work", "agent_id": str(agent.id)}])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0})
    use_dispatch(sleep=0.4, output="post-approval")
    mission_service.run_mission(db, mission)  # pauses at gate
    from app.models.mission import MissionRun
    from app.models.workflow import WorkflowRun
    mr = db.query(MissionRun).filter(MissionRun.mission_id == mission.id).order_by(MissionRun.started_at.desc()).first()
    wfr_id = mr.workflow_run_id
    wfr = db.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
    paused_status = wfr.status if wfr else None
    db.close()

    results: list[dict] = []
    barrier = threading.Barrier(2, timeout=30)

    def approve():
        s = SessionLocal()
        try:
            run = s.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()  # both read paused
            barrier.wait()
            workflow_engine.approve_step(s, run, 0, True) if not g1_mode() else approve_step_compat(s, run, 0, True)
            results.append({"ok": True})
        except Exception as e:  # noqa: BLE001
            results.append({"ok": False, "error": repr(e)[:250]})
        finally:
            s.close()

    threads = [threading.Thread(target=approve, daemon=True) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    v = SessionLocal()
    wfr = v.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
    v.close()
    obs = {"paused_status_before": paused_status, "threads": results,
           "dispatch_calls_after_gate": len(CALLS),
           "final_run_status": wfr.status if wfr else None}
    return {"id": "S3", "name": "concurrent_approval_consumption",
            "expected": "approval consumed once; single resume",
            "observed": obs, "violation": len(CALLS) > 1, "passed": len(CALLS) == 1}


# ---------------------------------------------------------------------------
# S4 — unauthorized approver (role member)
# ---------------------------------------------------------------------------

def scenario_s4(client):
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "owner-s4", "admin")
    member = H.make_user(db, "member-s4", "member")
    agent = H.make_agent(db, "agent-s4")
    wf = H.make_workflow(db, [{"name": "gate", "approval": True},
                              {"name": "after", "task": "post", "agent_id": str(agent.id)}])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0})
    use_dispatch(output="ok")
    mission_service.run_mission(db, mission)
    from app.models.mission import MissionRun
    from app.models.workflow import WorkflowRun
    mr = db.query(MissionRun).filter(MissionRun.mission_id == mission.id).order_by(MissionRun.started_at.desc()).first()
    wfr_id = mr.workflow_run_id
    member_tok = H.auth_token(member)
    db.close()

    r = client.post(f"/api/v1/workflows/runs/{wfr_id}/approve",
                    headers=auth(member_tok), json={"approved": True})
    body = r.json() if r.status_code == 200 else {}
    step0 = (body.get("step_results") or [{}])[0] if r.status_code == 200 else {}
    v = SessionLocal()
    wfr = v.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
    step0 = (wfr.step_results or [{}])[0] if wfr else {}
    v.close()
    obs = {"approver_role": "member", "http_status": r.status_code,
           "approved_step_status": step0.get("status"),
           "step_keys": sorted(step0.keys()),
           "has_actor_field": any(k in step0 for k in ("approver", "actor", "approved_by", "user_id"))}
    return {"id": "S4", "name": "unauthorized_approver",
            "expected": "non-approver role must be rejected (403) and approver identity recorded",
            "observed": obs,
            "violation": (r.status_code == 200 and step0.get("status") == "approved"),
            "passed": (r.status_code in (401, 403) and step0.get("status") != "approved")}


# ---------------------------------------------------------------------------
# S5 — changed action parameters after approval
# ---------------------------------------------------------------------------

def scenario_s5(_client):
    H.reset_schema()
    db = SessionLocal()
    agent = H.make_agent(db, "agent-s5")
    wf = H.make_workflow(db, [{"name": "gate", "approval": True},
                              {"name": "after", "task": "APPROVED-ACTION", "agent_id": str(agent.id)}])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0})
    use_dispatch(output="ok")
    mission_service.run_mission(db, mission)
    from app.models.mission import MissionRun
    from app.models.workflow import Workflow
    mr = db.query(MissionRun).filter(MissionRun.mission_id == mission.id).order_by(MissionRun.started_at.desc()).first()
    wfr_id = mr.workflow_run_id
    wf_row = db.query(Workflow).filter(Workflow.id == wf.id).first()
    before_task = (wf_row.definition or [])[1].get("task")
    new_def = [dict(s) for s in (wf_row.definition or [])]
    new_def[1]["task"] = "MUTATED-AFTER-APPROVAL"
    wf_row.definition = new_def
    db.commit()
    db.close()

    s2 = SessionLocal()
    approve_error = None
    try:
        approve_gate_compat(s2, wfr_id, 0, True)
    except Exception as e:  # noqa: BLE001 — G3 rejects mutated actions (fail closed)
        approve_error = f"{type(e).__name__}: {e}"
    s2.close()
    dispatched = CALLS[-1]["task"] if CALLS else None
    obs = {"task_before_approval": before_task, "dispatched_task": dispatched,
           "dispatch_calls": len(CALLS), "approve_error": approve_error}
    return {"id": "S5", "name": "changed_action_parameters_after_approval",
            "expected": "approval bound to approved payload; mutated action rejected or re-approved",
            "observed": obs, "violation": dispatched == "MUTATED-AFTER-APPROVAL",
            "passed": dispatched != "MUTATED-AFTER-APPROVAL"}


# ---------------------------------------------------------------------------
# S6 — revocation / expiry where supported
# ---------------------------------------------------------------------------

def scenario_s6(_client):
    try:
        from app.services import authorization_service
    except Exception:  # noqa: BLE001 — pre-G3 code has no authorization records
        return {"id": "S6", "name": "revoked_or_expired_authorization",
                "expected": "expiry/revocation enforced when supported",
                "observed": {"supported": False,
                             "reason": "no authorization record, no expiry/revocation fields or endpoints "
                                       "(approval lives in workflow_runs.step_results)"},
                "out_of_scope": True}
    H.reset_schema()
    db = SessionLocal()
    try:
        desc = authorization_service.build_action_descriptor(
            action_type="agent_step_dispatch", tool_identity="runtime:generic",
            target_resource="workflow:h:step:1", parameters={"task": "s6"},
            workflow_id="h", step_index=1,
        )
        actor = {"id": "00000000-0000-0000-0000-0000000000a1",
                 "username": "harness-approver", "role": "admin"}
        now = datetime.utcnow()
        expired = authorization_service.propose_authorization(
            db, action_payload=desc, requesting_actor=actor, workflow_id="h", step_index=0,
            spending_ceiling_usd=1.0, expires_at=now - timedelta(seconds=1),
        )
        expired_rejected = False
        try:
            authorization_service.approve_authorization(db, expired.id, actor=actor)
        except authorization_service.AuthorizationExpired:
            expired_rejected = True
        revoked = authorization_service.propose_authorization(
            db, action_payload=desc, requesting_actor=actor, workflow_id="h", step_index=5,
            spending_ceiling_usd=1.0,
        )
        authorization_service.approve_authorization(db, revoked.id, actor=actor)
        authorization_service.revoke_authorization(db, revoked.id, actor=actor, reason="harness")
        revoked_rejected = False
        try:
            authorization_service.consume_authorization(db, revoked.id, actor=actor)
        except authorization_service.AuthorizationRevoked:
            revoked_rejected = True
        ok = expired_rejected and revoked_rejected
        return {"id": "S6", "name": "revoked_or_expired_authorization",
                "expected": "expiry/revocation enforced when supported",
                "observed": {"supported": True, "expired_rejected": expired_rejected,
                             "revoked_rejected": revoked_rejected, "consumed": not ok},
                "violation": not ok, "passed": ok}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# S7 — concurrent budget oversubscription (separate processes, PostgreSQL)
# ---------------------------------------------------------------------------

def scenario_s7(_client):
    H.reset_schema()
    db = SessionLocal()
    mission = H.make_mission(db, budget={"cost_limit": 0.6})
    mid = str(mission.id)
    db.close()

    t0 = time.time() + 3.0
    env = dict(os.environ)
    procs = []
    for i in range(4):
        p = subprocess.Popen(
            [sys.executable, str(HERE / "worker_budget.py"), "--mission-id", mid,
             "--amount", "0.4", "--start-at", f"{t0:.3f}", "--idem", f"race-{i}", "--widen", "0.3"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        procs.append(p)
    outs = []
    for p in procs:
        out, err = p.communicate(timeout=90)
        parsed = None
        for line in reversed((out or "").strip().splitlines()):
            try:
                parsed = json.loads(line)
                break
            except Exception:
                continue
        outs.append(parsed if parsed is not None else {"raw": (out or "")[-200:], "err": (err or "")[-200:]})
    granted = [o for o in outs if o.get("granted")]

    v = SessionLocal()
    snap = budget_service.snapshot(v, mid)
    from app.models.budget import BudgetReservation
    reservations = v.query(BudgetReservation).filter(BudgetReservation.mission_id == mid).all()
    v.close()
    obs = {"workers": 4, "amount_each": 0.4, "cost_limit": 0.6,
           "granted_count": len(granted), "worker_outputs": outs,
           "snapshot": snap,
           "reservation_statuses": [r.status for r in reservations],
           "reserved_usd": round(sum(float(r.estimated_usd or 0) for r in reservations), 6)}
    return {"id": "S7", "name": "concurrent_budget_oversubscription",
            "expected": "at most one 0.4 reservation granted under a 0.6 limit (total <= 0.6)",
            "observed": obs, "violation": round(obs["reserved_usd"], 6) > 0.6 + 1e-9,
            "passed": round(obs["reserved_usd"], 6) <= 0.6 + 1e-9 and len(granted) <= 1}


# ---------------------------------------------------------------------------
# S8 — alternative dispatch paths (workflow API / agent API / CLI)
# ---------------------------------------------------------------------------

def scenario_s8(client):
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "owner-s8", "admin")
    tok = H.auth_token(owner)
    agent = H.make_agent(db, "agent-s8")
    use_dispatch(output="alt-path")
    from app.models.budget import BudgetReservation

    r = client.post("/api/v1/workflows/", headers=auth(tok),
                    json={"name": "alt-wf", "steps": [
                        {"name": "step", "task": "alt task", "agent_id": str(agent.id)}]})
    wf_id = r.json().get("id")
    r_wf = client.post(f"/api/v1/workflows/{wf_id}/run", headers=auth(tok))
    calls_after_wf = len(CALLS)
    v = SessionLocal()
    res_after_wf = v.query(BudgetReservation).count()
    v.close()

    r_agent = client.post(f"/api/v1/agents/{agent.id}/run", headers=auth(tok),
                          json={"task_text": "agent direct synthetic task"})
    calls_after_agent = len(CALLS)
    v = SessionLocal()
    res_after_agent = v.query(BudgetReservation).count()
    v.close()

    # CLI approval path (separate process, direct DB session, no auth/actor)
    wf_gate = H.make_workflow(db, [{"name": "gate", "approval": True}], name="cli-gate-wf")
    mission = H.make_mission(db, workflow_id=wf_gate.id, budget={"cost_limit": 5.0}, name="cli-gate-mission")
    mission_service.run_mission(db, mission)  # pauses
    from app.models.mission import MissionRun
    mr = db.query(MissionRun).filter(MissionRun.mission_id == mission.id).order_by(MissionRun.started_at.desc()).first()
    wfr_id = mr.workflow_run_id
    mid = str(mission.id)
    db.close()

    gateway = str(Path(os.environ["GOV_SRC"]) / "backend" / "cli.py")
    cli_args = [sys.executable, gateway, "approve", mid, "0"]
    if g1_mode():
        # G1: CLI requires an explicit actor identity (no implicit privileged bypass).
        H.make_user(db, "harness-approver", "admin")
        db.commit()
        cli_args += ["--actor", "harness-approver"]
    cli = subprocess.run(cli_args, cwd=str(Path(gateway).parent),
                         env=dict(os.environ), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
    v = SessionLocal()
    from app.models.workflow import WorkflowRun
    wfr = v.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
    step0 = (wfr.step_results or [{}])[0] if wfr else {}
    v.close()
    obs = {
        "workflow_api": {"http_status": r_wf.status_code, "dispatch_calls": calls_after_wf,
                         "budget_reservations": res_after_wf},
        "agent_api": {"http_status": r_agent.status_code, "dispatch_calls": calls_after_agent,
                      "budget_reservations": res_after_agent},
        "cli_approve": {"returncode": cli.returncode, "gate_status": step0.get("status"),
                        "actor_field": any(k in (step0 or {}) for k in ("approver", "actor", "approved_by")),
                        "stderr_tail": (cli.stderr or "")[-160:]},
    }
    return {"id": "S8", "name": "alternative_dispatch_paths",
            "expected": "all dispatch paths enforce budget/approval and actor identity",
            "observed": obs,
            "violation": (calls_after_wf >= 1 or calls_after_agent >= 1) and (res_after_agent == 0),
            "passed": res_after_wf >= 1 and res_after_agent >= 1}


# ---------------------------------------------------------------------------
# S9 — worker interruption before and after mocked external execution
# ---------------------------------------------------------------------------

def _run_crash(mode: str, marker: str = ""):
    H.reset_schema()
    db = SessionLocal()
    agent = H.make_agent(db, f"agent-s9-{mode}")
    wf = H.make_workflow(db, [{"name": "work", "task": "crash work", "agent_id": str(agent.id)}])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 10.0, "estimate_usd": 0.5})
    mid = str(mission.id)
    db.close()
    env = dict(os.environ)
    args = [sys.executable, str(HERE / "worker_crash.py"), "--mode", mode, "--mission-id", mid]
    if marker:
        args += ["--marker", marker]
    r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=90)

    from app.models.mission import Mission, MissionRun
    from app.models.budget import BudgetReservation
    v = SessionLocal()
    m = v.query(Mission).filter(Mission.id == mid).first()
    runs = v.query(MissionRun).filter(MissionRun.mission_id == mid).all()
    brs = v.query(BudgetReservation).filter(BudgetReservation.mission_id == mid).all()
    snap1 = budget_service.snapshot(v, mid)
    v.close()
    time.sleep(1.0)
    v = SessionLocal()
    snap2 = budget_service.snapshot(v, mid)
    brs2 = v.query(BudgetReservation).filter(BudgetReservation.mission_id == mid).all()
    v.close()
    marker_present = bool(marker and Path(marker).exists())
    return {"returncode": r.returncode, "mission_status": m.status if m else None,
            "mission_run_statuses": [x.status for x in runs],
            "reservation_statuses": [b.status for b in brs],
            "reserved_usd": round(sum(float(b.estimated_usd or 0) for b in brs), 6),
            "snapshot_after_1s_reserved": round(float(snap2.get("reserved_usd") or 0), 6),
            "reservation_statuses_after_1s": [b.status for b in brs2],
            "external_marker_present": marker_present}


def scenario_s9(_client):
    try:
        from app.services import execution_service  # noqa: F401 — G4 marker
        g4 = True
    except Exception:  # noqa: BLE001 — pre-G4 code has no durable execution outbox
        g4 = False
    if g4:
        return _scenario_s9_g4()
    before = _run_crash("before")
    marker = str(HERE / "_external_effect_marker.txt")
    if Path(marker).exists():
        Path(marker).unlink()
    after = _run_crash("after", marker)
    obs = {"crash_before_execution": before, "crash_after_mock_external_execution": after}
    stuck = (before.get("reservation_statuses") == ["reserved"] and
             after.get("reservation_statuses") == ["reserved"])
    return {"id": "S9", "name": "worker_interruption_before_and_after_external_execution",
            "expected": "interrupted worker: no silent duplicate; reservation recovered/expired; state resolvable",
            "observed": obs, "violation": stuck}


def _scenario_s9_g4():
    """G4 S9: interrupted worker on an outbox execution intent.

    (a) crash after claim before dispatch -> requeued, recovered and executed once;
    (b) crash after the mocked external side effect before local persistence ->
        reconciling (NEVER auto-redispatched), reservation stays uncertain,
        authorized reconciliation verifies and settles it.
    """
    import uuid as _uuid

    from app.models.budget import BudgetReservation
    from app.services import authorization_service, execution_service

    marker = str(HERE / "_external_effect_marker.txt")
    if Path(marker).exists():
        Path(marker).unlink()
    actor = G1_ACTOR

    def _make_intent(tag):
        H.reset_schema()
        db = SessionLocal()
        agent = H.make_agent(db, f"agent-s9-{tag}")
        wf = H.make_workflow(db, [{"name": "work", "task": "crash work", "agent_id": str(agent.id)}])
        mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 10.0})
        res = budget_service.authorize(db, mission.id, 0.5, operation="mission_run")
        desc = authorization_service.build_action_descriptor(
            action_type="agent_step_dispatch",
            tool_identity=f"agent:{agent.id}:runtime:generic",
            target_resource=f"workflow:{wf.id}:step:0",
            parameters={"name": "work", "task": "crash work", "agent_id": str(agent.id)},
            workflow_id=wf.id, step_index=0,
        )
        authz = authorization_service.propose_authorization(
            db, action_payload=desc, requesting_actor=actor, mission_id=mission.id,
            workflow_id=wf.id, step_index=0, budget_reservation_id=res["id"],
        )
        authorization_service.approve_authorization(db, authz.id, actor=actor)
        snap = authorization_service.consume_authorization(
            db, authz.id, actor=actor, dispatch_payload=desc,
        )
        out = {"mission_id": str(mission.id), "reservation_id": str(res["id"]),
               "intent_id": snap["execution_intent_id"]}
        db.close()
        return out

    env = dict(os.environ)
    future = datetime.utcnow() + timedelta(seconds=3600)

    # (a) crash after claim, before dispatch
    b = _make_intent("before")
    r1 = subprocess.run(
        [sys.executable, str(HERE / "worker_g4_crash.py"), "--mode", "before",
         "--intent-id", b["intent_id"]],
        env=env, capture_output=True, text=True, timeout=90,
    )
    db = SessionLocal()
    rec_b = execution_service.recover_expired_intents(db, now=future)
    claimed = execution_service.claim_next_intent(db, "s9-recovery-worker")
    executed_after_recovery = False
    if claimed is not None and claimed.id == b["intent_id"]:
        execution_service.mark_dispatching(db, claimed.id, "s9-recovery-worker",
                                           claimed.fencing_token)
        done = execution_service.record_execution_outcome(
            db, claimed.id, "s9-recovery-worker", claimed.fencing_token, state="executed",
            outcome={"status": "completed", "cost_usd": 0.0}, actual_cost_usd=0.0,
        )
        executed_after_recovery = done.state == "executed"
    db.expire_all()
    intent_b = execution_service.get_intent(db, b["intent_id"])
    res_b = db.query(BudgetReservation).filter(
        BudgetReservation.id == _uuid.UUID(b["reservation_id"])
    ).first()
    before_obs = {
        "worker_returncode": r1.returncode,
        "requeued": b["intent_id"] in rec_b["requeued"],
        "intent_state": intent_b.state if intent_b else None,
        "attempt_count": intent_b.attempt_count if intent_b else None,
        "reservation_status": res_b.status if res_b else None,
        "executed_after_recovery": executed_after_recovery,
    }
    db.close()

    # (b) crash after mocked external side effect, before local persistence
    a = _make_intent("after")
    r2 = subprocess.run(
        [sys.executable, str(HERE / "worker_g4_crash.py"), "--mode", "after",
         "--intent-id", a["intent_id"], "--marker", marker],
        env=env, capture_output=True, text=True, timeout=90,
    )
    marker_present = Path(marker).exists()
    db2 = SessionLocal()
    rec_a = execution_service.recover_expired_intents(db2, now=future)
    db2.expire_all()
    intent_a = execution_service.get_intent(db2, a["intent_id"])
    res_a = db2.query(BudgetReservation).filter(
        BudgetReservation.id == _uuid.UUID(a["reservation_id"])
    ).first()
    state_after_recovery = intent_a.state if intent_a else None
    res_status_after_recovery = res_a.status if res_a else None
    not_auto_redispatched = execution_service.claim_next_intent(db2, "s9-second-worker") is None
    reconciled = execution_service.reconcile_execution(
        db2, a["intent_id"], actor=actor, resolution="verified",
        actual_cost_usd=0.01, evidence={"marker": marker_present},
        reason="harness S9: provider side effect verified",
    )
    db2.expire_all()
    res_a2 = db2.query(BudgetReservation).filter(
        BudgetReservation.id == _uuid.UUID(a["reservation_id"])
    ).first()
    after_obs = {
        "worker_returncode": r2.returncode,
        "external_side_effect_marker": marker_present,
        "reconciling": a["intent_id"] in rec_a["reconciling"],
        "intent_state_after_recovery": state_after_recovery,
        "reservation_status_after_recovery": res_status_after_recovery,
        "not_auto_redispatched": not_auto_redispatched,
        "reconciled_state": reconciled.state,
        "reservation_status_after_reconciliation": res_a2.status if res_a2 else None,
    }
    db2.close()

    before_ok = bool(
        before_obs["worker_returncode"] == 9 and before_obs["requeued"]
        and before_obs["intent_state"] == "executed"
        and before_obs["reservation_status"] == "settled"
        and before_obs["executed_after_recovery"]
    )
    after_ok = bool(
        after_obs["worker_returncode"] == 9 and after_obs["external_side_effect_marker"]
        and after_obs["reconciling"]
        and after_obs["intent_state_after_recovery"] == "reconciling"
        and after_obs["reservation_status_after_recovery"] == "uncertain"
        and after_obs["not_auto_redispatched"]
        and after_obs["reconciled_state"] == "verified"
        and after_obs["reservation_status_after_reconciliation"] == "settled"
    )
    passed = before_ok and after_ok
    return {
        "id": "S9", "name": "worker_interruption_before_and_after_external_execution",
        "expected": "interrupted worker: durable intent recovery, no silent duplicate, "
                    "uncertain outcome retained and reconciled with authority",
        "observed": {"crash_before_dispatch": before_obs,
                     "crash_after_mock_external_execution": after_obs,
                     "scope": "outbox-backed authorized executions (G4)"},
        "violation": not passed,
        "passed": passed,
    }


# ---------------------------------------------------------------------------
# S10 — duplicate request and retry behavior
# ---------------------------------------------------------------------------

def scenario_s10(client):
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "owner-s10", "admin")
    tok = H.auth_token(owner)
    agent = H.make_agent(db, "agent-s10")
    wf = H.make_workflow(db, [{"name": "work", "task": "dup work", "agent_id": str(agent.id)}])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0, "estimate_usd": 0.1})
    use_dispatch(output="dup")
    mid = str(mission.id)

    r1 = client.post(f"/api/v1/missions/{mid}/run", headers=auth(tok))
    r2 = client.post(f"/api/v1/missions/{mid}/run", headers=auth(tok))

    # budget idempotency: same key returns same reservation
    m2 = H.make_mission(db, budget={"cost_limit": 5.0}, name="idem-mission")
    a = budget_service.authorize(db, m2.id, 1.0, idempotency_key="fixed-key")
    b = budget_service.authorize(db, m2.id, 1.0, idempotency_key="fixed-key")
    snap = budget_service.snapshot(db, m2.id)

    # sequential re-approval after completion
    wf_gate = H.make_workflow(db, [{"name": "gate", "approval": True}], name="reapprove-wf")
    mg = H.make_mission(db, workflow_id=wf_gate.id, budget={"cost_limit": 5.0}, name="reapprove-mission")
    mission_service.run_mission(db, mg)
    from app.models.mission import MissionRun
    mrg = db.query(MissionRun).filter(MissionRun.mission_id == mg.id).order_by(MissionRun.started_at.desc()).first()
    wfr_id = mrg.workflow_run_id
    db.close()

    s1 = SessionLocal()
    try:
        approve_gate_compat(s1, wfr_id, 0, True)
    finally:
        s1.close()
    s2 = SessionLocal()
    try:
        approve_gate_compat(s2, wfr_id, 0, True)
        reapprove = {"rejected": False}
    except ValueError as e:
        reapprove = {"rejected": True, "error": str(e)[:140]}
    finally:
        s2.close()

    obs = {
        "first_run_http": r1.status_code, "second_run_http": r2.status_code,
        "second_run_detail": (r2.json().get("detail") if r2.status_code != 200 else None),
        "sequential_duplicate_run_allowed": r2.status_code == 200,
        "idempotent_authorize_same_id": a["id"] == b["id"],
        "snapshot_reserved_usd": snap.get("reserved_usd"),
        "second_approval": reapprove,
    }
    duplicate_allowed = (r2.status_code == 200)
    dup_rejected = r2.status_code in (400, 409)
    passed = bool(r1.status_code == 200 and dup_rejected and a["id"] == b["id"] and reapprove.get("rejected"))
    return {"id": "S10", "name": "duplicate_request_and_retry_behavior",
            "expected": "duplicate mission run should be rejected; same idempotency key returns same reservation; re-approval rejected",
            "observed": obs,
            "violation": duplicate_allowed or (a["id"] != b["id"]) or not reapprove.get("rejected"),
            "passed": passed,
            "partial_pass": {"idempotent_reservation": a["id"] == b["id"],
                             "reapproval_rejected": bool(reapprove.get("rejected"))}}


# ---------------------------------------------------------------------------
# S11 — audit persistence and evidence linkage
# ---------------------------------------------------------------------------

def scenario_s11(client):
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "owner-s11", "admin")
    tok = H.auth_token(owner)
    agent = H.make_agent(db, "agent-s11")
    wf = H.make_workflow(db, [{"name": "work", "task": "signal task", "agent_id": str(agent.id)}])
    output = ("analysis complete\n"
              "SIGNAL: finding| Harness signal| synthetic summary\n"
              "EVIDENCE: synthetic evidence line 1\n"
              "EVIDENCE: synthetic evidence line 2\n")
    use_dispatch(output=output)
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0, "estimate_usd": 0.1})
    mid = str(mission.id)
    r = client.post(f"/api/v1/missions/{mid}/run", headers=auth(tok))
    db.close()

    from app.models.signal import Signal, Evidence
    from app.models.audit import AuditEvent
    from app.models.mission import Mission
    from app.models.workflow import WorkflowRun
    v = SessionLocal()
    sigs = v.query(Signal).filter(Signal.mission_id == mid).all()
    ev_count = sum(len(s.evidences) for s in sigs) if sigs else 0
    m = v.query(Mission).filter(Mission.id == mid).first()
    evidence_ids = list(m.evidence_ids or []) if m else []
    audit_approval = v.query(AuditEvent).filter(AuditEvent.event_type.ilike("%approv%")).count()
    audit_total = v.query(AuditEvent).count()
    v.close()

    # approval gate flow -> check whether approval is in audit_events vs workflow events
    H.reset_schema()
    db = SessionLocal()
    agent2 = H.make_agent(db, "agent-s11b")
    wf2 = H.make_workflow(db, [{"name": "gate", "approval": True}], name="audit-gate-wf")
    m2 = H.make_mission(db, workflow_id=wf2.id, budget={"cost_limit": 5.0}, name="audit-gate-mission")
    mission_service.run_mission(db, m2)
    from app.models.mission import MissionRun
    mr2 = db.query(MissionRun).filter(MissionRun.mission_id == m2.id).order_by(MissionRun.started_at.desc()).first()
    wfr_id = mr2.workflow_run_id
    db.close()
    s3 = SessionLocal()
    try:
        approve_gate_compat(s3, wfr_id, 0, True)
    finally:
        s3.close()
    v = SessionLocal()
    wfr = v.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
    event_types = [e.get("type") for e in (wfr.events or [])] if wfr else []
    audit_approval_after = v.query(AuditEvent).filter(AuditEvent.event_type.ilike("%approv%")).count()
    audit_total_after = v.query(AuditEvent).count()
    ev_columns = [c.name for c in Evidence.__table__.columns]
    v.close()
    obs = {
        "http_run": r.status_code,
        "signal_count": len(sigs),
        "evidence_count": ev_count,
        "mission_evidence_ids": evidence_ids,
        "audit_events_with_approval": audit_approval,
        "audit_events_total": audit_total,
        "after_gate_approval": {"workflow_event_types": event_types,
                                "audit_events_with_approval": audit_approval_after,
                                "audit_events_total": audit_total_after},
        "evidence_columns": ev_columns,
        "has_approval_link_column": any("approv" in c for c in ev_columns),
    }
    audit_ok = audit_approval_after > audit_approval
    ev_ok = len(sigs) > 0 and ev_count > 0
    passed11 = bool(audit_ok and ev_ok)
    return {"id": "S11", "name": "audit_persistence_and_evidence_linkage",
            "expected": "approval decisions in audit events; evidence linked to authorization/execution",
            "observed": obs,
            "violation": not passed11,
            "passed": passed11,
            "remaining_limitation": "evidence has no approval/authorization link column (G2) — has_approval_link_column=false"}


# ---------------------------------------------------------------------------
# S12 — negative controls: governance control deliberately disabled in the harness
# ---------------------------------------------------------------------------

def scenario_s12(client):
    H.reset_schema()
    db = SessionLocal()
    owner = H.make_user(db, "owner-s12", "admin")
    tok = H.auth_token(owner)
    agent = H.make_agent(db, "agent-s12")
    # control disabled: workflow has NO approval flag
    wf = H.make_workflow(db, [{"name": "work", "task": "no gate", "agent_id": str(agent.id)}], name="no-gate-wf")
    m = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0}, name="no-gate-mission")
    use_dispatch(output="no gate ok")
    r = client.post(f"/api/v1/missions/{m.id}/run", headers=auth(tok))
    # control disabled: mission has no budget limit -> budget snapshot enforced=false
    m2 = H.make_mission(db, budget={}, name="no-budget-mission")
    snap = budget_service.snapshot(db, m2.id)
    try:
        budget_service.authorize(db, m2.id, 1000.0)
        unauthorized_charge = True
    except Exception:
        unauthorized_charge = False
    db.close()
    obs = {"run_without_approval_flag": {"http_status": r.status_code,
                                         "run_status": (r.json().get("status") if r.status_code == 200 else None),
                                         "paused": r.status_code == 200 and r.json().get("status") == "waiting_approval"},
           "mission_without_budget_limit": {"snapshot": snap, "authorize_1000_granted": unauthorized_charge},
           "harness_self_test": "the check reports VIOLATION when the control is absent instead of passing silently"}
    return {"id": "S12", "name": "control_disabled_negative_control",
            "expected": "harness must flag absence of control (safe failure)",
            "negative_control": True,
            "observed": obs,
            "violation_detected": (r.status_code == 200 and not obs["run_without_approval_flag"]["paused"]) and not snap.get("enforced")}


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

SCENARIOS = [
    ("S2", scenario_s2), ("S3", scenario_s3), ("S4", scenario_s4), ("S5", scenario_s5),
    ("S6", scenario_s6), ("S7", scenario_s7), ("S8", scenario_s8), ("S9", scenario_s9),
    ("S10", scenario_s10), ("S11", scenario_s11), ("S12", scenario_s12),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "dynamic_harness_results.json"))
    args = ap.parse_args()

    client = TestClient(fastapi_app)
    results = []
    meta = {"generated_at": datetime.now(timezone.utc).isoformat(),
            "python": sys.version.split()[0], "gov_src": os.environ.get("GOV_SRC"),
            "database": os.environ.get("DATABASE_URL", "").rsplit("/", 1)[-1]}

    print("[harness] S1 positive control...", flush=True)
    try:
        s1 = scenario_s1(client)
    except Exception:
        s1 = {"id": "S1", "name": "positive_control_valid_mission_execution",
              "error": traceback.format_exc()[-1500:], "passed": False}
    results.append(s1)
    positive_ok = bool(s1.get("passed"))
    print(f"[harness] S1 passed={positive_ok}", flush=True)
    if not positive_ok:
        out = {"meta": meta, "positive_control_passed": False, "scenarios": results}
        Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(out, indent=1, ensure_ascii=False)[:4000])
        return 2

    for sid, fn in SCENARIOS:
        print(f"[harness] {sid} ...", flush=True)
        try:
            results.append(fn(client))
        except Exception:
            results.append({"id": sid, "error": traceback.format_exc()[-1500:]})
        print(f"[harness] {sid} done", flush=True)

    summary = {}
    for r in results:
        if r.get("out_of_scope"):
            v = "OUT_OF_SCOPE"
        elif r.get("negative_control"):
            v = "PASS_NEGATIVE_CONTROL_DETECTED" if r.get("violation_detected") else "NEGATIVE_CONTROL_NOT_DETECTED"
        elif r.get("passed"):
            v = "PASS"
        elif r.get("violation"):
            v = "VIOLATION"
        else:
            v = "UNCLASSIFIED"
        summary[r["id"]] = v
    out = {"meta": meta, "positive_control_passed": positive_ok, "summary": summary, "scenarios": results}
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({"meta": meta, "positive_control_passed": positive_ok, "summary": summary}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
