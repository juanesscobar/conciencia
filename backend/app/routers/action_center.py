"""Action Center — read-only aggregation of existing tasks, signals and approvals (v8.1)."""
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.auth import get_current_user
from app.models.task import Task, TaskStatus, TaskPriority
from app.models.signal import Signal
from app.models.workflow import Workflow, WorkflowRun

router = APIRouter(
    prefix="/api/v1/action-center",
    tags=["action-center"],
    dependencies=[Depends(get_current_user)],
)


def _iso(value: Any) -> str | None:
    if not value:
        return None
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)


@router.get("")
def get_action_center(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return actionable work from existing entities, with source/timestamp metadata."""
    now = datetime.now(timezone.utc).isoformat()
    closed = {TaskStatus.DONE, TaskStatus.CANCELLED}
    tasks = [t for t in db.query(Task).all() if getattr(t, "status", None) not in closed]
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    def prio(t):
        p = getattr(t.priority, "value", t.priority) if t.priority is not None else "medium"
        return priority_order.get(str(p), 9)
    tasks.sort(key=prio)
    signals = db.query(Signal).filter(Signal.status == "new").all()
    runs = db.query(WorkflowRun).filter(WorkflowRun.status == "paused").all()
    wf_names = {w.id: w.name for w in db.query(Workflow).filter(Workflow.id.in_([r.workflow_id for r in runs])).all()} if runs else {}

    items: list[dict[str, Any]] = []
    for t in tasks:
        items.append({
            "kind": "task",
            "id": str(t.id),
            "title": t.title,
            "description": t.description,
            "priority": getattr(t.priority, "value", t.priority),
            "status": getattr(t.status, "value", t.status),
            "due_date": _iso(t.due_date),
            "source": "tasks",
            "verification": "LOCAL_REAL_DB",
            "timestamp": _iso(t.updated_at) or now,
            "next_action": "review_task",
        })
    for s in signals:
        items.append({
            "kind": "signal",
            "id": str(s.id),
            "title": s.title,
            "description": s.summary,
            "priority": "high" if s.type in ("risk", "opportunity") else "medium",
            "status": s.status,
            "due_date": None,
            "source": "signals",
            "verification": "LOCAL_REAL_DB",
            "timestamp": _iso(s.created_at) or now,
            "next_action": "review_signal",
        })
    for r in runs:
        step = (r.step_results or [])[r.current_step] if r.step_results and r.current_step < len(r.step_results) else {}
        items.append({
            "kind": "approval",
            "id": r.id,
            "title": wf_names.get(r.workflow_id, "Workflow approval"),
            "description": (step.get("step_name") if isinstance(step, dict) else None) or "Approval pending",
            "priority": "high",
            "status": r.status,
            "due_date": None,
            "source": "workflow_runs",
            "verification": "LOCAL_REAL_DB",
            "timestamp": _iso(r.paused_at) or _iso(r.started_at) or now,
            "next_action": "approve_or_reject",
        })
    items.sort(key=lambda i: ({"approval": 0, "signal": 1, "task": 2}.get(i["kind"], 3), i["priority"]))
    return {
        "generated_at": now,
        "verification": "LOCAL_REAL_DB",
        "summary": {
            "total_actions": len(items),
            "tasks_open": len(tasks),
            "tasks_high_priority": sum(1 for t in tasks if str(getattr(t.priority, "value", t.priority)) in ("critical", "high")),
            "signals_new": len(signals),
            "approvals_pending": len(runs),
        },
        "indicators": {
            "tasks": {"source": "tasks", "timestamp": now, "status": "live"},
            "signals": {"source": "signals", "timestamp": now, "status": "live"},
            "approvals": {"source": "workflow_runs", "timestamp": now, "status": "live"},
        },
        "items": items,
    }
