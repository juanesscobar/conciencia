"""Tests for the CP-001.04 run_mission <-> budget_service wiring."""

import types

from app.models.mission import Mission
from app.models.workflow import Workflow
from app.services import budget_service, mission_service


def _mission(db, budget):
    wf = Workflow(name="wf-budget", definition=[])
    db.add(wf)
    db.commit()
    db.refresh(wf)
    mission = Mission(
        name="Budget wiring",
        objective="test budget wiring",
        type="research",
        status="draft",
        budget=budget,
        workflow_id=wf.id,
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return mission


def test_budget_denied_blocks_execution(db, monkeypatch):
    called = {"execute": 0}

    def should_not_execute(*args, **kwargs):
        called["execute"] += 1
        raise AssertionError("workflow should not execute when budget is denied")

    monkeypatch.setattr(mission_service.workflow_engine, "execute_workflow", should_not_execute)
    mission = _mission(db, {"cost_limit": 0.0, "estimate_usd": 1.0})
    run = mission_service.run_mission(db, mission)
    assert run.status == "failed"
    assert "budget_denied" in (run.error or "")
    db.refresh(mission)
    assert mission.status == "waiting_approval"
    assert called["execute"] == 0
    assert budget_service.snapshot(db, mission.id)["reserved_usd"] == 0.0


def test_budget_commits_actual_cost(db, monkeypatch):
    def fake_execute(db_, wf_id, **kwargs):
        return types.SimpleNamespace(
            id="wfrun-1", status="completed", events=[], step_results=[], current_step=1, error=None
        )

    def fake_sync(db_, mission, run, wf_run, mission_ctx):
        run.status = "completed"
        run.cost_usd = {"total": 0.25}
        mission.status = "completed"

    monkeypatch.setattr(mission_service.workflow_engine, "execute_workflow", fake_execute)
    monkeypatch.setattr(mission_service, "_sync_mission_run", fake_sync)
    mission = _mission(db, {"cost_limit": 1.0, "estimate_usd": 0.2})
    run = mission_service.run_mission(db, mission)
    assert run.status == "completed"
    snap = budget_service.snapshot(db, mission.id)
    assert snap["committed_usd"] == 0.25
    assert snap["reserved_usd"] == 0.0


def test_budget_releases_on_execution_failure(db, monkeypatch):
    def failing_execute(*args, **kwargs):
        raise RuntimeError("provider timeout")

    monkeypatch.setattr(mission_service.workflow_engine, "execute_workflow", failing_execute)
    mission = _mission(db, {"cost_limit": 1.0, "estimate_usd": 0.5})
    run = mission_service.run_mission(db, mission)
    assert run.status == "failed"
    snap = budget_service.snapshot(db, mission.id)
    assert snap["reserved_usd"] == 0.0
    assert snap["committed_usd"] == 0.0
