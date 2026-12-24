"""Canonical pending-approval gates shared by the CLI and the API/UI.

A gate = a paused WorkflowRun with a step waiting for a human decision.
Both `GET /api/v1/workflows/runs/pending` and `conciencia approvals` read
this service, so the web and CLI always agree on what is pending.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session


def _short(value: str) -> str:
    return str(value).replace("-", "")[:8]


def pending_gates(db: Session, limit: int = 100) -> list[dict[str, Any]]:
    """Return every paused workflow run with its waiting_approval step.

    Enriches each gate with the linked Mission/MissionRun when they exist
    (MissionRun.workflow_run_id is the canonical link). Gates without a
    mission run are returned with mission fields set to None.
    """
    from app.models.workflow import Workflow, WorkflowRun
    from app.models.mission import Mission, MissionRun

    runs = (
        db.query(WorkflowRun)
        .filter(WorkflowRun.status == "paused")
        .order_by(WorkflowRun.started_at.desc())
        .limit(limit)
        .all()
    )
    if not runs:
        return []

    wf_names = {
        w.id: w.name
        for w in db.query(Workflow).filter(Workflow.id.in_([r.workflow_id for r in runs])).all()
    }
    mission_runs = db.query(MissionRun).filter(
        MissionRun.workflow_run_id.in_([r.id for r in runs])
    ).all()
    mr_by_wf = {mr.workflow_run_id: mr for mr in mission_runs}
    mission_ids = list({mr.mission_id for mr in mission_runs})
    missions = {
        m.id: m
        for m in db.query(Mission).filter(Mission.id.in_(mission_ids)).all()
    } if mission_ids else {}

    gates: list[dict[str, Any]] = []
    for run in runs:
        waiting = [s for s in (run.step_results or []) if s.get("status") == "waiting_approval"]
        if not waiting:
            continue
        mr = mr_by_wf.get(run.id)
        mission = missions.get(mr.mission_id) if mr else None
        for step in waiting:
            gates.append({
                "workflow_run_id": run.id,
                "workflow_run_ref": _short(run.id),
                "workflow_id": run.workflow_id,
                "workflow_name": wf_names.get(run.workflow_id) or "Workflow",
                "step_index": int(step.get("step_index", run.current_step or 0)),
                "step_name": step.get("step_name") or f"step_{step.get('step_index')}",
                "step_status": step.get("status"),
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "paused_at": run.paused_at.isoformat() if run.paused_at else None,
                "mission_id": str(mission.id) if mission else None,
                "mission_ref": ("M-" + _short(str(mission.id))) if mission else None,
                "mission_name": mission.name if mission else None,
                "mission_status": mission.status if mission else None,
                "mission_run_id": str(mr.id) if mr else None,
                "mission_run_ref": ("R-" + _short(str(mr.id))) if mr else None,
            })
    gates.sort(key=lambda g: g.get("started_at") or "", reverse=True)
    return gates


def _resolve_workflow_run(db: Session, ref: str):
    from app.models.workflow import WorkflowRun

    ref = str(ref).strip()
    run = db.query(WorkflowRun).filter(WorkflowRun.id == ref).first()
    if run:
        return run
    hits = db.query(WorkflowRun).filter(WorkflowRun.id.like(f"{ref}%")).limit(2).all()
    if len(hits) == 1:
        return hits[0]
    return None


def approve_gate(
    db: Session,
    workflow_run_id: str,
    step_index: Optional[int] = None,
    approved: bool = True,
):
    """Approve/reject a pending gate by workflow run id.

    Reuses the mission path (`mission_service.approve_mission_step`) when the
    gate is linked to a mission (keeps MissionRun, signals and evidence in
    sync). Otherwise it falls back to `workflow_engine.approve_step`.
    Returns the refreshed WorkflowRun.
    """
    from app.models.workflow import WorkflowRun
    from app.services import workflow_engine

    wf_run = _resolve_workflow_run(db, workflow_run_id)
    if not wf_run:
        raise ValueError(f"WorkflowRun no encontrado: {workflow_run_id}")

    waiting = [s for s in (wf_run.step_results or []) if s.get("status") == "waiting_approval"]
    if step_index is None:
        if not waiting:
            raise ValueError("el run no tiene steps esperando aprobación")
        step_index = int(waiting[0].get("step_index", wf_run.current_step or 0))
    else:
        step_index = int(step_index)

    from app.models.mission import Mission, MissionRun
    from app.services import mission_service

    mr = db.query(MissionRun).filter(MissionRun.workflow_run_id == wf_run.id).first()
    mission = db.query(Mission).filter(Mission.id == mr.mission_id).first() if mr else None
    if mission is not None and mission.workflow_id:
        mission_service.approve_mission_step(db, str(mission.id), step_index, approved)
    else:
        workflow_engine.approve_step(db, wf_run, step_index, approved)
        if mr is not None and mission is not None:
            # keep the MissionRun in sync without re-running the workflow
            db.refresh(wf_run)
            mr.status = wf_run.status
            if wf_run.status == "completed":
                mission.status = "completed"
            db.commit()
    db.refresh(wf_run)
    return wf_run


def mission_ref_for_run(db: Session, workflow_run_id: str) -> Optional[str]:
    """Return the mission UUID linked to a workflow run, if any."""
    from app.models.mission import MissionRun

    mr = db.query(MissionRun).filter(MissionRun.workflow_run_id == workflow_run_id).first()
    return str(mr.mission_id) if mr else None
