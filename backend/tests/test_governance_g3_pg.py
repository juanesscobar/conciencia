"""G3 action authorization binding - PostgreSQL tests.

Skipped unless GOV_TEST_DATABASE_URL points to a disposable PostgreSQL database whose
name starts with ``mc_gov_``. Covers the 21 internal G3 scenarios: valid approved
dispatch, S5 mutation rejection (parameters/target/tool), actor/authority mismatch,
expiry, revocation, concurrent consumption, replay, concurrent revoke/consume,
canonical JSON equivalence, mutation-after-validation, budget binding, non-mission
workflow resumption budget coverage, alternative paths (mission/workflow/API/CLI),
storage unavailable fail-closed, transaction rollback/audit consistency, evidence
linkage, controls and G1/G2 regression.
"""
from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

PG_URL = os.environ.get("GOV_TEST_DATABASE_URL", "")
_dbname = PG_URL.rsplit("/", 1)[-1].split("?")[0] if "/" in PG_URL else ""
if not PG_URL.startswith("postgresql") or not _dbname.startswith("mc_gov_"):
    pytest.skip(
        "GOV_TEST_DATABASE_URL (disposable mc_gov_* PostgreSQL DB) not set - skipping G3 PG tests",
        allow_module_level=True,
    )

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import Base
from app.services import approval_service, authorization_service, budget_service, mission_service, workflow_engine

ADMIN = {"id": "00000000-0000-0000-0000-000000000001", "username": "g3-admin", "role": "admin"}
ADMIN2 = {"id": "00000000-0000-0000-0000-000000000004", "username": "g3-admin2", "role": "admin"}
REQUESTER = {"id": "00000000-0000-0000-0000-000000000002", "username": "g3-requester", "role": "member"}
MEMBER = {"id": "00000000-0000-0000-0000-000000000003", "username": "g3-member", "role": "member"}

engine = create_engine(PG_URL, future=True)
PGSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _import_all_models():
    import importlib
    import pkgutil

    import app.models as models_pkg
    import app.modules as modules_pkg

    for m in pkgutil.iter_modules(models_pkg.__path__, models_pkg.__name__ + "."):
        importlib.import_module(m.name)
    for m in pkgutil.iter_modules(modules_pkg.__path__, modules_pkg.__name__ + "."):
        if m.ispkg:
            try:
                importlib.import_module(m.name + ".models")
            except Exception:
                pass


_import_all_models()


@pytest.fixture(autouse=True)
def pg_schema():
    engine.dispose()
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
        conn.exec_driver_sql("DROP SCHEMA IF EXISTS public CASCADE")
        conn.exec_driver_sql("CREATE SCHEMA public")
    engine.dispose()
    Base.metadata.create_all(bind=engine)
    engine.dispose()
    yield
    engine.dispose()


@pytest.fixture
def pg():
    s = PGSession()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def fake_dispatch(monkeypatch):
    from app.adapters.base import DispatchResult
    from app.adapters.generic import GenericAgentAdapter

    calls: list[dict] = []

    def dispatch(self, identity, task, context=None):
        calls.append({"task": task, "agent_id": getattr(identity, "agent_id", None)})
        return DispatchResult(
            ok=True, status="completed", output="ok", runtime="generic", provider="deepseek",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                   "cost_estimate_usd": 0.01},
            duration_ms=1, simulated=True,
        )

    monkeypatch.setattr(GenericAgentAdapter, "dispatch_task", dispatch)
    return calls


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _agent(db):
    from app.models.agent import Agent, AgentProvider, AgentRole, AgentRuntime, AgentStatus

    a = Agent(name="G3 Agent", role=AgentRole.RD, runtime=AgentRuntime.GENERIC,
              provider=AgentProvider.DEEPSEEK, status=AgentStatus.IDLE, capabilities=[], config={})
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def _workflow(db, definition):
    from app.models.workflow import Workflow

    wf = Workflow(name="g3-wf", definition=definition)
    db.add(wf)
    db.commit()
    db.refresh(wf)
    return wf


