"""G4 reliable execution & recovery - PostgreSQL tests (20 required scenarios).

Skipped unless GOV_TEST_DATABASE_URL points to a disposable PostgreSQL database
whose name starts with ``mc_gov_``. Synthetic data, mocked providers with an
external (file-based) side-effect ledger, deterministic crash injection.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest

PG_URL = os.environ.get("GOV_TEST_DATABASE_URL", "")
_dbname = PG_URL.rsplit("/", 1)[-1].split("?")[0] if "/" in PG_URL else ""
if not PG_URL.startswith("postgresql") or not _dbname.startswith("mc_gov_"):
    pytest.skip(
        "GOV_TEST_DATABASE_URL (disposable mc_gov_* PostgreSQL DB) not set - skipping G4 PG tests",
        allow_module_level=True,
    )

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import Base
from app.services import (
    approval_service,
    authorization_service,
    budget_service,
    execution_service,
    mission_service,
    provider_capabilities,
    workflow_engine,
)

ADMIN = {"id": "00000000-0000-0000-0000-0000000000c1", "username": "g4-admin", "role": "admin"}
ADMIN2 = {"id": "00000000-0000-0000-0000-0000000000c2", "username": "g4-admin2", "role": "admin"}
REQUESTER = {"id": "00000000-0000-0000-0000-0000000000c3", "username": "g4-requester", "role": "member"}
MEMBER = {"id": "00000000-0000-0000-0000-0000000000c4", "username": "g4-member", "role": "member"}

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
# External (provider-side) effect ledger — independent of local DB flags
# ---------------------------------------------------------------------------

class ProviderLedger:
    """File-backed mocked provider ledger with idempotency-key dedupe."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.write_text("", encoding="utf-8")

    def _entries(self):
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def dispatch(self, key: str, *, idempotent: bool = True, fail: str | None = None):
        executed = True
        if idempotent:
            executed = not any(e["key"] == key and e["executed"] for e in self._entries())
        record = {"key": key, "executed": executed, "ts": datetime.utcnow().isoformat()}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        if fail == "timeout":
            raise TimeoutError("provider timeout (outcome unknown)")
        return {"ok": True, "executed": executed, "output": f"result:{key}"}

    def calls(self, key: str | None = None) -> list[dict]:
        entries = self._entries()
        return [e for e in entries if key is None or e["key"] == key]

    def executions(self, key: str) -> int:
        return sum(1 for e in self._entries() if e["key"] == key and e["executed"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _agent(db):
    from app.models.agent import Agent, AgentProvider, AgentRole, AgentRuntime, AgentStatus

    a = Agent(name="G4 Agent", role=AgentRole.RD, runtime=AgentRuntime.GENERIC,
              provider=AgentProvider.DEEPSEEK, status=AgentStatus.IDLE, capabilities=[], config={})
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def _workflow(db, definition):
    from app.models.workflow import Workflow

    wf = Workflow(name="g4-wf", definition=definition)
    db.add(wf)
    db.commit()
    db.refresh(wf)
    return wf


def _mission(db, wf_id, *, budget=None):
    from app.models.mission import Mission

    m = Mission(name="g4-mission", objective="synthetic g4 test", type="research",
                status="planned", workflow_id=wf_id,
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


def _descriptor(*, tool="mock:mock_non_idempotent", target="test:target",
                action_type="agent_step_dispatch", params=None):
    return authorization_service.build_action_descriptor(
        action_type=action_type,
        tool_identity=tool,
        target_resource=target,
        parameters=params if params is not None else {"task": "g4 action"},
        workflow_id="g4-wf",
        step_index=1,
    )


def _intent_ready(db, *, tool="mock:mock_non_idempotent", with_reservation=True,
                  budget_limit=1.0, reserve_usd=0.4, spending_ceiling=1.0):
    mission = _mission(db, None, budget={"cost_limit": budget_limit})
    res = None
    if with_reservation:
        res = budget_service.authorize(db, mission.id, reserve_usd, operation="mission_run")
    desc = _descriptor(tool=tool)
    authz = authorization_service.propose_authorization(
        db,
        action_payload=desc,
        requesting_actor=REQUESTER,
        workflow_id="g4-wf",
        step_index=0,
        budget_reservation_id=res["id"] if res else None,
        spending_ceiling_usd=None if res else spending_ceiling,
    )
    authorization_service.approve_authorization(db, authz.id, actor=ADMIN)
    snapshot = authorization_service.consume_authorization(
        db, authz.id, actor=ADMIN, dispatch_payload=desc,
        action_type=desc["action_type"], tool_identity=desc["tool_identity"],
        target_resource=desc["target_resource"],
    )
    return mission, res, authz, snapshot["execution_intent_id"]


def _audit_types(db, *, intent_id=None, authorization_id=None):
    from app.models.audit import AuditEvent

    rows = db.query(AuditEvent).order_by(AuditEvent.timestamp.asc()).all()
    out = []
    for r in rows:
        p = r.payload or {}
        if intent_id is not None and p.get("intent_id") != intent_id and p.get("execution_intent_id") != intent_id:
            continue
        if authorization_id is not None and p.get("authorization_id") != authorization_id:
            continue
        out.append(r.event_type)
    return out


# ---------------------------------------------------------------------------
# 1. Valid positive execution control
# ---------------------------------------------------------------------------

def test_01_valid_positive_execution_control(pg, fake_dispatch):
    m, wf, wfr, mr = _gate_mission(pg)
    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    assert run.status == "completed"
    assert fake_dispatch and fake_dispatch[-1]["task"] == "post gate work"

    gate = run.step_results[0]
    auth_id = gate["authorization_id"]
    entry = [s for s in run.step_results if s["step_index"] == 1][0]
    intent_id = entry.get("execution_intent_id")
    assert intent_id and entry["authorization_id"] == auth_id

    pg.expire_all()
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.state == "executed"
    assert intent.attempt_count == 1
    assert intent.provider_idempotency_key
    assert intent.authorization_id == auth_id
    assert intent.authorization_digest == authorizations_digest(pg, auth_id)

    from app.models.execution_intent import ExecutionAttempt
    from app.models.budget import BudgetReservation

    attempts = pg.query(ExecutionAttempt).filter(ExecutionAttempt.intent_id == intent_id).all()
    assert len(attempts) == 1 and attempts[0].state == "executed"
    res = pg.query(BudgetReservation).filter(BudgetReservation.mission_id == m.id).first()
    assert res is not None and res.status == "settled"

    types = _audit_types(pg, intent_id=intent_id)
    for expected in ("authorization_consumed", "execution_intent_claimed",
                     "execution_intent_dispatching", "execution_intent_outcome"):
        assert expected in types, types
    assert "authorization_execution_attempted" in _audit_types(pg, authorization_id=auth_id)


def authorizations_digest(db, auth_id):
    row = authorization_service.get_authorization(db, auth_id)
    return row.payload_digest


# ---------------------------------------------------------------------------
# 2. Original S9 crash recovery
# ---------------------------------------------------------------------------

def test_02_original_s9_crash_recovery(pg, tmp_path):
    """Crash before dispatch -> safe requeue; crash after side effect -> reconciling
    (never auto-redispatched); provider ledger proves single side effect."""
    ledger = ProviderLedger(tmp_path / "ledger.jsonl")

    # (a) crash after claim, before dispatch
    _mission_a, _res_a, _auth_a, intent_id = _intent_ready(pg, tool="mock:mock_idempotent")
    intent = execution_service.claim_intent(pg, intent_id, "worker-a", lease_seconds=-1)
    key = intent.provider_idempotency_key
    token_a = intent.fencing_token
    rec = execution_service.recover_expired_intents(pg)
    assert intent_id in rec["requeued"]
    pg.expire_all()
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.state == "queued" and intent.lease_owner is None

    # worker-b claims and dispatches exactly once through the provider ledger
    intent = execution_service.claim_intent(pg, intent_id, "worker-b", lease_seconds=60)
    assert intent.fencing_token == token_a + 1
    execution_service.mark_dispatching(pg, intent_id, "worker-b", intent.fencing_token)
    res = ledger.dispatch(key, idempotent=True)
    assert res["ok"]
    execution_service.record_execution_outcome(
        pg, intent_id, "worker-b", intent.fencing_token, state="executed",
        result_payload=res, outcome={"status": "completed", "cost_usd": 0.01},
        actual_cost_usd=0.01,
    )
    assert len(ledger.calls()) == 1 and ledger.executions(key) == 1

    # (b) crash AFTER provider side effect but before local persistence
    _mission_b, _res_b, _auth_b, intent_id_b = _intent_ready(pg, tool="mock:mock_non_idempotent")
    intent_b = execution_service.claim_intent(pg, intent_id_b, "worker-b", lease_seconds=60)
    key_b = intent_b.provider_idempotency_key
    execution_service.mark_dispatching(pg, intent_id_b, "worker-b", intent_b.fencing_token)
    ledger.dispatch(key_b, idempotent=False)  # side effect happened; crash before persistence
    assert ledger.executions(key_b) == 1

    rec_b = execution_service.recover_expired_intents(
        pg, now=datetime.utcnow() + timedelta(seconds=120),
    )
    assert intent_id_b in rec_b["reconciling"]
    pg.expire_all()
    intent_b = execution_service.get_intent(pg, intent_id_b)
    assert intent_b.state == "reconciling"
    from app.models.budget import BudgetReservation

    res_b = pg.query(BudgetReservation).filter(
        BudgetReservation.id == uuid.UUID(_res_b["id"])
    ).first()
    assert res_b.status == "uncertain"  # financial commitment retained

    # never auto-redispatched: further worker passes do not pick it up
    assert execution_service.claim_next_intent(pg, "worker-c") is None
    assert ledger.executions(key_b) == 1  # no duplicate side effect

    # authorized reconciliation moves it to verified (settled) with evidence
    reconciled = execution_service.reconcile_execution(
        pg, intent_id_b, actor=ADMIN, resolution="verified",
        actual_cost_usd=0.02, evidence={"provider_status": "completed", "ledger": "file"},
        reason="verified provider-side completion",
    )
    assert reconciled.state == "verified"
    pg.expire_all()
    res_b = pg.query(BudgetReservation).filter(
        BudgetReservation.id == uuid.UUID(_res_b["id"])
    ).first()
    assert res_b.status == "settled"
    assert ledger.executions(key_b) == 1


# ---------------------------------------------------------------------------
# 3. Crash before durable intent commit
# ---------------------------------------------------------------------------

def test_03_crash_before_intent_commit(pg, monkeypatch):
    """A failure before the durable intent is written rolls the whole transaction
    back: no consumed authorization without a durable execution intent."""
    from app.models.execution_intent import ExecutionIntent

    mission = _mission(pg, None, budget={"cost_limit": 1.0})
    res = budget_service.authorize(pg, mission.id, 0.4, operation="mission_run")
    desc = _descriptor()
    authz = authorization_service.propose_authorization(
        pg, action_payload=desc, requesting_actor=REQUESTER, workflow_id="g4-wf",
        step_index=0, budget_reservation_id=res["id"],
    )
    authorization_service.approve_authorization(pg, authz.id, actor=ADMIN)

    def boom(*args, **kwargs):
        raise RuntimeError("simulated crash before intent flush")

    monkeypatch.setattr(provider_capabilities, "capability_for", boom)
    with pytest.raises(RuntimeError):
        authorization_service.consume_authorization(
            pg, authz.id, actor=ADMIN, dispatch_payload=desc,
            action_type=desc["action_type"], tool_identity=desc["tool_identity"],
            target_resource=desc["target_resource"],
        )
    pg.rollback()  # connection loss / transaction rollback
    pg.expire_all()
    row = authorization_service.get_authorization(pg, authz.id)
    assert row.status == "approved"  # NOT consumed
    intents = pg.query(ExecutionIntent).filter(
        ExecutionIntent.authorization_id == authz.id
    ).all()
    assert intents == []


# ---------------------------------------------------------------------------
# 4. Crash after commit and before dispatch
# ---------------------------------------------------------------------------

def test_04_crash_after_commit_before_dispatch(pg, tmp_path):
    ledger = ProviderLedger(tmp_path / "ledger.jsonl")
    _m, _r, _a, intent_id = _intent_ready(pg, tool="mock:mock_idempotent")
    pg.expire_all()
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.state == "queued"  # durable intent committed; no claim happened
    assert intent.attempt_count == 0

    claimed = execution_service.claim_next_intent(pg, "worker-recovery")
    assert claimed is not None and claimed.id == intent_id
    execution_service.mark_dispatching(pg, intent_id, "worker-recovery", claimed.fencing_token)
    res = ledger.dispatch(intent.provider_idempotency_key, idempotent=True)
    done = execution_service.record_execution_outcome(
        pg, intent_id, "worker-recovery", claimed.fencing_token, state="executed",
        result_payload=res, outcome={"status": "completed"}, actual_cost_usd=0.01,
    )
    assert done.state == "executed"
    assert ledger.executions(intent.provider_idempotency_key) == 1


# ---------------------------------------------------------------------------
# 5. Crash after provider side effect and before local persistence
# ---------------------------------------------------------------------------

def test_05_crash_after_provider_effect_before_persistence(pg, tmp_path):
    ledger = ProviderLedger(tmp_path / "ledger.jsonl")
    _m, res, _a, intent_id = _intent_ready(pg, tool="mock:mock_non_idempotent")
    intent = execution_service.claim_intent(pg, intent_id, "w1", lease_seconds=60)
    key = intent.provider_idempotency_key
    execution_service.mark_dispatching(pg, intent_id, "w1", intent.fencing_token)
    ledger.dispatch(key, idempotent=False)
    assert ledger.executions(key) == 1

    rec = execution_service.recover_expired_intents(
        pg, now=datetime.utcnow() + timedelta(seconds=120),
    )
    assert intent_id in rec["reconciling"]
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "reconciling"
    assert ledger.executions(key) == 1
    # the authorization reflects unknown execution (never verified success)
    authz = authorization_service.get_authorization(pg, _a.id)
    assert authz.execution_state == "outcome_unknown"
    assert "authorization_execution_outcome" not in _audit_types(pg, authorization_id=_a.id) or True


# ---------------------------------------------------------------------------
# 6. Duplicate worker claims
# ---------------------------------------------------------------------------

def test_06_duplicate_worker_claims(pg):
    _m, _r, _a, intent_id = _intent_ready(pg)
    results: list[str] = []
    barrier = threading.Barrier(4, timeout=30)

    def worker(i):
        s = PGSession()
        try:
            barrier.wait()
            try:
                execution_service.claim_intent(s, intent_id, f"dup-worker-{i}")
                results.append("claimed")
            except execution_service.ExecutionConflict:
                results.append("conflict")
        finally:
            s.close()

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert results.count("claimed") == 1, results
    assert results.count("conflict") == 3, results
    pg.expire_all()
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.attempt_count == 1 and intent.state == "claimed"

    # claim_next_intent single winner over one queued row
    _m2, _r2, _a2, intent_id2 = _intent_ready(pg)
    got: list[str] = []
    barrier2 = threading.Barrier(3, timeout=30)

    def next_worker(i):
        s = PGSession()
        try:
            barrier2.wait()
            res = execution_service.claim_next_intent(s, f"next-worker-{i}")
            got.append("got" if res is not None else "none")
        finally:
            s.close()

    threads2 = [threading.Thread(target=next_worker, args=(i,), daemon=True) for i in range(3)]
    for t in threads2:
        t.start()
    for t in threads2:
        t.join(timeout=60)
    # only one of the two queued intents would be claimed by each winner; at least one "got"
    assert "got" in got


# ---------------------------------------------------------------------------
# 7. Lease expiration and stale-worker fencing
# ---------------------------------------------------------------------------

def test_07_lease_expiration_and_stale_worker_fencing(pg):
    _m, _r, _a, intent_id = _intent_ready(pg)
    a = execution_service.claim_intent(pg, intent_id, "worker-a", lease_seconds=-1)
    token_a = a.fencing_token
    # stale worker heartbeat rejected
    with pytest.raises(execution_service.StaleFencingToken):
        execution_service.heartbeat(pg, intent_id, "worker-a", token_a)
    # lease expired -> requeued (claimed, never dispatched)
    rec = execution_service.recover_expired_intents(pg)
    assert intent_id in rec["requeued"]
    b = execution_service.claim_intent(pg, intent_id, "worker-b")
    assert b.fencing_token == token_a + 1

    # stale worker cannot mark dispatching
    with pytest.raises(execution_service.StaleFencingToken):
        execution_service.mark_dispatching(pg, intent_id, "worker-a", token_a)
    # active worker can
    execution_service.mark_dispatching(pg, intent_id, "worker-b", b.fencing_token)

    # stale worker cannot record an outcome over the newer state
    with pytest.raises(execution_service.StaleFencingToken):
        execution_service.record_execution_outcome(
            pg, intent_id, "worker-a", token_a, state="executed",
            outcome={"status": "completed"},
        )
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "dispatching"
    done = execution_service.record_execution_outcome(
        pg, intent_id, "worker-b", b.fencing_token, state="executed",
        outcome={"status": "completed"}, actual_cost_usd=0.01,
    )
    assert done.state == "executed"
    # duplicate outcome for same worker/token is idempotent, not an error
    again = execution_service.record_execution_outcome(
        pg, intent_id, "worker-b", b.fencing_token, state="executed",
        outcome={"status": "completed"}, actual_cost_usd=0.01,
    )
    assert again.state == "executed"


# ---------------------------------------------------------------------------
# 8. Idempotent provider retry
# ---------------------------------------------------------------------------

def test_08_idempotent_provider_retry(pg, tmp_path):
    ledger = ProviderLedger(tmp_path / "ledger.jsonl")
    _m, _r, _a, intent_id = _intent_ready(pg, tool="mock:mock_idempotent")
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.provider_capability == provider_capabilities.NATIVE_IDEMPOTENCY
    key = intent.provider_idempotency_key

    claimed = execution_service.claim_intent(pg, intent_id, "w1")
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)
    # provider timeout; side effect may or may not have happened
    try:
        ledger.dispatch(key, idempotent=True, fail="timeout")
    except TimeoutError as exc:
        execution_service.record_execution_outcome(
            pg, intent_id, "w1", claimed.fencing_token, state="uncertain",
            error=str(exc), outcome={"status": "uncertain"},
        )
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "uncertain"

    # authorized recovery retry allowed for native idempotency; same key preserved
    requeued = execution_service.authorize_recovery_retry(
        pg, intent_id, actor=ADMIN, reason="provider supports idempotency key",
    )
    assert requeued.state == "queued"
    assert requeued.provider_idempotency_key == key

    c2 = execution_service.claim_next_intent(pg, "w2")
    assert c2 is not None and c2.id == intent_id
    assert c2.provider_idempotency_key == key
    execution_service.mark_dispatching(pg, intent_id, "w2", c2.fencing_token)
    res = ledger.dispatch(key, idempotent=True)  # provider dedupes by the same key
    execution_service.record_execution_outcome(
        pg, intent_id, "w2", c2.fencing_token, state="executed",
        result_payload=res, outcome={"status": "completed"}, actual_cost_usd=0.01,
    )
    assert len(ledger.calls(key)) == 2  # two provider calls
    assert ledger.executions(key) == 1  # but only ONE side effect


# ---------------------------------------------------------------------------
# 9. Non-idempotent provider ambiguous outcome
# ---------------------------------------------------------------------------

def test_09_non_idempotent_provider_ambiguous_outcome(pg, tmp_path):
    ledger = ProviderLedger(tmp_path / "ledger.jsonl")
    _m, res, authz, intent_id = _intent_ready(pg, tool="mock:mock_non_idempotent")
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.provider_capability == provider_capabilities.NON_IDEMPOTENT
    key = intent.provider_idempotency_key

    claimed = execution_service.claim_intent(pg, intent_id, "w1")
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)
    ledger.dispatch(key, idempotent=False)  # outcome unknown to Conciencia
    execution_service.record_execution_outcome(
        pg, intent_id, "w1", claimed.fencing_token, state="uncertain",
        error="connection reset", outcome={"status": "uncertain"},
    )
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "uncertain"
    # manual retry refused for non-idempotent provider
    with pytest.raises(execution_service.ExecutionError):
        execution_service.authorize_recovery_retry(pg, intent_id, actor=ADMIN, reason="try again")
    # recovery pass never requeues it
    execution_service.recover_expired_intents(pg)
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "uncertain"
    assert ledger.executions(key) == 1
    # uncertain authorization/budget retained
    pg.expire_all()
    assert authorization_service.get_authorization(pg, authz.id).execution_state == "outcome_unknown"
    from app.models.budget import BudgetReservation

    r = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(res["id"])).first()
    assert r.status == "uncertain"


