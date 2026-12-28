"""G2 transactional budget enforcement — PostgreSQL regression tests.

Skipped unless GOV_TEST_DATABASE_URL points to a disposable PostgreSQL database whose
name starts with ``mc_gov_``. Covers atomic reservations, concurrency, idempotency
binding, settlement lifecycle, uncertainty and multiple scopes.
"""
from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

PG_URL = os.environ.get("GOV_TEST_DATABASE_URL", "")
_dbname = PG_URL.rsplit("/", 1)[-1].split("?")[0] if "/" in PG_URL else ""
if not PG_URL.startswith("postgresql") or not _dbname.startswith("mc_gov_"):
    pytest.skip(
        "GOV_TEST_DATABASE_URL (disposable mc_gov_* PostgreSQL DB) not set — skipping G2 PG tests",
        allow_module_level=True,
    )

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import Base
from app.services import budget_service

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


def _mission(db, limit=1.0, name="G2 mission"):
    from app.models.mission import Mission

    m = Mission(name=name, objective="g2 budget test", type="research", status="planned",
                budget={"cost_limit": limit} if limit is not None else {})
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _set_global_limit(db, limit_usd: float, key="budget.global_limit_usd"):
    from app.models.setting import Setting

    row = db.query(Setting).filter(Setting.key == key).first()
    if row is None:
        db.add(Setting(key=key, value=str(limit_usd)))
    else:
        row.value = str(limit_usd)
    db.commit()


# ---------------------------------------------------------------------------
# Positive control + basic lifecycle
# ---------------------------------------------------------------------------

def test_positive_control_reserve_settle(pg):
    m = _mission(pg, 1.0)
    res = budget_service.authorize_dispatch(pg, estimate_usd=0.2, operation="mission_run", mission_id=m.id)
    assert res["status"] == "reserved"
    assert res["estimated_micros"] == 200000
    assert res["scope_key"] == f"mission:{m.id}"
    settled = budget_service.settle(pg, res["id"], 0.15)
    assert settled["status"] == "settled"
    assert settled["actual_micros"] == 150000
    snap = budget_service.snapshot(pg, m.id)
    assert snap["settled_usd"] == 0.15
    assert snap["reserved_usd"] == 0.0
    assert snap["remaining_usd"] == 0.85


def test_exact_micro_arithmetic(pg):
    # 0.1 + 0.2 style floating error must not break the limit at micro precision
    m = _mission(pg, 0.3)
    r1 = budget_service.authorize(pg, m.id, 0.1)
    r2 = budget_service.authorize(pg, m.id, 0.2)
    assert r1["estimated_micros"] == 100000 and r2["estimated_micros"] == 200000
    snap = budget_service.snapshot(pg, m.id)
    assert snap["reserved_micros"] == 300000
    with pytest.raises(budget_service.BudgetDenied):
        budget_service.authorize(pg, m.id, 0.000001)


# ---------------------------------------------------------------------------
# Concurrency: single winner / stress
# ---------------------------------------------------------------------------

def test_concurrent_reservation_single_winner(pg):
    m = _mission(pg, 0.6)
    mid = str(m.id)
    barrier = threading.Barrier(4, timeout=30)
    results: list[str] = []

    def worker(i):
        s = PGSession()
        try:
            barrier.wait()
            try:
                r = budget_service.authorize(s, mid, 0.4, idempotency_key=f"w-{i}")
                results.append("reserved")
            except budget_service.BudgetDenied:
                results.append("denied")
        finally:
            s.close()

    ts = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)
    assert results.count("reserved") == 1, results
    snap = budget_service.snapshot(pg, mid)
    assert snap["reserved_micros"] == 400000


def test_high_concurrency_reservation_stress(pg):
    m = _mission(pg, 0.5)
    mid = str(m.id)

    def worker(i):
        s = PGSession()
        try:
            try:
                budget_service.authorize(s, mid, 0.1, idempotency_key=f"stress-{i}")
                return "reserved"
            except budget_service.BudgetDenied:
                return "denied"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(worker, range(12)))
    assert results.count("reserved") == 5, results
    snap = budget_service.snapshot(pg, mid)
    assert snap["reserved_micros"] == 500000


# ---------------------------------------------------------------------------
# Idempotency semantics and duplicate operations
# ---------------------------------------------------------------------------

def test_duplicate_reservation_same_key_returns_same(pg):
    m = _mission(pg, 1.0)
    a = budget_service.authorize(pg, m.id, 0.2, idempotency_key="dup-key")
    b = budget_service.authorize(pg, m.id, 0.2, idempotency_key="dup-key")
    assert a["id"] == b["id"]
    snap = budget_service.snapshot(pg, m.id)
    assert snap["reserved_micros"] == 200000


def test_idempotency_key_reuse_different_payload_conflict(pg):
    m = _mission(pg, 1.0)
    m2 = _mission(pg, 1.0, name="other")
    budget_service.authorize(pg, m.id, 0.2, idempotency_key="bind-key")
    with pytest.raises(budget_service.BudgetConflict):
        budget_service.authorize(pg, m.id, 0.3, idempotency_key="bind-key")  # different amount
    with pytest.raises(budget_service.BudgetConflict):
        budget_service.authorize(pg, m2.id, 0.2, idempotency_key="bind-key")  # different mission