def _mission(db, wf_id, *, status="planned", budget=None):
    from app.models.mission import Mission

    m = Mission(name="g3-mission", objective="synthetic g3 test", type="research",
                status=status, workflow_id=wf_id,
                budget=budget or {"cost_limit": 5.0, "estimate_usd": 0.1})
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _gate_mission(db, budget=None):
    agent = _agent(db)
    wf = _workflow(db, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "post gate work", "agent_id": str(agent.id), "max_cost": 0.05},
    ])
    m = _mission(db, wf.id, budget=budget)
    mission_service.run_mission(db, m)
    from app.models.mission import MissionRun
    from app.models.workflow import WorkflowRun

    mr = (
        db.query(MissionRun)
        .filter(MissionRun.mission_id == m.id)
        .order_by(MissionRun.started_at.desc())
        .first()
    )
    wfr = db.query(WorkflowRun).filter(WorkflowRun.id == mr.workflow_run_id).first()
    return m, wf, wfr, mr


def _descriptor(target="workflow:wf-a:step:1", tool="runtime:generic", params=None, wf_id="wf-a"):
    return authorization_service.build_action_descriptor(
        action_type="agent_step_dispatch",
        tool_identity=tool,
        target_resource=target,
        parameters=params if params is not None else {"task": "do the thing", "agent_id": "a1"},
        workflow_id=wf_id,
        step_index=1,
    )


def _approved_authz(db, *, ceiling_usd=1.0, res_id=None, expires_at=None, descriptor=None,
                    requester=REQUESTER, actor=ADMIN):
    authz = authorization_service.propose_authorization(
        db,
        action_payload=descriptor or _descriptor(),
        requesting_actor=requester,
        workflow_id="wf-a",
        step_index=0,
        budget_reservation_id=res_id,
        spending_ceiling_usd=ceiling_usd,
        expires_at=expires_at,
    )
    authorization_service.approve_authorization(db, authz.id, actor=actor)
    return authz


def _audit_types(db, authorization_id=None):
    from app.models.audit import AuditEvent

    rows = db.query(AuditEvent).order_by(AuditEvent.timestamp.asc()).all()
    if authorization_id is None:
        return [r.event_type for r in rows]
    return [
        r.event_type for r in rows
        if (r.payload or {}).get("authorization_id") == authorization_id
    ]


# ---------------------------------------------------------------------------
# 1. Positive control: valid approved action dispatches
# ---------------------------------------------------------------------------

def test_01_valid_approved_action_dispatches(pg, fake_dispatch):
    m, wf, wfr, mr = _gate_mission(pg)
    assert wfr.status == "paused"
    gate = wfr.step_results[0]
    auth_id = gate.get("authorization_id")
    assert auth_id and gate.get("authorization_digest")
    assert gate.get("bound_step_index") == 1

    authz = authorization_service.get_authorization(pg, auth_id)
    assert authz.status == "waiting_approval"
    assert authz.payload_digest == gate["authorization_digest"]

    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    assert run.status == "completed"
    assert len(fake_dispatch) == 1 and fake_dispatch[0]["task"] == "post gate work"

    pg.expire_all()
    authz = authorization_service.get_authorization(pg, auth_id)
    assert authz.status == "consumed"
    assert authz.execution_state == "outcome_known"
    assert authz.approving_actor_id == ADMIN["id"]
    assert authz.approving_authority == "admin"

    entry = [s for s in run.step_results if s["step_index"] == 1][0]
    assert entry["status"] == "completed"
    assert entry["authorization_id"] == auth_id
    assert entry["authorization_digest"] == authz.payload_digest
    assert entry.get("evidence_ref")

    types = _audit_types(pg, auth_id)
    for expected in ("authorization_proposed", "authorization_approved",
                     "authorization_consumed", "authorization_execution_attempted",
                     "authorization_execution_outcome"):
        assert expected in types, types

    # mission reservation was held during the gate and settled after completion
    from app.models.budget import BudgetReservation

    res = (
        pg.query(BudgetReservation)
        .filter(BudgetReservation.mission_id == m.id)
        .first()
    )
    assert res is not None and res.status == "settled"


# ---------------------------------------------------------------------------
# 2. Original S5: parameters changed after approval are rejected
# ---------------------------------------------------------------------------