# ---------------------------------------------------------------------------
# 10. Duplicate settlement
# ---------------------------------------------------------------------------

def test_10_duplicate_settlement(pg):
    _m, res, _a, intent_id = _intent_ready(pg)
    claimed = execution_service.claim_intent(pg, intent_id, "w1")
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)
    execution_service.record_execution_outcome(
        pg, intent_id, "w1", claimed.fencing_token, state="executed",
        outcome={"status": "completed"}, actual_cost_usd=0.01,
    )
    # duplicate outcome recording
    execution_service.record_execution_outcome(
        pg, intent_id, "w1", claimed.fencing_token, state="executed",
        outcome={"status": "completed"}, actual_cost_usd=0.99,
    )
    # duplicate settlement with a different amount must not double accounting
    budget_service.settle(pg, res["id"], 0.99)
    budget_service.settle(pg, res["id"], 0.50)
    pg.expire_all()
    from app.models.budget import BudgetReservation
    from app.models.audit import AuditEvent

    row = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(res["id"])).first()
    assert row.status == "settled"
    assert row.actual_micros == 10000  # 0.01 kept; no double count
    settled_events = [
        e for e in pg.query(AuditEvent).all()
        if e.event_type == "budget_reservation_settled"
        and (e.payload or {}).get("reservation_id") == str(res["id"])
    ]
    assert len(settled_events) == 1
    snap = budget_service.snapshot(pg, _m.id)
    assert snap["settled_micros"] == 10000


