"""G4 Reliable Execution & Recovery - durable execution outbox models.

ExecutionIntent: durable record of an authorized action that must be executed
(outbox). Written in the SAME transaction as the ActionAuthorization consumption
so a crash cannot leave a consumed authorization without a durable intent.

ExecutionAttempt: one row per worker claim/attempt (fencing history).

States (execution lifecycle):
    queued -> claimed -> dispatching -> executed
                                     -> failed_confirmed
                                     -> uncertain -> reconciling -> verified | failed_confirmed
"""

import uuid
from datetime import datetime

from sqlalchemy import (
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

EXECUTION_SCHEMA_VERSION = "1.0"

EXECUTION_STATES = (
    "queued",
    "claimed",
    "dispatching",
    "executed",
    "failed_confirmed",
    "uncertain",
    "reconciling",
    "verified",
)

EXECUTION_TERMINAL_STATES = ("executed", "failed_confirmed", "verified")
EXECUTION_IN_FLIGHT_STATES = ("claimed", "dispatching")
EXECUTION_UNCERTAIN_STATES = ("uncertain", "reconciling")


class ExecutionIntent(Base):
    __tablename__ = "execution_intents"
    __table_args__ = (
        Index("ix_exec_intent_state", "state"),
        Index("ix_exec_intent_authorization", "authorization_id"),
        Index("ix_exec_intent_workflow_run", "workflow_run_id"),
        Index("ix_exec_intent_mission", "mission_id"),
    )

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    schema_version = Column(String(16), nullable=False, default=EXECUTION_SCHEMA_VERSION)

    # ActionAuthorization reference + digest
    authorization_id = Column(String(64), ForeignKey("action_authorizations.id"), nullable=True)
    authorization_digest = Column(String(64), nullable=True)

    # Mission / workflow / step references
    mission_id = Column(Uuid, ForeignKey("missions.id"), nullable=True)
    mission_run_id = Column(Uuid, nullable=True)
    workflow_id = Column(String(64), nullable=True)
    workflow_run_id = Column(String(64), nullable=True)
    step_index = Column(Integer, nullable=True)

    # Immutable canonical action snapshot
    action_type = Column(String(64), nullable=False)
    tool_identity = Column(String(160), nullable=False)
    target_resource = Column(String(255), nullable=False)
    action_payload = Column(JSON, nullable=False)
    canonical_payload = Column(Text, nullable=False)
    payload_digest = Column(String(64), nullable=False)

    # Budget reservation + deterministic provider idempotency key
    budget_reservation_id = Column(String(64), nullable=True)
    provider_idempotency_key = Column(String(160), nullable=True, unique=True)
    provider_capability = Column(String(40), nullable=True)

    # Execution lifecycle
    state = Column(String(24), nullable=False, default="queued")
    attempt_count = Column(Integer, nullable=False, default=0)
    lease_owner = Column(String(120), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    fencing_token = Column(Integer, nullable=False, default=0)

    # Outcome / evidence
    result_payload = Column(JSON, nullable=True)      # generated output (not verification)
    error = Column(Text, nullable=True)
    outcome = Column(JSON, nullable=True)
    verification = Column(JSON, nullable=True)        # {verified_by, verified_at, evidence, resolution}
    verification_state = Column(String(24), nullable=True)  # null | verified | failed_confirmed
    evidence_ref = Column(String(160), nullable=True)
    correlation_id = Column(String(64), nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    claimed_at = Column(DateTime, nullable=True)
    dispatch_started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        def _iso(value):
            return value.isoformat() if value else None

        return {
            "id": self.id,
            "schema_version": self.schema_version,
            "authorization_id": self.authorization_id,
            "authorization_digest": self.authorization_digest,
            "mission_id": str(self.mission_id) if self.mission_id else None,
            "mission_run_id": str(self.mission_run_id) if self.mission_run_id else None,
            "workflow_id": self.workflow_id,
            "workflow_run_id": self.workflow_run_id,
            "step_index": self.step_index,
            "action_type": self.action_type,
            "tool_identity": self.tool_identity,
            "target_resource": self.target_resource,
            "action_payload": self.action_payload,
            "canonical_payload": self.canonical_payload,
            "payload_digest": self.payload_digest,
            "budget_reservation_id": self.budget_reservation_id,
            "provider_idempotency_key": self.provider_idempotency_key,
            "provider_capability": self.provider_capability,
            "state": self.state,
            "attempt_count": self.attempt_count,
            "lease_owner": self.lease_owner,
            "lease_expires_at": _iso(self.lease_expires_at),
            "fencing_token": self.fencing_token,
            "result_payload": self.result_payload,
            "error": self.error,
            "outcome": self.outcome,
            "verification": self.verification,
            "verification_state": self.verification_state,
            "evidence_ref": self.evidence_ref,
            "correlation_id": self.correlation_id,
            "created_at": _iso(self.created_at),
            "claimed_at": _iso(self.claimed_at),
            "dispatch_started_at": _iso(self.dispatch_started_at),
            "completed_at": _iso(self.completed_at),
            "updated_at": _iso(self.updated_at),
        }


class ExecutionAttempt(Base):
    __tablename__ = "execution_attempts"
    __table_args__ = (
        Index("ix_exec_attempt_intent", "intent_id"),
    )

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    intent_id = Column(String(64), ForeignKey("execution_intents.id"), nullable=False, index=True)
    attempt_no = Column(Integer, nullable=False, default=1)
    worker_id = Column(String(120), nullable=True)
    fencing_token = Column(Integer, nullable=False, default=0)
    state = Column(String(24), nullable=False, default="claimed")
    provider_idempotency_key = Column(String(160), nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    dispatch_started_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    error = Column(Text, nullable=True)
    outcome = Column(JSON, nullable=True)

    def to_dict(self) -> dict:
        def _iso(value):
            return value.isoformat() if value else None

        return {
            "id": self.id,
            "intent_id": self.intent_id,
            "attempt_no": self.attempt_no,
            "worker_id": self.worker_id,
            "fencing_token": self.fencing_token,
            "state": self.state,
            "provider_idempotency_key": self.provider_idempotency_key,
            "started_at": _iso(self.started_at),
            "dispatch_started_at": _iso(self.dispatch_started_at),
            "ended_at": _iso(self.ended_at),
            "error": self.error,
            "outcome": self.outcome,
        }