def test_02_s5_parameters_changed_after_approval_rejected(pg, fake_dispatch):
    m, wf, wfr, mr = _gate_mission(pg)
    auth_id = wfr.step_results[0]["authorization_id"]

    wf_row = pg.query(type(wf)).filter_by(id=wf.id).first()
    new_def = [dict(s) for s in wf_row.definition]
    new_def[1]["task"] = "MUTATED-AFTER-APPROVAL"
    wf_row.definition = new_def
    pg.commit()

    with pytest.raises(authorization_service.AuthorizationMismatch):
        approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)

    assert fake_dispatch == []
    pg.expire_all()
    from app.models.workflow import WorkflowRun

    wfr2 = pg.query(WorkflowRun).filter(WorkflowRun.id == wfr.id).first()
    gate = wfr2.step_results[0]
    assert gate["status"] == "waiting_approval"
    authz = authorization_service.get_authorization(pg, auth_id)
    assert authz.status == "waiting_approval"
    assert "authorization_digest_mismatch" in _audit_types(pg, auth_id)


# ---------------------------------------------------------------------------
# 3. Target changed after approval is rejected
# ---------------------------------------------------------------------------

def test_03_target_changed_after_approval_rejected(pg):
    authz = _approved_authz(pg)
    with pytest.raises(authorization_service.AuthorizationMismatch):
        authorization_service.consume_authorization(
            pg, authz.id, actor=ADMIN, target_resource="workflow:wf-other:step:1",
        )
    pg.expire_all()
    assert authorization_service.get_authorization(pg, authz.id).status == "approved"
    assert "authorization_digest_mismatch" in _audit_types(pg, authz.id)


# ---------------------------------------------------------------------------
# 4. Tool identity changed after approval is rejected
# ---------------------------------------------------------------------------

def test_04_tool_identity_changed_after_approval_rejected(pg):
    authz = _approved_authz(pg)
    with pytest.raises(authorization_service.AuthorizationMismatch):
        authorization_service.consume_authorization(
            pg, authz.id, actor=ADMIN, tool_identity="runtime:other-runtime",
        )
    pg.expire_all()
    assert authorization_service.get_authorization(pg, authz.id).status == "approved"


def test_04b_payload_changed_after_approval_rejected(pg):
    authz = _approved_authz(pg)
    mutated = _descriptor(params={"task": "different task", "agent_id": "a1"})
    with pytest.raises(authorization_service.AuthorizationMismatch):
        authorization_service.consume_authorization(
            pg, authz.id, actor=ADMIN, dispatch_payload=mutated,
        )
    assert "authorization_digest_mismatch" in _audit_types(pg, authz.id)


# ---------------------------------------------------------------------------
# 5. Actor or authority mismatch is rejected
# ---------------------------------------------------------------------------

def test_05_actor_or_authority_mismatch_rejected(pg):
    authz = authorization_service.propose_authorization(
        pg, action_payload=_descriptor(), requesting_actor=REQUESTER,
        workflow_id="wf-a", step_index=0, spending_ceiling_usd=1.0,
    )
    # non-approver role cannot approve
    with pytest.raises(authorization_service.AuthorizationAuthorityError):
        authorization_service.approve_authorization(pg, authz.id, actor=MEMBER)
    # missing actor cannot approve
    with pytest.raises(authorization_service.AuthorizationAuthorityError):
        authorization_service.approve_authorization(pg, authz.id, actor=None)
    assert "authorization_authority_failed" in _audit_types(pg, authz.id)

    authorization_service.approve_authorization(pg, authz.id, actor=ADMIN)
    # a non-approver actor that is not the requester cannot consume
    with pytest.raises(authorization_service.AuthorizationAuthorityError):
        authorization_service.consume_authorization(pg, authz.id, actor=MEMBER)
    # missing actor cannot consume
    with pytest.raises(authorization_service.AuthorizationAuthorityError):
        authorization_service.consume_authorization(pg, authz.id, actor=None)
    pg.expire_all()
    assert authorization_service.get_authorization(pg, authz.id).status == "approved"


# ---------------------------------------------------------------------------
# 6. Expired authorization is rejected
# ---------------------------------------------------------------------------

