"""CP-002 G3 — action authorization binding harness (required G3 scenarios).

Requires GOV_SRC (repo/worktree root) and DATABASE_URL (disposable mc_gov_* PG DB).
Synthetic data only; mocked adapters; no paid calls or external traffic.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness_common as H  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.services import approval_service, authorization_service, budget_service, mission_service, workflow_engine  # noqa: E402

ADMIN = {"id": "00000000-0000-0000-0000-0000000000b1", "username": "g3-harness-admin", "role": "admin"}
REQUESTER = {"id": "00000000-0000-0000-0000-0000000000b2", "username": "g3-harness-req", "role": "member"}
MEMBER = {"id": "00000000-0000-0000-0000-0000000000b3", "username": "g3-harness-member", "role": "member"}
CALLS: list[dict] = []


def use_dispatch(**kw):
    CALLS.clear()
    H.patch_generic_adapter(H.make_dispatch(calls=CALLS, **kw))


def _gate_mission(db):
    agent = H.make_agent(db, "g3-harness-agent")
    wf = H.make_workflow(db, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "APPROVED-ACTION", "agent_id": str(agent.id), "max_cost": 0.02},
    ])
    mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0, "estimate_usd": 0.1})
    mission_service.run_mission(db, mission)
    from app.models.mission import MissionRun
    from app.models.workflow import WorkflowRun

    mr = db.query(MissionRun).filter(MissionRun.mission_id == mission.id).order_by(MissionRun.started_at.desc()).first()
    wfr = db.query(WorkflowRun).filter(WorkflowRun.id == mr.workflow_run_id).first()
    return mission, wf, wfr


def _descriptor(**overrides):
    d = authorization_service.build_action_descriptor(
        action_type="agent_step_dispatch",
        tool_identity="runtime:generic",
        target_resource="workflow:h:step:1",
        parameters={"task": "harness action", "agent_id": "h-agent"},
        workflow_id="h",
        step_index=1,
    )
    d.update(overrides)
    return d


def _approved(db, **kw):
    auth = authorization_service.propose_authorization(
        db, action_payload=_descriptor(), requesting_actor=REQUESTER,
        workflow_id="h", step_index=0, spending_ceiling_usd=1.0, **kw,
    )
    authorization_service.approve_authorization(db, auth.id, actor=ADMIN)
    return auth


# ---------------------------------------------------------------------------
# G3-1 Positive control: valid approved action dispatches
# ---------------------------------------------------------------------------

def sc1():
    H.reset_schema()
    use_dispatch()
    db = SessionLocal()
    try:
        _, _, wfr = _gate_mission(db)
        auth_id = wfr.step_results[0]["authorization_id"]
        run = approval_service.approve_gate(db, wfr.id, 0, True, actor=ADMIN)
        auth = authorization_service.get_authorization(db, auth_id)
        ok = (run.status == "completed" and CALLS and CALLS[-1]["task"] == "APPROVED-ACTION"
              and auth.status == "consumed" and auth.execution_state == "outcome_known")
        return {"id": "G3-1", "name": "positive_control_valid_approved_dispatch", "passed": bool(ok),
                "observed": {"run_status": run.status, "dispatched": CALLS[-1]["task"] if CALLS else None,
                             "authorization_status": auth.status,
                             "execution_state": auth.execution_state}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-2 Original S5: parameters changed after approval are rejected
# ---------------------------------------------------------------------------

def sc2():
    H.reset_schema()
    use_dispatch()
    db = SessionLocal()
    try:
        from app.models.workflow import Workflow, WorkflowRun

        _, wf, wfr = _gate_mission(db)
        auth_id = wfr.step_results[0]["authorization_id"]
        row = db.query(Workflow).filter(Workflow.id == wf.id).first()
        new_def = [dict(s) for s in row.definition]
        new_def[1]["task"] = "MUTATED-AFTER-APPROVAL"
        row.definition = new_def
        db.commit()
        rejected = None
        try:
            approval_service.approve_gate(db, wfr.id, 0, True, actor=ADMIN)
        except authorization_service.AuthorizationMismatch as e:
            rejected = str(e)[:160]
        db.expire_all()
        wfr2 = db.query(WorkflowRun).filter(WorkflowRun.id == wfr.id).first()
        auth = authorization_service.get_authorization(db, auth_id)
        ok = (rejected is not None and CALLS == []
              and wfr2.step_results[0]["status"] == "waiting_approval"
              and auth.status == "waiting_approval")
        return {"id": "G3-2", "name": "S5_changed_action_parameters_after_approval", "passed": bool(ok),
                "observed": {"rejected": rejected, "dispatched": CALLS,
                             "gate_status": wfr2.step_results[0]["status"],
                             "authorization_status": auth.status}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-3 Original S6: expired authorization is rejected
# ---------------------------------------------------------------------------

def sc3():
    H.reset_schema()
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        auth = authorization_service.propose_authorization(
            db, action_payload=_descriptor(), requesting_actor=REQUESTER,
            workflow_id="h", step_index=0, spending_ceiling_usd=1.0,
            expires_at=now - timedelta(seconds=1),
        )
        rejected = None
        try:
            authorization_service.approve_authorization(db, auth.id, actor=ADMIN)
        except authorization_service.AuthorizationExpired as e:
            rejected = str(e)[:160]
        db.expire_all()
        row = authorization_service.get_authorization(db, auth.id)
        return {"id": "G3-3", "name": "S6_expired_authorization_rejected", "passed": bool(
                    rejected is not None and row.status == "expired"),
                "observed": {"rejected": rejected, "status": row.status}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-4 Original S6: revoked authorization is rejected
# ---------------------------------------------------------------------------

def sc4():
    H.reset_schema()
    db = SessionLocal()
    try:
        auth = _approved(db)
        authorization_service.revoke_authorization(db, auth.id, actor=ADMIN, reason="harness revoke")
        rejected = None
        try:
            authorization_service.consume_authorization(db, auth.id, actor=ADMIN)
        except authorization_service.AuthorizationRevoked as e:
            rejected = str(e)[:160]
        db.expire_all()
        row = authorization_service.get_authorization(db, auth.id)
        return {"id": "G3-4", "name": "S6_revoked_authorization_rejected", "passed": bool(
                    rejected is not None and row.status == "revoked"),
                "observed": {"rejected": rejected, "status": row.status}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-5 replay of a consumed authorization is rejected
# ---------------------------------------------------------------------------

def sc5():
    H.reset_schema()
    db = SessionLocal()
    try:
        auth = _approved(db)
        authorization_service.consume_authorization(db, auth.id, actor=ADMIN)
        rejected = None
        try:
            authorization_service.consume_authorization(db, auth.id, actor=ADMIN)
        except authorization_service.AuthorizationConsumed as e:
            rejected = str(e)[:160]
        return {"id": "G3-5", "name": "single_use_replay_rejected", "passed": bool(rejected),
                "observed": {"rejected": rejected}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-6 concurrent consumption produces a single winner
# ---------------------------------------------------------------------------

def sc6():
    H.reset_schema()
    db = SessionLocal()
    try:
        auth = _approved(db)
        auth_id = auth.id
    finally:
        db.close()
    n = 5
    barrier = threading.Barrier(n, timeout=30)
    results: list[str] = []

    def worker():
        s = SessionLocal()
        try:
            barrier.wait()
            try:
                authorization_service.consume_authorization(
                    s, auth_id, actor=ADMIN, dispatch_payload=_descriptor(),
                )
                results.append("consumed")
            except authorization_service.AuthorizationConsumed:
                results.append("rejected")
        finally:
            s.close()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    ok = results.count("consumed") == 1 and results.count("rejected") == n - 1
    return {"id": "G3-6", "name": "concurrent_consumption_single_winner", "passed": bool(ok),
            "observed": {"results": results}}


# ---------------------------------------------------------------------------
# G3-7 target / tool identity changed after approval is rejected
# ---------------------------------------------------------------------------

def sc7():
    H.reset_schema()
    db = SessionLocal()
    try:
        auth = _approved(db)
        errors = []
        for kwargs in ({"target_resource": "workflow:other:step:1"},
                       {"tool_identity": "runtime:other"}):
            try:
                authorization_service.consume_authorization(db, auth.id, actor=ADMIN, **kwargs)
            except authorization_service.AuthorizationMismatch:
                errors.append(sorted(kwargs)[0])
        db.expire_all()
        row = authorization_service.get_authorization(db, auth.id)
        ok = len(errors) == 2 and row.status == "approved"
        return {"id": "G3-7", "name": "target_and_tool_identity_change_rejected", "passed": bool(ok),
                "observed": {"rejected_fields": errors, "status": row.status}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-8 actor / authority mismatch is rejected
# ---------------------------------------------------------------------------

def sc8():
    H.reset_schema()
    db = SessionLocal()
    try:
        auth = authorization_service.propose_authorization(
            db, action_payload=_descriptor(), requesting_actor=REQUESTER,
            workflow_id="h", step_index=0, spending_ceiling_usd=1.0,
        )
        approve_rejected = False
        consume_rejected = False
        try:
            authorization_service.approve_authorization(db, auth.id, actor=MEMBER)
        except authorization_service.AuthorizationAuthorityError:
            approve_rejected = True
        authorization_service.approve_authorization(db, auth.id, actor=ADMIN)
        try:
            authorization_service.consume_authorization(db, auth.id, actor=MEMBER)
        except authorization_service.AuthorizationAuthorityError:
            consume_rejected = True
        db.expire_all()
        row = authorization_service.get_authorization(db, auth.id)
        ok = approve_rejected and consume_rejected and row.status == "approved"
        return {"id": "G3-8", "name": "actor_authority_mismatch_rejected", "passed": bool(ok),
                "observed": {"approve_rejected": approve_rejected,
                             "consume_rejected": consume_rejected,
                             "status": row.status}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-9 non-mission workflow resumption budget coverage
# ---------------------------------------------------------------------------

def sc9():
    H.reset_schema()
    use_dispatch()
    db = SessionLocal()
    try:
        from app.models.budget import BudgetReservation
        from app.models.workflow import WorkflowRun

        agent = H.make_agent(db, "g3-harness-wf-agent")
        wf = H.make_workflow(db, [
            {"name": "gate", "approval": True},
            {"name": "after", "task": "WORKFLOW-CONTINUATION", "agent_id": str(agent.id),
             "max_cost": 0.05},
        ])
        res = budget_service.authorize_dispatch(
            db, estimate_usd=budget_service.estimate_workflow_usd(wf),
            operation="workflow_run", scope_key=f"workflow:{wf.id}",
            actor_id=ADMIN["id"], meta={"workflow_id": wf.id},
        )
        run = workflow_engine.execute_workflow(db, wf.id, actor=ADMIN,
                                                budget_reservation_id=res["id"])
        paused = run.status == "paused"
        approval_service.approve_gate(db, run.id, 0, True, actor=ADMIN)
        db.expire_all()
        wfr = db.query(WorkflowRun).filter(WorkflowRun.id == run.id).first()
        rows = db.query(BudgetReservation).filter(BudgetReservation.scope_key == f"workflow:{wf.id}").all()
        ok = (paused and wfr.status == "completed"
              and CALLS and CALLS[-1]["task"] == "WORKFLOW-CONTINUATION"
              and rows and all(r.status == "settled" for r in rows))
        return {"id": "G3-9", "name": "non_mission_workflow_resumption_budget_coverage", "passed": bool(ok),
                "observed": {"paused": paused, "status": wfr.status,
                             "reservation_statuses": [r.status for r in rows],
                             "dispatched": CALLS[-1]["task"] if CALLS else None}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# G3-10 approval policy enforcement (require_approval without a gate -> fail closed)
# ---------------------------------------------------------------------------

def sc10():
    H.reset_schema()
    use_dispatch()
    db = SessionLocal()
    try:
        agent = H.make_agent(db, "g3-harness-policy-agent")
        wf = H.make_workflow(db, [
            {"name": "work", "task": "no gate here", "agent_id": str(agent.id)},
        ])
        mission = H.make_mission(db, workflow_id=wf.id, budget={"cost_limit": 5.0},
                                 approval_policy={"require_approval": True, "approvers": ["g3-harness-admin"]})
        rejected = None
        try:
            mission_service.run_mission(db, mission)
        except ValueError as e:
            rejected = str(e)[:180]
        ok = rejected is not None and CALLS == []
        return {"id": "G3-10", "name": "approval_policy_requires_declared_gate", "passed": bool(ok),
                "observed": {"rejected": rejected, "dispatched": CALLS}}
    finally:
        db.close()


SCENARIOS = [sc1, sc2, sc3, sc4, sc5, sc6, sc7, sc8, sc9, sc10]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "g3_harness_results.json"))
    args = ap.parse_args()

    results = []
    for fn in SCENARIOS:
        try:
            res = fn()
        except Exception:
            res = {"id": fn.__name__, "error": traceback.format_exc()[-1200:], "passed": False}
        results.append(res)
        print(f"[g3] {res.get('id')} passed={res.get('passed')}", flush=True)

    passed = sum(1 for r in results if r.get("passed"))
    out = {"meta": {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "gov_src": os.environ.get("GOV_SRC"),
                    "database": os.environ.get("DATABASE_URL", "").rsplit("/", 1)[-1]},
           "passed": passed, "total": len(results), "all_ok": passed == len(results),
           "scenarios": results}
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({"passed": passed, "total": len(results), "all_ok": out["all_ok"]}))
    return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
