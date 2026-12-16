"""CP-001 release readiness: budget wiring resilience (retries, concurrency, interruption, reconciliation)."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.models.mission import Mission
from app.models.workflow import Workflow
from app.services import budget_service, mission_service
from tests.conftest import TestingSessionLocal


def _mission(db, budget):
    wf = Workflow(name="wf-resilience", definition=[])
    db.add(wf)
    db.commit()
    db.refresh(wf)
    mission = Mission(
        name="Budget resilience",
        objective="test budget resilience",
        type="research",
        status="draft",
        budget=budget,
        workflow_id=wf.id,
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return mission


def test_authorize_retry_is_idempotent(db):
    mission = _mission(db, {"cost_limit": 1.0})
    first = budget_service.authorize(db, mission.id, 0.4, idempotency_key="retry-key-1")
    second = budget_service.authorize(db, mission.id, 0.4, idempotency_key="retry-key-1")
    assert first["id"] == second["id"]
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 0.4


def test_concurrent_authorizations_do_not_oversubscribe(db):
    mission = _mission(db, {"cost_limit": 1.0})
    ids = [mission.id, mission.id, mission.id]

    def attempt(idx):
        local = TestingSessionLocal()
        try:
            return budget_service.authorize(local, ids[idx], 0.6, idempotency_key=f"conc-{idx}")
        except budget_service.BudgetDenied:
            return None
        finally:
            local.close()

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(attempt, range(3)))
    granted = [r for r in results if r is not None]
    assert len(granted) == 1
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] <= 1.0 + 1e-9
    assert snap["reserved_usd"] == 0.6


def test_interrupted_run_releases_reservation(db, monkeypatch):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt("interrupted")

    monkeypatch.setattr(mission_service.workflow_engine, "execute_workflow", interrupted)
    mission = _mission(db, {"cost_limit": 1.0, "estimate_usd": 0.7})
    try:
        mission_service.run_mission(db, mission)
    except KeyboardInterrupt:
        pass
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 0.0
    assert snap["committed_usd"] == 0.0


def test_reconciliation_commit_over_estimate_is_visible(db):
    mission = _mission(db, {"cost_limit": 1.0})
    reservation = budget_service.authorize(db, mission.id, 0.2)
    committed = budget_service.commit(db, reservation["id"], 0.9)
    assert committed["over_estimate"] is True
    assert committed["actual_usd"] == 0.9
    snap = budget_service.snapshot(db, mission.id)
    assert snap["committed_usd"] == 0.9
    assert snap["remaining_usd"] == pytest.approx(0.1)