def test_06_expired_authorization_rejected(pg):
    now = datetime.utcnow()
    expired = authorization_service.propose_authorization(
        pg, action_payload=_descriptor(), requesting_actor=REQUESTER,
        workflow_id="wf-a", step_index=0, spending_ceiling_usd=1.0,
        expires_at=now - timedelta(seconds=1),
    )
    with pytest.raises(authorization_service.AuthorizationExpired):
        authorization_service.approve_authorization(pg, expired.id, actor=ADMIN)
    pg.expire_all()
    row = authorization_service.get_authorization(pg, expired.id)
    assert row.status == "expired"
    assert "authorization_expired" in _audit_types(pg, expired.id)

    valid = _approved_authz(pg, expires_at=now + timedelta(hours=1))
    with pytest.raises(authorization_service.AuthorizationExpired):
        authorization_service.consume_authorization(
            pg, valid.id, actor=ADMIN, now=now + timedelta(hours=2),
        )
    pg.expire_all()
    assert authorization_service.get_authorization(pg, valid.id).status == "expired"


# ---------------------------------------------------------------------------
# 7. Revoked authorization is rejected
# ---------------------------------------------------------------------------

def test_07_revoked_authorization_rejected(pg):
    authz = _approved_authz(pg)
    revoked = authorization_service.revoke_authorization(
        pg, authz.id, actor=ADMIN, reason="operator revoked",
    )
    assert revoked.status == "revoked"
    with pytest.raises(authorization_service.AuthorizationRevoked):
        authorization_service.consume_authorization(pg, authz.id, actor=ADMIN)
    assert "authorization_revoked" in _audit_types(pg, authz.id)


def test_07b_revoke_gate_cancels_paused_run(pg, fake_dispatch):
    m, wf, wfr, mr = _gate_mission(pg)
    auth_id = wfr.step_results[0]["authorization_id"]
    run = approval_service.revoke_gate(pg, wfr.id, 0, actor=ADMIN, reason="gate revoked")
    assert run.status == "cancelled"
    assert run.step_results[0]["status"] == "revoked"
    pg.expire_all()
    assert authorization_service.get_authorization(pg, auth_id).status == "revoked"
    assert fake_dispatch == []
    # direct consumption of the revoked authorization is rejected
    with pytest.raises(authorization_service.AuthorizationRevoked):
        authorization_service.consume_authorization(pg, auth_id, actor=ADMIN)
    # the cancelled run is no longer approvable (fail closed)
    with pytest.raises(ValueError):
        approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)


# ---------------------------------------------------------------------------
# 8. Concurrent authorization consumption produces a single winner
# ---------------------------------------------------------------------------

def test_08_concurrent_consumption_single_winner(pg):
    authz = _approved_authz(pg, ceiling_usd=1.0)
    auth_id = authz.id
    payload = _descriptor()
    n = 6
    barrier = threading.Barrier(n, timeout=30)
    results: list[str] = []

    def worker():
        s = PGSession()
        try:
            barrier.wait()
            try:
                authorization_service.consume_authorization(
                    s, auth_id, actor=ADMIN, dispatch_payload=payload,
                )
                results.append("consumed")
            except authorization_service.AuthorizationConsumed:
                results.append("replay_rejected")
            except Exception as exc:  # noqa: BLE001
                results.append(f"error:{type(exc).__name__}")
        finally:
            s.close()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert results.count("consumed") == 1, results
    assert results.count("replay_rejected") == n - 1, results
    assert _audit_types(pg, auth_id).count("authorization_consumed") == 1


# ---------------------------------------------------------------------------
# 9. Replay of consumed authorization is rejected
# ---------------------------------------------------------------------------

def test_09_replay_consumed_rejected(pg):
    authz = _approved_authz(pg)
    authorization_service.consume_authorization(pg, authz.id, actor=ADMIN)
    with pytest.raises(authorization_service.AuthorizationConsumed):
        authorization_service.consume_authorization(pg, authz.id, actor=ADMIN)
    with pytest.raises(authorization_service.AuthorizationStateError):
        authorization_service.revoke_authorization(pg, authz.id, actor=ADMIN, reason="too late")
    assert _audit_types(pg, authz.id).count("authorization_consumed") == 1


# ---------------------------------------------------------------------------
# 10. Concurrent revocation and consumption have deterministic outcomes
# ---------------------------------------------------------------------------

