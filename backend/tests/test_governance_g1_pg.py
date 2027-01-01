"""G1 governance regression tests (PostgreSQL only — real concurrency semantics).

Skipped unless GOV_TEST_DATABASE_URL points to a disposable PostgreSQL database whose
name starts with ``mc_gov_``. SQLite in-memory cannot validate PostgreSQL locking.

Covers the G1 acceptance list: concurrent starts, concurrent approvals, unauthorized
approval attempts, missing actor identity, duplicate idempotency keys, invalid state
transitions, transaction rollback, audit persistence and authorized positive controls.
"""
from __future__ import annotations

import os
import threading

import pytest

PG_URL = os.environ.get("GOV_TEST_DATABASE_URL", "")
_dbname = PG_URL.rsplit("/", 1)[-1].split("?")[0] if "/" in PG_URL else ""
if not PG_URL.startswith("postgresql") or not _dbname.startswith("mc_gov_"):
    pytest.skip(
        "GOV_TEST_DATABASE_URL (disposable mc_gov_* PostgreSQL DB) not set — skipping G1 PG tests",
        allow_module_level=True,
    )

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import Base
from app.services import approval_service, budget_service, mission_service, workflow_engine

ADMIN = {"id": "00000000-0000-0000-0000-000000000001", "username": "g1-admin", "role": "admin"}
MEMBER = {"id": "00000000-0000-0000-0000-000000000002", "username": "g1-member", "role": "member"}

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
        calls.append({"task": task})
        return DispatchResult(
            ok=True, status="completed", output="ok", runtime="generic", provider="deepseek",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                   "cost_estimate_usd": 0.01},
            duration_ms=1, simulated=True,
        )

    monkeypatch.setattr(GenericAgentAdapter, "dispatch_task", dispatch)
    return calls


def _agent(db):
    from app.models.agent import Agent, AgentProvider, AgentRole, AgentRuntime, AgentStatus

    a = Agent(name="G1 Agent", role=AgentRole.RD, runtime=AgentRuntime.GENERIC,
              provider=AgentProvider.DEEPSEEK, status=AgentStatus.IDLE, capabilities=[], config={})
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def _workflow(db, definition):
    from app.models.workflow import Workflow

    wf = Workflow(name="g1-wf", definition=definition)
    db.add(wf)
    db.commit()
    db.refresh(wf)
    return wf


def _mission(db, wf_id, *, status="planned", budget=None, name="g1-mission"):
    from app.models.mission import Mission

    m = Mission(name=name, objective="synthetic g1 test", type="research", status=status,
                workflow_id=wf_id, budget=budget or {"cost_limit": 5.0, "estimate_usd": 0.1})
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _gate_mission(db, agent):
    wf = _workflow(db, [
        {"name": "gate", "approval": True},
        {"name": "after", "task": "post gate work", "agent_id": str(agent.id)},
    ])
    m = _mission(db, wf.id)
    mission_service.run_mission(db, m)
    from app.models.mission import MissionRun
    from app.models.workflow import WorkflowRun

    mr = db.query(MissionRun).filter(MissionRun.mission_id == m.id).order_by(MissionRun.started_at.desc()).first()
    wfr = db.query(WorkflowRun).filter(WorkflowRun.id == mr.workflow_run_id).first()
    return m, wfr


# ---------------------------------------------------------------------------
# Authorized positive controls
# ---------------------------------------------------------------------------

def test_positive_control_valid_mission_execution(pg, fake_dispatch):
    a = _agent(pg)
    wf = _workflow(pg, [{"name": "work", "task": "synthetic", "agent_id": str(a.id)}])
    m = _mission(pg, wf.id)
    run = mission_service.run_mission(pg, m)
    assert run.status == "completed"
    from app.models.mission import MissionRun
    assert pg.query(MissionRun).filter(MissionRun.mission_id == m.id).count() == 1
    assert len(fake_dispatch) == 1
    snap = budget_service.snapshot(pg, m.id)
    assert snap["committed_usd"] == 0.01


def test_authorized_approval_and_audit_persistence(pg, fake_dispatch):
    from app.models.audit import AuditEvent
    from app.models.mission import Mission

    a = _agent(pg)
    m, wfr = _gate_mission(pg, a)
    assert wfr.status == "paused"
    out = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN, idempotency_key="audit-1")
    assert out.status == "completed"
    assert len(fake_dispatch) == 1
    assert pg.query(Mission).filter(Mission.id == m.id).first().status == "completed"

    pg2 = PGSession()
    try:
        approval = pg2.query(AuditEvent).filter(AuditEvent.event_type == "approval_granted").all()
        assert len(approval) >= 1
        payload = approval[0].payload or {}
        assert payload.get("decision") == "approved"
        assert payload.get("workflow_run_id") == wfr.id
        assert payload.get("previous_state") == "paused"
        assert payload.get("resulting_state") == "running"
        assert payload.get("approval_ref") == f"workflow_run:{wfr.id}:step:0"
        assert (payload.get("actor") or {}).get("username") == "g1-admin"
        assert payload.get("idempotency_key") == "audit-1"
        assert approval[0].actor == "g1-admin"

        transitions = pg2.query(AuditEvent).filter(AuditEvent.event_type == "mission_state_changed").all()
        assert any(
            (e.payload or {}).get("mission_id") == str(m.id)
            and (e.payload or {}).get("resulting_state") == "completed"
            and e.actor == "g1-admin"
            for e in transitions
        )
    finally:
        pg2.close()