def test_duplicate_settlement_does_not_double_count(pg):
    m = _mission(pg, 1.0)
    r = budget_service.authorize(pg, m.id, 0.2)
    s1 = budget_service.settle(pg, r["id"], 0.25)
    s2 = budget_service.settle(pg, r["id"], 0.25)
    assert s1["status"] == s2["status"] == "settled"
    snap = budget_service.snapshot(pg, m.id)
    assert snap["settled_micros"] == 250000
    assert snap["settled_usd"] == 0.25


def test_actual_cost_exceeding_estimate(pg):
    m = _mission(pg, 1.0)
    r = budget_service.authorize(pg, m.id, 0.1)
    res = budget_service.settle(pg, r["id"], 0.8)
    assert res["over_estimate"] is True
    snap = budget_service.snapshot(pg, m.id)
    assert snap["settled_usd"] == 0.8
    assert snap["remaining_usd"] == 0.2
    with pytest.raises(budget_service.BudgetDenied):
        budget_service.authorize(pg, m.id, 0.3)


# ---------------------------------------------------------------------------
# Release / uncertainty / rollback
# ---------------------------------------------------------------------------

def test_confirmed_pre_dispatch_failure_release(pg):
    m = _mission(pg, 0.5)
    r = budget_service.authorize(pg, m.id, 0.3)
    rel = budget_service.release(pg, r["id"], note="confirmed failure before dispatch")
    assert rel["status"] == "released"
    snap = budget_service.snapshot(pg, m.id)
    assert snap["reserved_usd"] == 0.0
    assert snap["remaining_usd"] == 0.5


def test_ambiguous_outcome_mark_uncertain_not_auto_released(pg):
    m = _mission(pg, 1.0)
    r = budget_service.authorize(pg, m.id, 0.4)
    u = budget_service.mark_uncertain(pg, r["id"], reason="provider timeout")
    assert u["status"] == "uncertain"
    snap = budget_service.snapshot(pg, m.id)
    assert snap["uncertain_usd"] == 0.4
    assert snap["reserved_usd"] == 0.0
    assert snap["available_usd"] == 0.6
    with pytest.raises(budget_service.BudgetError):
        budget_service.release(pg, r["id"], note="auto release attempt")  # not allowed
    still = budget_service.snapshot(pg, m.id)
    assert still["uncertain_usd"] == 0.4
    # reconciliation settles it
    st = budget_service.settle(pg, r["id"], 0.35)
    assert st["status"] == "settled"
    snap2 = budget_service.snapshot(pg, m.id)
    assert snap2["uncertain_usd"] == 0.0 and snap2["settled_usd"] == 0.35


def test_reservation_transaction_rollback(pg, monkeypatch):
    from app.models.budget import BudgetReservation

    m = _mission(pg, 1.0)

    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure inside reservation transaction")

    monkeypatch.setattr(budget_service, "_audit", boom)
    with pytest.raises(RuntimeError):
        budget_service.authorize(pg, m.id, 0.2, idempotency_key="rollback-key")
    pg.rollback()
    fresh = PGSession()
    try:
        n = fresh.query(BudgetReservation).filter(BudgetReservation.idempotency_key == "rollback-key").count()
        assert n == 0
    finally:
        fresh.close()
    monkeypatch.undo()
    # budget is intact for a clean attempt
    r = budget_service.authorize(pg, m.id, 0.2, idempotency_key="rollback-key")
    assert r["status"] == "reserved"


# ---------------------------------------------------------------------------
# Multiple applicable scopes (mission + global)
# ---------------------------------------------------------------------------

def test_multiple_scopes_mission_and_global(pg):
    _set_global_limit(pg, 0.5)
    m = _mission(pg, 10.0)
    r1 = budget_service.authorize(pg, m.id, 0.4)
    assert r1["status"] == "reserved"
    # mission has room but global (0.5) does not
    with pytest.raises(budget_service.BudgetDenied):
        budget_service.authorize(pg, m.id, 0.2)
    snap = budget_service.platform_snapshot(pg)
    assert snap["reserved_micros"] == 400000
    # lock ordering is deterministic (sorted keys) — concurrent authorizations must not deadlock
    m2 = _mission(pg, 10.0, name="other mission")
    errors: list[str] = []

    def worker(mid):
        s = PGSession()
        try:
            try:
                budget_service.authorize(s, mid, 0.05)
            except budget_service.BudgetDenied:
                pass
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
        finally:
            s.close()

    barrier = threading.Barrier(2, timeout=30)

    def run(mid):
        barrier.wait()
        worker(mid)

    ts = [threading.Thread(target=run, args=(str(m.id),), daemon=True),
          threading.Thread(target=run, args=(str(m2.id),), daemon=True)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)
    assert not errors, errors


# ---------------------------------------------------------------------------
# Missing/unavailable budget storage fails closed
# ---------------------------------------------------------------------------

def test_missing_mission_fails_closed(pg):
    with pytest.raises(budget_service.BudgetNotFound):
        budget_service.authorize(pg, str(uuid.uuid4()), 0.1)