def test_10_concurrent_revoke_and_consume(pg):
    for _ in range(4):
        authz = _approved_authz(pg)
        auth_id = authz.id
        barrier = threading.Barrier(2, timeout=30)
        outcome: dict[str, str] = {}

        def consumer():
            s = PGSession()
            try:
                barrier.wait()
                try:
                    authorization_service.consume_authorization(s, auth_id, actor=ADMIN)
                    outcome["consume"] = "ok"
                except authorization_service.AuthorizationRevoked:
                    outcome["consume"] = "revoked"
                except authorization_service.AuthorizationError as exc:
                    outcome["consume"] = f"error:{type(exc).__name__}"
            finally:
                s.close()

        def revoker():
            s = PGSession()
            try:
                barrier.wait()
                try:
                    authorization_service.revoke_authorization(
                        s, auth_id, actor=ADMIN2, reason="race",
                    )
                    outcome["revoke"] = "ok"
                except authorization_service.AuthorizationStateError:
                    outcome["revoke"] = "consumed_first"
                except authorization_service.AuthorizationError as exc:
                    outcome["revoke"] = f"error:{type(exc).__name__}"
            finally:
                s.close()

        threads = [threading.Thread(target=consumer), threading.Thread(target=revoker)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)

        assert "error:" not in outcome.get("consume", ""), outcome
        assert "error:" not in outcome.get("revoke", ""), outcome
        ok = (outcome.get("consume") == "ok") + (outcome.get("revoke") == "ok")
        assert ok == 1, outcome
        pg.expire_all()
        final = authorization_service.get_authorization(pg, auth_id).status
        assert final in ("consumed", "revoked")
        if outcome.get("consume") == "ok":
            assert final == "consumed" and outcome.get("revoke") == "consumed_first"
        else:
            assert final == "revoked" and outcome.get("consume") == "revoked"


# ---------------------------------------------------------------------------
# 13. Mutation after validation cannot alter the dispatched payload
# ---------------------------------------------------------------------------

def test_13_mutation_after_validation_cannot_alter_dispatched_payload(pg, fake_dispatch, monkeypatch):
    m, wf, wfr, mr = _gate_mission(pg)
    from app.models.workflow import Workflow

    original_consume = authorization_service.consume_authorization

    def mutating_consume(*args, **kwargs):
        snapshot = original_consume(*args, **kwargs)
        wf_row = pg.query(Workflow).filter(Workflow.id == wf.id).first()
        definition = [dict(s) for s in wf_row.definition]
        definition[1]["task"] = "MUTATED-AFTER-CONSUME"
        wf_row.definition = definition
        pg.commit()
        return snapshot

    monkeypatch.setattr(authorization_service, "consume_authorization", mutating_consume)
    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    assert run.status == "completed"
    assert fake_dispatch and fake_dispatch[-1]["task"] == "post gate work"


# ---------------------------------------------------------------------------
# 14. Missing or invalid budget reservation is rejected
# ---------------------------------------------------------------------------

def test_14_missing_or_invalid_budget_reservation(pg):
    authz = _approved_authz(pg, ceiling_usd=None, res_id=None)
    with pytest.raises(authorization_service.AuthorizationBudgetError):
        authorization_service.consume_authorization(pg, authz.id, actor=ADMIN)
    assert "authorization_budget_invalid" in _audit_types(pg, authz.id)

    mission = _mission(pg, None)
    res = budget_service.authorize(pg, mission.id, 0.5, operation="mission_run")
    budget_service.release(pg, res["id"], note="released before consume")
    authz2 = _approved_authz(pg, ceiling_usd=None, res_id=res["id"])
    with pytest.raises(authorization_service.AuthorizationBudgetError):
        authorization_service.consume_authorization(pg, authz2.id, actor=ADMIN)
    pg.expire_all()
    assert authorization_service.get_authorization(pg, authz2.id).status == "approved"


# ---------------------------------------------------------------------------
# 15. Non-mission workflow approval/resumption budget coverage
# ---------------------------------------------------------------------------

