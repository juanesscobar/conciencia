"""G3 ActionAuthorization router — read-only listing + explicit revocation."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.services.auth import get_current_user

router = APIRouter(
    prefix="/api/v1/authorizations",
    tags=["authorizations"],
    dependencies=[Depends(get_current_user)],
)


class AuthorizationResponse(BaseModel):
    id: str
    schema_version: str
    status: str
    action_type: str
    tool_identity: str
    target_resource: str
    action_payload: dict = {}
    canonical_payload: str
    payload_digest: str
    mission_id: Optional[str] = None
    mission_run_id: Optional[str] = None
    workflow_id: Optional[str] = None
    workflow_run_id: Optional[str] = None
    step_index: Optional[int] = None
    requesting_actor_id: Optional[str] = None
    requesting_actor_username: Optional[str] = None
    approving_actor_id: Optional[str] = None
    approving_actor_username: Optional[str] = None
    approving_authority: Optional[str] = None
    budget_reservation_id: Optional[str] = None
    spending_ceiling_micros: Optional[int] = None
    policy_version: Optional[str] = None
    policy_snapshot: Optional[dict] = None
    created_at: Optional[str] = None
    proposed_at: Optional[str] = None
    approved_at: Optional[str] = None
    expires_at: Optional[str] = None
    consumed_at: Optional[str] = None
    consumed_by: Optional[str] = None
    rejected_at: Optional[str] = None
    rejected_by: Optional[str] = None
    revoked_at: Optional[str] = None
    revoked_by: Optional[str] = None
    revoke_reason: Optional[str] = None
    expired_at: Optional[str] = None
    approval_idempotency_key: Optional[str] = None
    execution_state: str = "not_attempted"
    dispatch_attempted_at: Optional[str] = None
    provider_idempotency_key: Optional[str] = None
    lease_owner: Optional[str] = None
    lease_expires_at: Optional[str] = None
    fencing_token: Optional[int] = None
    dispatch_outcome: Optional[dict] = None
    evidence_ref: Optional[str] = None
    correlation_id: Optional[str] = None


class RevokeRequest(BaseModel):
    reason: Optional[str] = None


@router.get("", response_model=List[AuthorizationResponse])
def list_authorizations_route(
    workflow_run_id: Optional[str] = None,
    mission_id: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    from app.services import authorization_service

    rows = authorization_service.list_authorizations(
        db, workflow_run_id=workflow_run_id, mission_id=mission_id, status=status,
    )
    return [AuthorizationResponse(**r.to_dict()) for r in rows]


@router.get("/{authorization_id}", response_model=AuthorizationResponse)
def get_authorization_route(authorization_id: str, db: Session = Depends(get_db)):
    from app.services import authorization_service

    row = authorization_service.get_authorization(db, authorization_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Authorization not found")
    return AuthorizationResponse(**row.to_dict())


@router.post("/{authorization_id}/revoke", response_model=AuthorizationResponse)
def revoke_authorization_route(
    authorization_id: str,
    req: Optional[RevokeRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services import approval_service, authorization_service

    try:
        row = authorization_service.revoke_authorization(
            db, authorization_id, actor=current_user, reason=(req.reason if req else None),
        )
    except approval_service.AuthorizationError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except authorization_service.AuthorizationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except authorization_service.AuthorizationStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return AuthorizationResponse(**row.to_dict())