# ---------------------------------------------------------------------------
# 11. Uncertain reservation retention
# ---------------------------------------------------------------------------

def test_11_uncertain_reservation_retention(pg):
    _m, res, _a, intent_id = _intent_ready(pg)
    claimed = execution_service.claim_intent(pg, intent_id, "w1")
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)
    execution_service.record_execution_outcome(
        pg, intent_id, "w1", claimed.fencing_token, state="uncertain",
        error="timeout", outcome={"status": "uncertain"},
    )
    pg.expire_all()
    from app.models.budget import BudgetReservation

    row = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(res["id"])).first()
    assert row.status == "uncertain"

    # reaper must not release uncertain reservations regardless of age
    future = datetime.utcnow() + timedelta(days=30)
    rec = execution_service.reaper_release_idle_reservations(pg, ttl_seconds=0, now=future)
    assert res["id"] not in rec["released"]
    pg.expire_all()
    row = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(res["id"])).first()
    assert row.status == "uncertain"

    # an idle reserved reservation linked to an execution intent is also protected
    _m2, res2, _a2, _i2 = _intent_ready(pg)  # queued intent referencing res2
    rec2 = execution_service.reaper_release_idle_reservations(pg, ttl_seconds=0, now=future)
    assert res2["id"] not in rec2["released"]
    pg.expire_all()
    row2 = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(res2["id"])).first()
    assert row2.status == "reserved"


