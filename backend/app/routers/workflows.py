"""Workflow router — crear workflows declarativos y ejecutarlos."""

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.models.workflow import Workflow, WorkflowRun, create_workflow
from app.models.user import User
from app.services.auth import get_current_user
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"], dependencies=[Depends(get_current_user)])


class StepDef(BaseModel):
    name: str
    agent_id: Optional[str] = None
    required_capabilities: Optional[List[str]] = None
    task: Optional[str] = None
    context: Optional[str] = None
    approval: bool = False
    timeout: Optional[int] = None
    retries: int = 0
    max_cost: Optional[float] = None
    # Fase F: bloque paralelo (fan-out/fan-in)
    parallel: bool = False
    steps: Optional[List[dict]] = None
    max_parallel: Optional[int] = None
    # Fase F: filtrar matching por runtime (ej: claude_code)
    runtime: Optional[str] = None
    # Fase G: harness versionado para este step (override del de la misión)
    harness_id: Optional[str] = None
    # Fase K: step WebMCP — interactúa con una app web WebMCP-enabled
    webmcp: Optional[dict] = None


class WorkflowCreate(BaseModel):
    name: str
    project_id: Optional[str] = None
    steps: List[StepDef]


class WorkflowResponse(BaseModel):
    id: str
    name: str
    project_id: Optional[str] = None
    definition: list = []
    status: str
    current_step: int
    error: Optional[str] = None
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class RunResponse(BaseModel):
    id: str
    workflow_id: str
    workflow_name: Optional[str] = None
    status: str
    step_results: list = []
    events: list = []
    current_step: int = 0
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class ApprovalRequest(BaseModel):
    approved: bool


class ApprovalRevokeRequest(BaseModel):
    step_index: Optional[int] = None
    reason: Optional[str] = None


@router.post("/", response_model=WorkflowResponse, status_code=201)
def create_wf(req: WorkflowCreate, db: Session = Depends(get_db)):
    definition = [s.model_dump() for s in req.steps]
    wf = create_workflow(db, name=req.name, project_id=req.project_id, definition=definition)
    return WorkflowResponse(**wf.to_dict())


@router.get("/", response_model=List[WorkflowResponse])
def list_wf(db: Session = Depends(get_db)):
    wfs = db.query(Workflow).order_by(Workflow.created_at.desc()).limit(50).all()
    return [WorkflowResponse(**w.to_dict()) for w in wfs]


@router.get("/{wf_id}", response_model=WorkflowResponse)
def get_wf(wf_id: str, db: Session = Depends(get_db)):
    wf = db.query(Workflow).filter(Workflow.id == wf_id).first()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return WorkflowResponse(**wf.to_dict())


@router.get("/{wf_id}/runs", response_model=List[RunResponse])
def list_runs(wf_id: str, db: Session = Depends(get_db)):
    wf = db.query(Workflow).filter(Workflow.id == wf_id).first()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found")
    runs = (
        db.query(WorkflowRun)
        .filter(WorkflowRun.workflow_id == wf_id)
        .order_by(WorkflowRun.started_at.desc())
        .limit(20)
        .all()
    )
    return [RunResponse(**r.to_dict()) for r in runs]


