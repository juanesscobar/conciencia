"""G3 ActionAuthorization - enforceable, single-use action binding.

An ActionAuthorization ties a human approval decision to ONE canonical action:
the target, the tool identity, the exact canonical parameters (RFC 8785 JCS
digest, SHA-256) and the applicable budget reservation / approved spending
ceiling. It is consumed atomically at the dispatch boundary.

Lifecycle:
    proposed -> waiting_approval -> approved -> consumed
    proposed|waiting_approval|approved -> rejected | revoked | expired

APPROVED does not mean EXECUTED (execution_state tracks dispatch separately).
CONSUMED does not mean VERIFIED success.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
)

from app.database import Base

AUTHORIZATION_SCHEMA_VERSION = "1.0"

AUTHORIZATION_STATUSES = (
    "proposed",
    "waiting_approval",
    "approved",
    "consumed",
    "rejected",
    "revoked",
    "expired",
)

AUTHORIZATION_TERMINAL_STATUSES = ("consumed", "rejected", "revoked", "expired")

# P5 / G4 compatibility: execution state kept separate from authorization state.
EXECUTION_STATES = ("not_attempted", "dispatched", "outcome_known", "outcome_unknown")


class ActionAuthorization(Base):
    __tablename__ = "action_authorizations"
    __table_args__ = (
        Index("ix_action_authz_status", "status"),
        Index("ix_action_authz_workflow_run", "workflow_run_id"),
        Index("ix_action_authz_mission", "mission_id"),
        Index("ix_action_authz_digest", "payload_digest"),
    )

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    schema_version = Column(String(16), nullable=False, default=AUTHORIZATION_SCHEMA_VERSION)
    status = Column(String(24), nullable=False, default="proposed")

    # Action identity (bound at proposal, re-verified at consume)
    action_type = Column(String(64), nullable=False)
    tool_identity = Column(String(160), nullable=False)
    target_resource = Column(String(255), nullable=False)
    action_payload = Column(JSON, nullable=False)          # canonical action descriptor (JSON)
    canonical_payload = Column(Text, nullable=False)       # RFC 8785 canonical JSON string
    payload_digest = Column(String(64), nullable=False)    # SHA-256 hex

    # Context links (where applicable)
    mission_id = Column(Uuid, ForeignKey("missions.id"), nullable=True)
    mission_run_id = Column(Uuid, nullable=True)
    workflow_id = Column(String(64), nullable=True)
    workflow_run_id = Column(String(64), nullable=True)
    step_index = Column(Integer, nullable=True)

    # Requesting actor
    requesting_actor_id = Column(String(64), nullable=True)
    requesting_actor_username = Column(String(120), nullable=True)

    # Approving actor + authority
    approving_actor_id = Column(String(64), nullable=True)
    approving_actor_username = Column(String(120), nullable=True)
    approving_authority = Column(String(32), nullable=True)

    # Budget binding
    budget_reservation_id = Column(String(64), nullable=True)
    spending_ceiling_micros = Column(BigInteger, nullable=True)

    # Policy binding
    policy_version = Column(String(80), nullable=True)
    policy_snapshot = Column(JSON, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    proposed_at = Column(DateTime, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    consumed_at = Column(DateTime, nullable=True)
    consumed_by = Column(String(120), nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejected_by = Column(String(120), nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    revoked_by = Column(String(120), nullable=True)
    revoke_reason = Column(String(255), nullable=True)
    expired_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Idempotency binding of the approval decision to actor + operation + payload
    approval_idempotency_key = Column(String(160), nullable=True)
    approval_request_hash = Column(String(64), nullable=True)

    # P5 / G4 compatibility (prepared, not a full recovery architecture)
    execution_state = Column(String(24), nullable=False, default="not_attempted")
    dispatch_attempted_at = Column(DateTime, nullable=True)
    provider_idempotency_key = Column(String(160), nullable=True)
    lease_owner = Column(String(120), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    fencing_token = Column(Integer, nullable=True)
    dispatch_outcome = Column(JSON, nullable=True)

    # Evidence / correlation references
    evidence_ref = Column(String(160), nullable=True)
    correlation_id = Column(String(64), nullable=True)

    def to_dict(self) -> dict:
        def _iso(value):
            return value.isoformat() if value else None

        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "status": self.status,
            "action_type": self.action_type,
            "tool_identity": self.tool_identity,
            "target_resource": self.target_resource,
            "action_payload": self.action_payload,
            "canonical_payload": self.canonical_payload,
            "payload_digest": self.payload_digest,
            "mission_id": str(self.mission_id) if self.mission_id else None,
            "mission_run_id": str(self.mission_run_id) if self.mission_run_id else None,
            "workflow_id": self.workflow_id,
            "workflow_run_id": self.workflow_run_id,
            "step_index": self.step_index,
            "requesting_actor_id": self.requesting_actor_id,
            "requesting_actor_username": self.requesting_actor_username,
            "approving_actor_id": self.approving_actor_id,
            "approving_actor_username": self.approving_actor_username,
            "approving_authority": self.approving_authority,
            "budget_reservation_id": self.budget_reservation_id,
            "spending_ceiling_micros": self.spending_ceiling_micros,
            "policy_version": self.policy_version,
            "policy_snapshot": self.policy_snapshot,
            "created_at": _iso(self.created_at),
            "proposed_at": _iso(self.proposed_at),
            "approved_at": _iso(self.approved_at),
            "expires_at": _iso(self.expires_at),
            "consumed_at": _iso(self.consumed_at),
            "consumed_by": self.consumed_by,
            "rejected_at": _iso(self.rejected_at),
            "rejected_by": self.rejected_by,
            "revoked_at": _iso(self.revoked_at),
            "revoked_by": self.revoked_by,
            "revoke_reason": self.revoke_reason,
            "expired_at": _iso(self.expired_at),
            "approval_idempotency_key": self.approval_idempotency_key,
            "approval_request_hash": self.approval_request_hash,
            "execution_state": self.execution_state,
            "dispatch_attempted_at": _iso(self.dispatch_attempted_at),
            "provider_idempotency_key": self.provider_idempotency_key,
            "lease_owner": self.lease_owner,
            "lease_expires_at": _iso(self.lease_expires_at),
            "fencing_token": self.fencing_token,
            "dispatch_outcome": self.dispatch_outcome,
            "evidence_ref": self.evidence_ref,
            "correlation_id": self.correlation_id,
        }
