"""Tests for mission budget enforcement (v10.1).

No provider calls, no external spend. Uses the in-memory SQLite fixture.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.models.mission import Mission
from app.services import budget_service
from tests.conftest import TestingSessionLocal


def make_mission(db, limit=10.0, name="Budget test"):
    mission = Mission(
        name=name,
        objective="Test budget enforcement",
        type="research",
        status="draft",
        budget={"cost_limit": limit},
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return mission


def test_authorize_within_budget(db):
    mission = make_mission(db, 10.0)
    reservation = budget_service.authorize(db, mission.id, 3.0, idempotency_key="req-1")
    assert reservation["status"] == "reserved"
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 3.0
    assert snap["remaining_usd"] == 7.0
    assert snap["exhausted"] is False


def test_deny_when_exceeds_budget(db):
    mission = make_mission(db, 5.0)
    budget_service.authorize(db, mission.id, 4.0)
    with pytest.raises(budget_service.BudgetDenied):
        budget_service.authorize(db, mission.id, 2.0)


def test_commit_reconciles_estimate_vs_actual(db):
    mission = make_mission(db, 10.0)
    reservation = budget_service.authorize(db, mission.id, 3.0)
    result = budget_service.commit(db, reservation["id"], 4.0)
    assert result["status"] == "committed"
    assert result["actual_usd"] == 4.0
    assert result["over_estimate"] is True
    snap = budget_service.snapshot(db, mission.id)
    assert snap["committed_usd"] == 4.0
    assert snap["reserved_usd"] == 0.0
    assert snap["remaining_usd"] == 6.0


def test_release_restores_budget_on_provider_failure(db):
    mission = make_mission(db, 10.0)
    reservation = budget_service.authorize(db, mission.id, 5.0)
    budget_service.release(db, reservation["id"], note="provider timeout")
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 0.0
    assert snap["remaining_usd"] == 10.0


def test_exhausted_budget_denies_new_work(db):
    mission = make_mission(db, 2.0)
    reservation = budget_service.authorize(db, mission.id, 2.0)
    budget_service.commit(db, reservation["id"], 2.0)
    snap = budget_service.snapshot(db, mission.id)
    assert snap["exhausted"] is True
    with pytest.raises(budget_service.BudgetDenied):
        budget_service.authorize(db, mission.id, 1.0)


def test_increase_requires_approver_and_logs(db):
    mission = make_mission(db, 5.0)
    with pytest.raises(budget_service.BudgetError):
        budget_service.request_increase(db, mission.id, 10.0, approved_by="")
    snap = budget_service.request_increase(
        db, mission.id, 10.0, approved_by="owner@example.com", reason="approved pilot"
    )
    assert snap["cost_limit"] == 10.0
    assert snap["remaining_usd"] == 10.0


def test_idempotency_key_returns_same_reservation(db):
    mission = make_mission(db, 10.0)
    first = budget_service.authorize(db, mission.id, 2.0, idempotency_key="same")
    second = budget_service.authorize(db, mission.id, 2.0, idempotency_key="same")
    assert first["id"] == second["id"]
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 2.0


def test_concurrent_authorizations_do_not_overspend(db):
    mission = make_mission(db, 10.0)

    def worker(_):
        session = TestingSessionLocal()
        try:
            return budget_service.authorize(session, mission.id, 2.0)["status"]
        except budget_service.BudgetDenied:
            return "denied"
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(worker, range(8)))

    assert results.count("reserved") == 5
    assert results.count("denied") == 3
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 10.0
    assert snap["remaining_usd"] == 0.0