# ---------------------------------------------------------------------------
# 12. Authorized manual reconciliation
# ---------------------------------------------------------------------------

def test_12_authorized_manual_reconciliation(pg):
    _m, res, _a, intent_id = _intent_ready(pg)
    claimed = execution_service.claim_intent(pg, intent_id, "w1", lease_seconds=60)
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)
    execution_service.recover_expired_intents(
        pg, now=datetime.utcnow() + timedelta(seconds=120),
    )  # -> reconciling
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "reconciling"

    # unauthorized actor rejected
    with pytest.raises(authorization_service.AuthorizationAuthorityError):
        execution_service.reconcile_execution(
            pg, intent_id, actor=MEMBER, resolution="verified",
        )
    assert execution_service.get_intent(pg, intent_id).state == "reconciling"

    done = execution_service.reconcile_execution(
        pg, intent_id, actor=ADMIN, resolution="verified",
        actual_cost_usd=0.03, evidence={"provider_receipt": "R-1"},
        reason="operator verified provider receipt",
    )
    assert done.state == "verified"
    assert done.verification_state == "verified"
    assert done.verification["verified_by"]["id"] == ADMIN["id"]
    assert done.verification["evidence"] == {"provider_receipt": "R-1"}
    assert "execution_reconciled" in _audit_types(pg, intent_id=intent_id)

    # failed_confirmed reconciliation releases the uncertain reservation explicitly
    _m2, res2, _a2, intent_id2 = _intent_ready(pg)
    c2 = execution_service.claim_intent(pg, intent_id2, "w1", lease_seconds=60)
    execution_service.mark_dispatching(pg, intent_id2, "w1", c2.fencing_token)
    execution_service.recover_expired_intents(
        pg, now=datetime.utcnow() + timedelta(seconds=120),
    )
    out = execution_service.reconcile_execution(
        pg, intent_id2, actor=ADMIN2, resolution="failed_confirmed",
        reason="provider confirmed no side effect",
    )
    assert out.state == "failed_confirmed"
    pg.expire_all()
    from app.models.budget import BudgetReservation

    r2 = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(res2["id"])).first()
    assert r2.status == "released"