# ---------------------------------------------------------------------------
# Concurrency: single winner
# ---------------------------------------------------------------------------

def test_concurrent_mission_start_single_winner(pg, fake_dispatch, monkeypatch):
    from app.models.mission import Mission, MissionRun

    a = _agent(pg)
    wf = _workflow(pg, [{"name": "work", "task": "concurrent", "agent_id": str(a.id)}])
    m = _mission(pg, wf.id)
    mid = str(m.id)

    results: list[dict] = []
    barrier = threading.Barrier(2, timeout=30)

    def attempt():
        s = PGSession()
        try:
            mm = s.query(Mission).filter(Mission.id == mid).first()
            barrier.wait()
            run = mission_service.run_mission(s, mm)
            results.append({"ok": True, "status": run.status})
        except Exception as e:  # noqa: BLE001
            results.append({"ok": False, "error": type(e).__name__ + ": " + str(e)[:120]})
        finally:
            s.close()

    ts = [threading.Thread(target=attempt, daemon=True) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)

    pg2 = PGSession()
    try:
        n = pg2.query(MissionRun).filter(MissionRun.mission_id == mid).count()
    finally:
        pg2.close()
    assert n == 1, f"expected single MissionRun, got {n}: {results}"
    assert len(fake_dispatch) == 1
    assert sum(1 for r in results if r.get("ok")) == 1


def test_concurrent_duplicate_idempotency_key_single_run(pg, fake_dispatch):
    from app.models.mission import Mission, MissionRun

    a = _agent(pg)
    wf = _workflow(pg, [{"name": "work", "task": "idem", "agent_id": str(a.id)}])
    m = _mission(pg, wf.id)
    mid = str(m.id)

    ids: list[str] = []
    errors: list[str] = []
    barrier = threading.Barrier(2, timeout=30)

    def attempt():
        s = PGSession()
        try:
            mm = s.query(Mission).filter(Mission.id == mid).first()
            barrier.wait()
            run = mission_service.run_mission(s, mm, idempotency_key="same-key")
            ids.append(str(run.id))
        except Exception as e:  # noqa: BLE001
            errors.append(type(e).__name__ + ": " + str(e)[:120])
        finally:
            s.close()

    ts = [threading.Thread(target=attempt, daemon=True) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)

    pg2 = PGSession()
    try:
        n = pg2.query(MissionRun).filter(MissionRun.mission_id == mid).count()
    finally:
        pg2.close()
    assert n == 1, f"expected single MissionRun, got {n} ids={ids} errors={errors}"
    assert len(ids) == 2 and len(set(ids)) == 1, f"expected both requests to get the same run id: {ids} errors={errors}"
    assert not errors


def test_concurrent_approval_single_resume(pg, fake_dispatch):
    from app.models.workflow import WorkflowRun

    a = _agent(pg)
    m, wfr = _gate_mission(pg, a)
    wfr_id = wfr.id

    results: list[dict] = []
    barrier = threading.Barrier(2, timeout=30)

    def approve():
        s = PGSession()
        try:
            run = s.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
            barrier.wait()
            workflow_engine.approve_step(s, run, 0, True, actor=ADMIN)
            results.append({"ok": True})
        except Exception as e:  # noqa: BLE001
            results.append({"ok": False, "error": type(e).__name__ + ": " + str(e)[:100]})
        finally:
            s.close()

    ts = [threading.Thread(target=approve, daemon=True) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)

    assert len(fake_dispatch) == 1, f"expected one resume, got {len(fake_dispatch)}: {results}"
    assert sum(1 for r in results if r.get("ok")) == 1, results

    pg2 = PGSession()
    try:
        final = pg2.query(WorkflowRun).filter(WorkflowRun.id == wfr_id).first()
        assert final.status == "completed"
    finally:
        pg2.close()


# ---------------------------------------------------------------------------
# Authorization: identity + RBAC
# ---------------------------------------------------------------------------

def test_unauthorized_approver_rejected(pg, fake_dispatch):
    from app.models.workflow import WorkflowRun

    a = _agent(pg)
    _m, wfr = _gate_mission(pg, a)
    with pytest.raises(approval_service.AuthorizationError):
        approval_service.approve_gate(pg, wfr.id, 0, True, actor=MEMBER)
    pg.rollback()
    fresh = PGSession()
    try:
        assert fresh.query(WorkflowRun).filter(WorkflowRun.id == wfr.id).first().status == "paused"
    finally:
        fresh.close()
    assert len(fake_dispatch) == 0