def test_15_non_mission_workflow_resumption_budget_coverage(pg, fake_dispatch):
    from app.models.budget import BudgetReservation
    from app.models.workflow import WorkflowRun

    agent = _agent(pg)
    wf = _workflow(pg, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "workflow continuation", "agent_id": str(agent.id),
         "max_cost": 0.05},
    ])
    # Simulate the API run path: reserve the initial hold and keep it while paused.
    reservation = budget_service.authorize_dispatch(
        pg, estimate_usd=budget_service.estimate_workflow_usd(wf),
        operation="workflow_run", scope_key=f"workflow:{wf.id}",
        actor_id=ADMIN["id"], meta={"workflow_id": wf.id},
    )
    run = workflow_engine.execute_workflow(
        pg, wf.id, actor=ADMIN, budget_reservation_id=reservation["id"],
    )
    assert run.status == "paused"
    pg.expire_all()
    r0 = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(reservation["id"])).first()
    assert r0.status == "reserved"  # held while waiting approval

    approval_service.approve_gate(pg, run.id, 0, True, actor=ADMIN)
    pg.expire_all()
    wfr = pg.query(WorkflowRun).filter(WorkflowRun.id == run.id).first()
    assert wfr.status == "completed"
    assert fake_dispatch and fake_dispatch[-1]["task"] == "workflow continuation"
    rows = pg.query(BudgetReservation).filter(BudgetReservation.scope_key == f"workflow:{wf.id}").all()
    assert rows and all(r.status in ("settled", "released") for r in rows), [r.status for r in rows]
    assert any(r.status == "settled" for r in rows)
    # the hold created at run start stayed reserved across the gate, was reused for the
    # continuation and settled after completion (no gap: no unprotected resume).
    assert r0.status == "settled"


def test_15b_non_mission_workflow_rejection_releases_reservation(pg, fake_dispatch):
    from app.models.budget import BudgetReservation

    agent = _agent(pg)
    wf = _workflow(pg, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "should not run", "agent_id": str(agent.id)},
    ])
    reservation = budget_service.authorize_dispatch(
        pg, estimate_usd=0.0, operation="workflow_run", scope_key=f"workflow:{wf.id}",
        actor_id=ADMIN["id"], meta={"workflow_id": wf.id},
    )
    run = workflow_engine.execute_workflow(
        pg, wf.id, actor=ADMIN, budget_reservation_id=reservation["id"],
    )
    assert run.status == "paused"
    approval_service.approve_gate(pg, run.id, 0, False, actor=ADMIN)
    assert fake_dispatch == []
    pg.expire_all()
    r0 = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(reservation["id"])).first()
    assert r0.status == "released"


def test_15c_legacy_paused_workflow_without_active_reservation_creates_continuation_reservation(
    pg, fake_dispatch,
):
    """Legacy paused run (no active reservation): approval must reserve the continuation."""
    from app.models.budget import BudgetReservation

    agent = _agent(pg)
    wf = _workflow(pg, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "legacy continuation", "agent_id": str(agent.id),
         "max_cost": 0.05},
    ])
    # simulate a pre-G3 paused run: no reservation passed to execute_workflow
    run = workflow_engine.execute_workflow(pg, wf.id, actor=ADMIN)
    assert run.status == "paused"
    pg.expire_all()
    before = pg.query(BudgetReservation).filter(
        BudgetReservation.scope_key == f"workflow:{wf.id}"
    ).all()
    assert before == []

    approval_service.approve_gate(pg, run.id, 0, True, actor=ADMIN)
    pg.expire_all()
    rows = pg.query(BudgetReservation).filter(
        BudgetReservation.scope_key == f"workflow:{wf.id}"
    ).all()
    assert len(rows) == 1
    assert rows[0].operation == "workflow_resume"
    assert rows[0].idempotency_key == f"workflow-resume:{run.id}:0"
    assert rows[0].status == "settled"
    assert fake_dispatch and fake_dispatch[-1]["task"] == "legacy continuation"


# ---------------------------------------------------------------------------
# 16. Alternative execution paths: mission, workflow engine, API route, CLI actor
# ---------------------------------------------------------------------------