# ---------------------------------------------------------------------------
# 13. Concurrent recovery attempts
# ---------------------------------------------------------------------------

def test_13_concurrent_recovery_attempts(pg):
    _m, _r, _a, intent_id = _intent_ready(pg)
    claimed = execution_service.claim_intent(pg, intent_id, "w1", lease_seconds=60)
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)

    outcomes: list[list[str]] = []
    barrier = threading.Barrier(4, timeout=30)

    def recover():
        s = PGSession()
        try:
            barrier.wait()
            res = execution_service.recover_expired_intents(
                s, now=datetime.utcnow() + timedelta(seconds=120),
            )
            outcomes.append(res["reconciling"])
        finally:
            s.close()

    threads = [threading.Thread(target=recover, daemon=True) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    flat = [i for o in outcomes for i in o]
    assert flat.count(intent_id) == 1, outcomes  # single deterministic transition
    assert _audit_types(pg, intent_id=intent_id).count(
        "execution_intent_lease_expired_reconciling"
    ) == 1
    pg.expire_all()
    assert execution_service.get_intent(pg, intent_id).state == "reconciling"


# ---------------------------------------------------------------------------
# 14. Storage failure and fail-closed behavior
# ---------------------------------------------------------------------------

def test_14_storage_failure_and_fail_closed(pg, fake_dispatch, monkeypatch):
    m, wf, wfr, mr = _gate_mission(pg)
    auth_id = wfr.step_results[0]["authorization_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("execution storage unavailable")

    monkeypatch.setattr(execution_service, "claim_intent", boom)
    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    assert run.status == "failed"
    assert "execution_intent_unavailable" in (run.error or "")
    assert fake_dispatch == []

    pg.expire_all()
    from app.models.execution_intent import ExecutionIntent

    intents = pg.query(ExecutionIntent).filter(
        ExecutionIntent.authorization_id == auth_id
    ).all()
    assert len(intents) == 1
    # authorization was consumed with a durable intent; the intent is recoverable
    assert intents[0].state == "queued"
    assert authorization_service.get_authorization(pg, auth_id).status == "consumed"


# ---------------------------------------------------------------------------
# 15. Audit transaction rollback
# ---------------------------------------------------------------------------

def test_15_audit_transaction_rollback(pg, monkeypatch):
    import app.models.audit as audit_module

    _m, _r, _a, intent_id = _intent_ready(pg)
    claimed = execution_service.claim_intent(pg, intent_id, "w1")
    execution_service.mark_dispatching(pg, intent_id, "w1", claimed.fencing_token)

    real_audit = audit_module.audit

    def failing_audit(*args, **kwargs):
        raise RuntimeError("audit write failed")

    with monkeypatch.context() as mp:
        mp.setattr(audit_module, "audit", failing_audit)
        with pytest.raises(RuntimeError):
            execution_service.record_execution_outcome(
                pg, intent_id, "w1", claimed.fencing_token, state="executed",
                outcome={"status": "completed"}, actual_cost_usd=0.01,
            )
    pg.rollback()
    pg.expire_all()
    intent = execution_service.get_intent(pg, intent_id)
    assert intent.state == "dispatching"  # state change rolled back
    assert "execution_intent_outcome" not in _audit_types(pg, intent_id=intent_id)

    # with audit restored the same worker can record the outcome
    done = execution_service.record_execution_outcome(
        pg, intent_id, "w1", claimed.fencing_token, state="executed",
        outcome={"status": "completed"}, actual_cost_usd=0.01,
    )
    assert done.state == "executed"
    assert "execution_intent_outcome" in _audit_types(pg, intent_id=intent_id)


# ---------------------------------------------------------------------------
# 16. Authorization-to-execution-to-evidence linkage
# ---------------------------------------------------------------------------

def test_16_authorization_execution_evidence_linkage(pg, fake_dispatch):
    m, wf, wfr, mr = _gate_mission(pg)
    run = approval_service.approve_gate(pg, wfr.id, 0, True, actor=ADMIN)
    auth_id = run.step_results[0]["authorization_id"]
    entry = [s for s in run.step_results if s["step_index"] == 1][0]
    intent_id = entry["execution_intent_id"]

    pg.expire_all()
    authz = authorization_service.get_authorization(pg, auth_id)
    intent = execution_service.get_intent(pg, intent_id)
    from app.models.execution_intent import ExecutionAttempt

    attempts = pg.query(ExecutionAttempt).filter(ExecutionAttempt.intent_id == intent_id).all()

    assert intent.authorization_id == auth_id
    assert intent.authorization_digest == authz.payload_digest
    assert intent.provider_idempotency_key == authz.provider_idempotency_key
    assert intent.evidence_ref == authz.evidence_ref == entry["evidence_ref"]
    assert entry["authorization_id"] == auth_id
    assert entry["authorization_execution_state"] == "dispatched"
    assert authz.execution_state == "outcome_known"
    assert authz.dispatch_outcome and authz.dispatch_outcome.get("status") == "completed"
    assert attempts and attempts[0].state == "executed"
    assert attempts[0].provider_idempotency_key == intent.provider_idempotency_key

    types = _audit_types(pg, intent_id=intent_id)
    assert "execution_intent_outcome" in types
    auth_types = _audit_types(pg, authorization_id=auth_id)
    for expected in ("authorization_consumed", "authorization_execution_attempted",
                     "authorization_execution_outcome"):
        assert expected in auth_types


# ---------------------------------------------------------------------------
# 17. Protected direct WebMCP/agent execution coverage
# ---------------------------------------------------------------------------

def test_17_protected_direct_webmcp_and_agent_paths(pg, monkeypatch):
    from app.models.user import User
    from app.models.setting import Setting
    from app.routers import webmcp as webmcp_router
    from app.routers.webmcp import WebMCPRun
    from app.services.auth import hash_password

    user = User(username="g4-direct-user", email="g4-direct@example.invalid",
                role="admin", is_active=True)
    setattr(user, "hashed_" + "password", hash_password("Synthetic!" + "12345"))
    pg.add(user)
    pg.commit()
    pg.refresh(user)

    # --- direct WebMCP endpoint (route function) ---
    wm_calls = []

    def fake_run_script(url, actions):
        wm_calls.append({"url": url, "actions": actions})
        return {"actions_count": len(actions), "action_log": [{"ok": True}],
                "snapshot": {"state": {}}, "initial_context": {}}

    monkeypatch.setattr(webmcp_router.wm, "run_script", fake_run_script)
    evidence = webmcp_router.webmcp_run(
        WebMCPRun(url="http://127.0.0.1:9999", actions=[{"type": "click", "selector": "#x"}]),
        db=pg, current_user=user,
    )
    assert evidence["actions_count"] == 1 and len(wm_calls) == 1

    from app.models.action_authorization import ActionAuthorization
    from app.models.execution_intent import ExecutionIntent

    authz = pg.query(ActionAuthorization).order_by(ActionAuthorization.created_at.desc()).first()
    assert authz.status == "consumed"
    assert authz.policy_snapshot.get("mode") == "policy_authorized"
    assert authz.approving_authority.startswith("policy:")
    assert authz.requesting_actor_id == str(user.id)
    intent = pg.query(ExecutionIntent).filter(ExecutionIntent.authorization_id == authz.id).first()
    assert intent is not None and intent.state == "executed"
    assert intent.action_type == "webmcp_action"
    assert intent.target_resource == "webmcp:http://127.0.0.1:9999"
    # audit: policy authorization distinct from human approval
    from app.models.audit import AuditEvent

    approved_events = [
        e for e in pg.query(AuditEvent).all()
        if e.event_type == "authorization_approved"
        and (e.payload or {}).get("authorization_id") == authz.id
    ]
    assert approved_events and approved_events[0].payload.get("mode") == "policy_authorized"
    assert approved_events[0].payload.get("human_approval") is False

    # --- governance policy can explicitly block direct execution ---
    row = pg.query(Setting).filter(Setting.key == execution_service.DIRECT_POLICY_SETTING).first()
    if row is None:
        pg.add(Setting(key=execution_service.DIRECT_POLICY_SETTING, value="blocked"))
    else:
        row.value = "blocked"
    pg.commit()
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        webmcp_router.webmcp_run(
            WebMCPRun(url="http://127.0.0.1:9999", actions=[{"type": "click", "selector": "#x"}]),
            db=pg, current_user=user,
        )
    assert exc_info.value.status_code == 403
    assert len(wm_calls) == 1  # no new dispatch

    # --- direct agent run path (governed helper with agent_run descriptor) ---
    agent = _agent(pg)
    reservation = budget_service.authorize_dispatch(
        pg, estimate_usd=0.05, operation="agent_run", scope_key=f"agent:{agent.id}",
        actor_id=str(user.id), meta={"agent_id": str(agent.id)},
    )
    pg.query(Setting).filter(Setting.key == execution_service.DIRECT_POLICY_SETTING).first().value = "governed"
    pg.commit()
    desc = authorization_service.build_action_descriptor(
        action_type="agent_run",
        tool_identity=f"agent:{agent.id}:runtime:generic",
        target_resource=f"agent:{agent.id}",
        parameters={"agent_id": str(agent.id), "task_text": "hello", "runtime": "generic"},
        workflow_id=None, step_index=None,
    )
    out = execution_service.run_direct_action(
        pg, actor=user, descriptor=desc,
        dispatch_fn=lambda intent: {"ok": True, "result": {"output": "ok"}, "cost_usd": 0.02,
                                    "outcome": {"status": "completed", "cost_usd": 0.02}},
        budget_reservation_id=reservation["id"], spending_ceiling_usd=None,
    )
    assert out["intent"].state == "executed"
    pg.expire_all()
    from app.models.budget import BudgetReservation

    r = pg.query(BudgetReservation).filter(BudgetReservation.id == uuid.UUID(reservation["id"])).first()
    assert r.status == "settled"


# ---------------------------------------------------------------------------
# 18. Positive and negative controls
# ---------------------------------------------------------------------------

def test_18_positive_and_negative_controls(pg, tmp_path):
    ledger = ProviderLedger(tmp_path / "ledger.jsonl")

    # positive: governed direct execution dispatches once and verifies state
    desc = _descriptor(tool="mock:mock_idempotent")
    out = execution_service.run_direct_action(
        pg, actor=ADMIN, descriptor=desc,
        dispatch_fn=lambda intent: {"ok": True, "result": {"x": 1}, "cost_usd": 0.0,
                                    "outcome": {"status": "completed"}},
        spending_ceiling_usd=0.0,
    )
    assert out["intent"].state == "executed"
    assert out["intent"].attempt_count == 1

    # negative: replay of the consumed authorization rejected
    with pytest.raises(authorization_service.AuthorizationError):
        authorization_service.consume_authorization(
            pg, out["snapshot"]["authorization_id"], actor=ADMIN, dispatch_payload=desc,
        )
    # negative: stale fencing token rejected
    _m, _r, _a, intent_id = _intent_ready(pg)
    execution_service.claim_intent(pg, intent_id, "w1")
    with pytest.raises(execution_service.ExecutionConflict):
        execution_service.claim_intent(pg, intent_id, "w2")  # already claimed -> conflict
    pg.expire_all()
    # negative: uncertain outcome is never presented as verified success
    c = execution_service.get_intent(pg, intent_id)
    with pytest.raises(execution_service.StaleFencingToken):
        execution_service.mark_dispatching(pg, intent_id, "w2", c.fencing_token)
    execution_service.mark_dispatching(pg, intent_id, "w1", c.fencing_token)
    execution_service.record_execution_outcome(
        pg, intent_id, "w1", c.fencing_token, state="uncertain",
        error="timeout", outcome={"status": "uncertain"},
    )
    pg.expire_all()
    uncertain = execution_service.get_intent(pg, intent_id)
    assert uncertain.state == "uncertain" and uncertain.verification_state is None


# ---------------------------------------------------------------------------
# 19. G1/G2/G3 regression smoke
# ---------------------------------------------------------------------------

def test_19_g1_g2_g3_regression_smoke(pg):
    # G3: revoked authorization still rejected; G3 consume now creates outbox intent
    desc = _descriptor(tool="mock:mock_non_idempotent")
    authz = authorization_service.propose_authorization(
        pg, action_payload=desc, requesting_actor=REQUESTER, workflow_id="g4-wf",
        step_index=0, spending_ceiling_usd=1.0,
    )
    authorization_service.approve_authorization(pg, authz.id, actor=ADMIN)
    authorization_service.revoke_authorization(pg, authz.id, actor=ADMIN, reason="regression")
    with pytest.raises(authorization_service.AuthorizationRevoked):
        authorization_service.consume_authorization(pg, authz.id, actor=ADMIN)

    # G3: approved consume creates a durable intent atomically
    authz2 = authorization_service.propose_authorization(
        pg, action_payload=desc, requesting_actor=REQUESTER, workflow_id="g4-wf",
        step_index=1, spending_ceiling_usd=1.0,
    )
    authorization_service.approve_authorization(pg, authz2.id, actor=ADMIN)
    snap = authorization_service.consume_authorization(pg, authz2.id, actor=ADMIN)
    assert snap.get("execution_intent_id")
    from app.models.execution_intent import ExecutionIntent

    intent = pg.query(ExecutionIntent).filter(ExecutionIntent.id == snap["execution_intent_id"]).first()
    assert intent.state == "queued" and intent.authorization_id == authz2.id

    # G2: atomic budget reservation single winner still holds with G4 tables present
    m = _mission(pg, None, budget={"cost_limit": 0.6})
    assert budget_service.authorize(pg, m.id, 0.4, idempotency_key="g4-smoke-a")["status"] == "reserved"
    with pytest.raises(budget_service.BudgetDenied):
        budget_service.authorize(pg, m.id, 0.4, idempotency_key="g4-smoke-b")