def test_missing_actor_identity_rejected(pg, fake_dispatch):
    from app.models.workflow import WorkflowRun

    a = _agent(pg)
    _m, wfr = _gate_mission(pg, a)
    with pytest.raises(approval_service.AuthorizationError):
        approval_service.approve_gate(pg, wfr.id, 0, True, actor=None)
    pg.rollback()
    fresh = PGSession()
    try:
        assert fresh.query(WorkflowRun).filter(WorkflowRun.id == wfr.id).first().status == "paused"
    finally:
        fresh.close()


def test_approval_idempotency_key_duplicate_and_consumed_rejection(pg, fake_dispatch):
    a = _agent(pg)
    _m, wfr = _gate_mission(pg, a)
    approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN, idempotency_key="dup-1")
    assert len(fake_dispatch) == 1
    # same idempotency key + same decision -> idempotent, no re-execution
    again = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN, idempotency_key="dup-1")
    assert again.status == "completed"
    assert len(fake_dispatch) == 1
    # different key on an already-consumed approval -> rejected
    with pytest.raises(ValueError):
        approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN, idempotency_key="dup-2")


# ---------------------------------------------------------------------------
# Idempotency key reuse across missions + invalid transitions + authorized rerun
# ---------------------------------------------------------------------------

def test_idempotency_key_reuse_on_other_mission_rejected(pg, fake_dispatch):
    a = _agent(pg)
    wf = _workflow(pg, [{"name": "work", "task": "idem", "agent_id": str(a.id)}])
    m1 = _mission(pg, wf.id, name="m1")
    m2 = _mission(pg, wf.id, name="m2")
    r1 = mission_service.run_mission(pg, m1, idempotency_key="cross-key")
    assert r1.idempotency_key == "cross-key"
    with pytest.raises(ValueError):
        mission_service.run_mission(pg, m2, idempotency_key="cross-key")


def test_invalid_state_transitions_and_explicit_rerun(pg, fake_dispatch):
    from app.models.mission import Mission, MissionRun

    a = _agent(pg)
    wf = _workflow(pg, [{"name": "work", "task": "x", "agent_id": str(a.id)}])

    m_completed = _mission(pg, wf.id, status="completed", name="completed-mission")
    with pytest.raises(ValueError):
        mission_service.run_mission(pg, m_completed)  # accidental sequential re-execution blocked

    with pytest.raises(approval_service.AuthorizationError):
        mission_service.run_mission(pg, m_completed, rerun=True)  # no actor
    with pytest.raises(approval_service.AuthorizationError):
        mission_service.run_mission(pg, m_completed, rerun=True, actor=MEMBER)  # wrong role

    rerun = mission_service.run_mission(pg, m_completed, rerun=True, actor=ADMIN)
    assert rerun.status == "completed"
    pg2 = PGSession()
    try:
        # only the explicit authorized rerun produced a MissionRun
        assert pg2.query(MissionRun).filter(MissionRun.mission_id == m_completed.id).count() == 1
    finally:
        pg2.close()

    for bad_status in ("running", "waiting_approval", "archived"):
        mb = _mission(pg, wf.id, status=bad_status, name=f"bad-{bad_status}")
        with pytest.raises(ValueError):
            mission_service.run_mission(pg, mb)


# ---------------------------------------------------------------------------
# Transactional audit: rollback leaves no misleading audit row
# ---------------------------------------------------------------------------

def test_transaction_rollback_leaves_no_audit(pg, fake_dispatch, monkeypatch):
    from app.models.audit import AuditEvent
    from app.models.workflow import WorkflowRun
    import app.models.audit as audit_mod

    a = _agent(pg)
    _m, wfr = _gate_mission(pg, a)
    pg2 = PGSession()
    try:
        before = pg2.query(AuditEvent).filter(AuditEvent.event_type == "approval_granted").count()
    finally:
        pg2.close()

    orig = audit_mod.audit

    def crashing_audit(*args, **kwargs):
        orig(*args, **kwargs)  # adds the pending AuditEvent with commit=False
        raise RuntimeError("simulated failure before commit")

    monkeypatch.setattr(audit_mod, "audit", crashing_audit)
    with pytest.raises(RuntimeError):
        workflow_engine.approve_step(pg, wfr, 0, True, actor=ADMIN)
    monkeypatch.setattr(audit_mod, "audit", orig)

    pg.rollback()
    fresh = PGSession()
    try:
        assert fresh.query(WorkflowRun).filter(WorkflowRun.id == wfr.id).first().status == "paused"
        after = fresh.query(AuditEvent).filter(AuditEvent.event_type == "approval_granted").count()
        assert after == before
        step0 = (fresh.query(WorkflowRun).filter(WorkflowRun.id == wfr.id).first().step_results or [{}])[0]
        assert step0.get("status") == "waiting_approval"
    finally:
        fresh.close()
    assert len(fake_dispatch) == 0
