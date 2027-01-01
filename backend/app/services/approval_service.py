"""Canonical pending-approval gates shared by the CLI and the API/UI.

A gate = a paused WorkflowRun with a step waiting for a human decision.
Both `GET /api/v1/workflows/runs/pending` and `conciencia approvals` read
this service, so the web and CLI always agree on what is pending.

G1 (governance hardening): this service is the centralized authorization
boundary for approvals. An approver identity (actor) is required at the
service boundary and RBAC is enforced with the existing user roles.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session


# G1: existing User.role values authorized to approve/reject gates and rerun missions.
APPROVER_ROLES = frozenset({"admin", "owner", "ceo"})


class AuthorizationError(Exception):
    """Raised when the acting identity is absent or lacks the required authority."""


def _role_value(role: Any) -> str:
    if role is None:
        return ""
    value = getattr(role, "value", role)
    return str(value).strip().lower()


def normalize_actor(actor: Any) -> Optional[dict]:
    """Normalize a User ORM object / dict / object into {id, username, role}."""
    if actor is None:
        return None
    if isinstance(actor, dict):
        raw_id = actor.get("id") or actor.get("user_id") or actor.get("sub")
        username = actor.get("username") or actor.get("name")
        role = actor.get("role")
    else:
        raw_id = getattr(actor, "id", None)
        username = getattr(actor, "username", None)
        role = getattr(actor, "role", None)
    if raw_id is None and username is None:
        return None
    return {
        "id": str(raw_id) if raw_id is not None else None,
        "username": str(username) if username is not None else None,
        "role": _role_value(role),
    }


def require_approver(actor: Any, action: str = "approve") -> dict:
    """Fail-closed: require an authenticated actor with an approver role."""
    norm = normalize_actor(actor)
    if not norm:
        raise AuthorizationError(f"Actor identity is required to {action}")
    if norm.get("role") not in APPROVER_ROLES:
        raise AuthorizationError(
            f"Role '{norm.get('role') or 'unknown'}' is not authorized to {action}"
        )
    return norm


def require_rerun_authority(actor: Any) -> dict:
    """Fail-closed: only an approver-role actor may explicitly rerun a completed mission."""
    norm = normalize_actor(actor)
    if not norm:
        raise AuthorizationError(
            "An authorized actor (approver role) is required to rerun a completed mission"
        )
    if norm.get("role") not in APPROVER_ROLES:
        raise AuthorizationError(
            f"Role '{norm.get('role') or 'unknown'}' is not authorized to rerun a completed mission"
        )
    return norm


def actor_from_username(db: Session, username: Optional[str]) -> dict:
    """Resolve an active DB user by username (CLI identity) to a normalized actor. Fail-closed."""
    from app.models.user import User

    if not username or not str(username).strip():
        raise AuthorizationError("Actor username is required (--actor or CONCIENCIA_ACTOR)")
    user = db.query(User).filter(User.username == str(username).strip()).first()
    if not user:
        raise AuthorizationError(f"Actor '{username}' not found")
    if not getattr(user, "is_active", True):
        raise AuthorizationError(f"Actor '{username}' is inactive")
    return normalize_actor(user)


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
    *,
    actor: Any = None,
    idempotency_key: Optional[str] = None,
):
    """Approve/reject a pending gate by workflow run id.

    G1: actor identity is mandatory at the service boundary; RBAC is enforced
    via `require_approver` (existing roles). Reuses the mission path
    (`mission_service.approve_mission_step`) when the gate is linked to a mission
    (keeps MissionRun, signals and evidence in sync). Otherwise it falls back to
    `workflow_engine.approve_step`.
    Returns the refreshed WorkflowRun.
    """
    from app.models.workflow import WorkflowRun
    from app.services import workflow_engine

    actor_norm = require_approver(actor, action="approve" if approved else "reject")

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
        mission_service.approve_mission_step(
            db, str(mission.id), step_index, approved,
            actor=actor_norm, idempotency_key=idempotency_key,
        )
    else:
        workflow_engine.approve_step(
            db, wf_run, step_index, approved,
            actor=actor_norm, idempotency_key=idempotency_key,
        )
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


def revoke_gate(
    db: Session,
    workflow_run_id: str,
    step_index: Optional[int] = None,
    *,
    actor: Any = None,
    reason: Optional[str] = None,
):
    """G3: explicitly revoke a pending approval gate before consumption.

    Revokes the bound ActionAuthorization (if any), cancels the paused run and
    records the decision + audit in the same transaction. After the
    authorization is CONSUMED, revocation can no longer prevent the dispatched
    external action; the service refuses it (terminal state).
    """
    import copy
    from datetime import datetime

    from app.models.audit import audit
    from app.models.mission import Mission, MissionRun
    from app.models.workflow import Workflow, WorkflowRun
    from app.services import authorization_service

    actor_norm = require_approver(actor, action="revoke")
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
    target = next(
        (s for s in waiting if int(s.get("step_index", -1)) == step_index), None,
    )
    if target is None:
        raise ValueError(f"step {step_index} no está esperando aprobación en el run {wf_run.id}")

    auth_id = target.get("authorization_id")
    if auth_id:
        authorization_service.revoke_authorization(
            db, auth_id, actor=actor_norm, reason=reason,
        )

    results = copy.deepcopy(wf_run.step_results or [])
    for r in results:
        if r.get("step_index") == step_index and r.get("status") == "waiting_approval":
            r["status"] = "revoked"
            r["revoked_at"] = datetime.utcnow().isoformat()
            r["revoked_by"] = {
                "id": actor_norm.get("id"),
                "username": actor_norm.get("username"),
                "role": actor_norm.get("role"),
            }
            r["revoke_reason"] = reason
    wf_run.step_results = results
    wf_run.status = "cancelled"
    wf_run.paused_at = None
    wf_run.completed_at = datetime.utcnow()
    wf = db.query(Workflow).filter(Workflow.id == wf_run.workflow_id).first()
    if wf:
        wf.status = "cancelled"
        wf.completed_at = datetime.utcnow()

    mr = db.query(MissionRun).filter(MissionRun.workflow_run_id == wf_run.id).first()
    if mr is not None:
        mr.status = "cancelled"
        mission = db.query(Mission).filter(Mission.id == mr.mission_id).first()
        if mission is not None and mission.status in ("waiting_approval", "running", "paused"):
            mission.status = "cancelled"

    audit(
        db,
        event_type="approval_revoked",
        actor=actor_norm.get("username") or actor_norm.get("id") or "unknown",
        actor_type="user",
        metadata={
            "workflow_run_id": wf_run.id,
            "workflow_id": wf_run.workflow_id,
            "step_index": step_index,
            "step_name": target.get("step_name"),
            "authorization_id": auth_id,
            "reason": reason,
            "actor": actor_norm,
            "decided_at": datetime.utcnow().isoformat(),
        },
        correlation_id=f"revoke:{wf_run.id}:{step_index}"[:50],
        commit=False,
    )
    db.commit()
    db.refresh(wf_run)
    return wf_run