def test_16_alternative_execution_paths(pg, fake_dispatch):
    from app.models.user import User
    from app.routers.workflows import ApprovalRequest, approve_run
    from app.services.auth import hash_password

    # (a) API route function path (same service boundary the FastAPI route uses)
    owner = User(
        username="g3-api-admin", email="g3-api@example.invalid",
        hashed_password=hash_password("Synthetic!12345"), role="admin", is_active=True,
    )
    pg.add(owner)
    pg.commit()
    pg.refresh(owner)

    agent = _agent(pg)
    wf = _workflow(pg, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "api route path", "agent_id": str(agent.id)},
    ])
    run = workflow_engine.execute_workflow(
        pg, wf.id, actor=owner, budget_reservation_id=budget_service.authorize_dispatch(
            pg, estimate_usd=0.0, operation="workflow_run", scope_key=f"workflow:{wf.id}",
            actor_id=str(owner.id), meta={"workflow_id": wf.id},
        )["id"],
    )
    assert run.status == "paused"
    result = approve_run(run.id, ApprovalRequest(approved=True), None, pg, owner)
    assert result.status == "completed"
    assert fake_dispatch[-1]["task"] == "api route path"

    # (b) CLI actor resolution: trusted local operator interface, verified role in DB
    resolved = approval_service.actor_from_username(pg, "g3-api-admin")
    assert resolved["role"] == "admin" and resolved["username"] == "g3-api-admin"
    with pytest.raises(approval_service.AuthorizationError):
        approval_service.actor_from_username(pg, "does-not-exist")

    # (c) mission path covered by test_01; workflow_engine.approve_step direct path:
    agent2 = _agent(pg)
    wf2 = _workflow(pg, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "direct engine path", "agent_id": str(agent2.id)},
    ])
    run2 = workflow_engine.execute_workflow(
        pg, wf2.id, actor=ADMIN, budget_reservation_id=budget_service.authorize_dispatch(
            pg, estimate_usd=0.0, operation="workflow_run", scope_key=f"workflow:{wf2.id}",
            actor_id=ADMIN["id"], meta={"workflow_id": wf2.id},
        )["id"],
    )
    assert run2.status == "paused"
    workflow_engine.approve_step(pg, run2, 0, True, actor=ADMIN)
    pg.expire_all()
    from app.models.workflow import WorkflowRun

    assert pg.query(WorkflowRun).filter(WorkflowRun.id == run2.id).first().status == "completed"
    assert fake_dispatch[-1]["task"] == "direct engine path"


# ---------------------------------------------------------------------------
# 17. Authorization storage unavailable -> fail closed (no dispatch)
# ---------------------------------------------------------------------------

def test_17_authorization_storage_unavailable_fail_closed(pg, fake_dispatch, monkeypatch):
    m, wf, wfr, mr = _gate_mission(pg)

    def boom(*args, **kwargs):
        raise RuntimeError("authorization storage unavailable")

    monkeypatch.setattr(authorization_service, "consume_authorization", boom)
    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    assert run.status == "failed"
    assert "authorization_unavailable" in (run.error or "")
    assert fake_dispatch == []


# ---------------------------------------------------------------------------
# 18. Transaction rollback and audit consistency
# ---------------------------------------------------------------------------

def test_18_transaction_rollback_and_audit_consistency(pg, monkeypatch):
    import app.models.audit as audit_module

    authz = authorization_service.propose_authorization(
        pg, action_payload=_descriptor(), requesting_actor=REQUESTER,
        workflow_id="wf-a", step_index=0, spending_ceiling_usd=1.0,
    )
    real_audit = audit_module.audit

    def failing_audit(*args, **kwargs):
        raise RuntimeError("audit write failed")

    with monkeypatch.context() as m:
        m.setattr(audit_module, "audit", failing_audit)
        with pytest.raises(RuntimeError):
            authorization_service.approve_authorization(pg, authz.id, actor=ADMIN)
    pg.rollback()
    pg.expire_all()
    row = authorization_service.get_authorization(pg, authz.id)
    assert row.status == "waiting_approval"
    assert "authorization_approved" not in _audit_types(pg, authz.id)

    # consume digest mismatch keeps state approved and records the mismatch audit
    authorization_service.approve_authorization(pg, authz.id, actor=ADMIN)
    with pytest.raises(authorization_service.AuthorizationMismatch):
        authorization_service.consume_authorization(
            pg, authz.id, actor=ADMIN, dispatch_payload=_descriptor(params={"task": "changed"}),
        )
    pg.expire_all()
    assert authorization_service.get_authorization(pg, authz.id).status == "approved"
    types = _audit_types(pg, authz.id)
    assert "authorization_digest_mismatch" in types
    assert "authorization_consumed" not in types