@router.post("/{wf_id}/run", response_model=RunResponse)
def run_wf(
    wf_id: str,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services import budget_service
    from app.services.workflow_engine import execute_workflow

    wf = db.query(Workflow).filter(Workflow.id == wf_id).first()
    if not wf:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if wf.status in ("running", "paused"):
        raise HTTPException(status_code=409, detail="Workflow ya está corriendo o pausado con aprobación pendiente")

    # G2: unified governed dispatch — a reservation is required before execution.
    try:
        reservation = budget_service.authorize_dispatch(
            db,
            estimate_usd=budget_service.estimate_workflow_usd(wf),
            operation="workflow_run",
            scope_key=f"workflow:{wf.id}",
            actor_id=str(current_user.id),
            idempotency_key=idempotency_key,
            meta={"workflow_id": wf.id},
        )
    except budget_service.BudgetDenied as e:
        raise HTTPException(status_code=402, detail=f"budget_denied: {e}")
    try:
        run = execute_workflow(
            db, wf.id, actor=current_user, budget_reservation_id=reservation["id"],
        )
    except Exception as e:  # noqa: BLE001
        try:
            if budget_service.is_ambiguous_error(e):
                budget_service.mark_uncertain(db, reservation["id"], reason=str(e)[:200])
            else:
                budget_service.release(db, reservation["id"], note="workflow run failed before execution")
        except Exception:  # noqa: BLE001
            pass
        raise HTTPException(status_code=500, detail=str(e)[:300])

    if run.status == "paused":
        # G3: keep the reservation held while the workflow waits for human approval.
        return RunResponse(**run.to_dict())
    actual = round(sum(float(step.get("cost") or 0.0) for step in (run.step_results or [])), 6)
    try:
        if run.status == "failed":
            if budget_service.is_ambiguous_error(run.error or ""):
                budget_service.mark_uncertain(
                    db, reservation["id"], reason=(run.error or "")[:200],
                )
            else:
                budget_service.release(db, reservation["id"], note="workflow run failed")
        else:
            budget_service.settle(
                db, reservation["id"], actual,
                attribution={"workflow_id": wf.id, "workflow_run_id": run.id},
            )
    except Exception:  # noqa: BLE001
        pass
    return RunResponse(**run.to_dict())


@router.get("/runs/pending", response_model=List[RunResponse])
def pending_approvals(db: Session = Depends(get_db)):
    """Runs pausados esperando aprobación humana (cola de approval gates).

    Canonical source: `app.services.approval_service.pending_gates` (shared with
    the CLI so web and terminal always show the same gates).
    """
    from app.services import approval_service

    gates = approval_service.pending_gates(db, limit=50)
    run_ids = [g["workflow_run_id"] for g in gates]
    if not run_ids:
        return []
    runs = db.query(WorkflowRun).filter(WorkflowRun.id.in_(run_ids)).all()
    by_id = {r.id: r for r in runs}
    names = {g["workflow_run_id"]: g["workflow_name"] for g in gates}
    ordered = [by_id[i] for i in run_ids if i in by_id]
    return [
        RunResponse(**r.to_dict(), workflow_name=names.get(r.id))
        for r in ordered
    ]


@router.get("/runs/{run_id}", response_model=RunResponse)
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return RunResponse(**run.to_dict())


@router.post("/runs/{run_id}/approve", response_model=RunResponse)
def approve_run(
    run_id: str,
    req: ApprovalRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services import approval_service, authorization_service

    run = db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        # audit §12: approval_service valida que el run esté paused/waiting_approval
        # y reutiliza el path de misión (MissionRun/signals/evidence sync).
        # G1: actor identity + RBAC + atomic consumption.
        run = approval_service.approve_gate(
            db, run_id, run.current_step, req.approved,
            actor=current_user, idempotency_key=idempotency_key,
        )
    except approval_service.AuthorizationError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except authorization_service.AuthorizationBudgetError as e:
        raise HTTPException(status_code=402, detail=f"budget_denied: {e}")
    except authorization_service.AuthorizationStateError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except authorization_service.AuthorizationError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return RunResponse(**run.to_dict())


@router.post("/runs/{run_id}/revoke", response_model=RunResponse)
def revoke_run(
    run_id: str,
    req: Optional[ApprovalRevokeRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """G3: revoke a pending approval gate before consumption."""
    from app.services import approval_service, authorization_service

    run = db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        run = approval_service.revoke_gate(
            db, run_id, (req.step_index if req else None),
            actor=current_user, reason=(req.reason if req else None),
        )
    except approval_service.AuthorizationError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except authorization_service.AuthorizationError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return RunResponse(**run.to_dict())


@router.post("/runs/{run_id}/pause", response_model=RunResponse)
def pause_run(run_id: str, db: Session = Depends(get_db)):
    from app.services.workflow_engine import pause_run as _pause

    run = db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    run = _pause(db, run)
    return RunResponse(**run.to_dict())


@router.post("/runs/{run_id}/cancel", response_model=RunResponse)
def cancel_run(run_id: str, db: Session = Depends(get_db)):
    from app.services.workflow_engine import cancel_run as _cancel

    run = db.query(WorkflowRun).filter(WorkflowRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    run = _cancel(db, run)
    return RunResponse(**run.to_dict())