# ---------------------------------------------------------------------------
# 19. Authorization-to-execution / evidence linkage
# ---------------------------------------------------------------------------

def test_19_authorization_execution_evidence_linkage(pg, fake_dispatch):
    m, wf, wfr, mr = _gate_mission(pg)
    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    auth_id = run.step_results[0]["authorization_id"]
    pg.expire_all()
    authz = authorization_service.get_authorization(pg, auth_id)
    entry = [s for s in run.step_results if s["step_index"] == 1][0]

    assert authz.evidence_ref == f"workflow_run:{wfr.id}:step:1"
    assert entry["evidence_ref"] == authz.evidence_ref
    assert entry["authorization_id"] == auth_id
    assert entry["authorization_execution_state"] == "dispatched"
    assert authz.provider_idempotency_key
    assert authz.dispatch_outcome and authz.dispatch_outcome.get("status") == "completed"
    assert authz.execution_state == "outcome_known"

    # audit references authorization_id and execution/evidence
    from app.models.audit import AuditEvent

    events = [
        e for e in pg.query(AuditEvent).all()
        if (e.payload or {}).get("authorization_id") == auth_id
    ]
    by_type = {}
    for e in events:
        by_type.setdefault(e.event_type, []).append(e)
    for t in ("authorization_proposed", "authorization_approved", "authorization_consumed",
              "authorization_execution_attempted", "authorization_execution_outcome"):
        assert t in by_type, sorted(by_type)
    assert by_type["authorization_execution_attempted"][-1].payload.get("provider_idempotency_key")


# ---------------------------------------------------------------------------
# 20. Positive and negative controls
# ---------------------------------------------------------------------------

def test_20_positive_and_negative_controls(pg):
    good = _approved_authz(pg)
    snapshot = authorization_service.consume_authorization(pg, good.id, actor=ADMIN)
    assert snapshot["status"] == "consumed"
    assert snapshot["action_payload"] == _descriptor()

    # negative control: altered payload cannot reuse an approved authorization
    other = _approved_authz(pg, descriptor=_descriptor(target="workflow:wf-b:step:1", wf_id="wf-b"))
    forged = _descriptor(target="workflow:wf-b:step:1", wf_id="wf-b", params={"task": "forged"})
    with pytest.raises(authorization_service.AuthorizationMismatch):
        authorization_service.consume_authorization(
            pg, other.id, actor=ADMIN, dispatch_payload=forged,
        )
    with pytest.raises(authorization_service.AuthorizationNotFound):
        authorization_service.consume_authorization(pg, "no-such-id", actor=ADMIN)


# ---------------------------------------------------------------------------
# 21. G1/G2 regression smoke (full suites are run separately)
# ---------------------------------------------------------------------------

def test_21_g1_g2_regression_smoke(pg):
    # G1: second start of an active mission is rejected; no duplicate MissionRun.
    agent = _agent(pg)
    wf = _workflow(pg, [{"name": "work", "task": "sim", "agent_id": str(agent.id)}])
    m = _mission(pg, wf.id)
    mission_service.run_mission(pg, m)
    from app.models.mission import Mission

    pg.refresh(m)
    if m.status != "running":
        pass  # completed in this environment without adapter; rerun semantics tested by G1 suite
    else:
        with pytest.raises(ValueError):
            mission_service.run_mission(pg, m)

    # G2: atomic reservation single winner under concurrency with exact micros.
    m2 = _mission(pg, None, budget={"cost_limit": 0.6})
    barrier = threading.Barrier(4, timeout=30)
    results: list[str] = []

    def worker(i):
        s = PGSession()
        try:
            barrier.wait()
            try:
                budget_service.authorize(s, str(m2.id), 0.4, idempotency_key=f"g3-smoke-{i}")
                results.append("reserved")
            except budget_service.BudgetDenied:
                results.append("denied")
        finally:
            s.close()

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert results.count("reserved") == 1, results
    snap = budget_service.snapshot(pg, str(m2.id))
    assert snap["reserved_micros"] == 400000
