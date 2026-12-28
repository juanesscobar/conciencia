"""G4 execution outbox service - durable intent, leases, fencing, recovery.

Guarantees (PostgreSQL):
- ExecutionIntent is created in the SAME transaction as the ActionAuthorization
  consumption (see authorization_service.consume_authorization). A crash cannot
  leave a consumed authorization without a durable intent.
- Claiming uses SELECT ... FOR UPDATE SKIP LOCKED (claim_next_intent) or a row
  lock on a specific intent; single winner under concurrency.
- fencing_token is monotonic per intent; every state change performed by a
  worker is conditional on (lease_owner, fencing_token, state, lease validity),
  so a stale worker cannot overwrite newer execution state.
- No database transaction/lock is held during the external provider call.
- Expired in-flight executions are NEVER blindly redispatched: an expired
  `dispatching` lease moves to `reconciling` (uncertain); an expired `claimed`
  lease (no dispatch started) is requeued safely.
- Budget: confirmed pre-dispatch failure releases; executed settles actual once
  (budget_service.settle is idempotent); unknown outcome marks the reservation
  `uncertain` and never auto-releases it.
"""

from __future__ import annotations

import logging
import threading
import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.execution_intent import (
    EXECUTION_IN_FLIGHT_STATES,
    EXECUTION_TERMINAL_STATES,
    EXECUTION_UNCERTAIN_STATES,
    ExecutionAttempt,
    ExecutionIntent,
)
from app.services import provider_capabilities

log = logging.getLogger("execution")

DEFAULT_LEASE_SECONDS = 60
DEFAULT_RESERVATION_IDLE_TTL_SECONDS = 24 * 3600
DIRECT_POLICY_VERSION = "g4-direct-v1"
DIRECT_POLICY_SETTING = "governance.direct_execution_policy"  # governed | blocked
DIRECT_EXECUTION_POLICY = DIRECT_POLICY_VERSION

_LOCK = threading.RLock()  # SQLite/dev fallback only (not authoritative on PG)


class ExecutionError(RuntimeError):
    """Base execution outbox error."""


class ExecutionNotFound(ExecutionError):
    pass


class ExecutionStateError(ExecutionError):
    """Invalid execution state transition."""


class ExecutionConflict(ExecutionError):
    """Intent already claimed / concurrent claim lost."""


class StaleFencingToken(ExecutionError):
    """Worker lease lost or fencing token is stale; state not modified."""


def _is_pg(db: Session) -> bool:
    try:
        return db.get_bind().dialect.name == "postgresql"
    except Exception:  # noqa: BLE001
        return False


def _proc_lock(db: Session):
    return nullcontext() if _is_pg(db) else _LOCK


def _now(now: Optional[datetime] = None) -> datetime:
    return now or datetime.utcnow()


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() + "Z" if value else None


def _audit(db: Session, *, event_type: str, actor: Optional[dict], metadata: dict,
           correlation_id: Optional[str], commit: bool = False):
    from app.models.audit import audit as _write_audit

    actor_label = "system"
    if actor:
        actor_label = actor.get("username") or actor.get("id") or "system"
    return _write_audit(
        db,
        event_type=event_type,
        actor=actor_label,
        actor_type="user" if actor else "system",
        metadata=metadata,
        correlation_id=(correlation_id or f"exec:{uuid.uuid4().hex[:12]}")[:50],
        commit=commit,
    )


def _require_approver_actor(db: Session, actor: Any, action: str):
    from app.services import authorization_service

    norm = authorization_service._normalize_actor(actor)
    if not norm or norm.get("role") not in authorization_service.APPROVER_ROLES:
        try:
            _audit(db, event_type="execution_authority_failed", actor=norm,
                   metadata={"attempted_action": action, "actor": norm,
                             "reason": "missing_actor" if not norm else "insufficient_role"},
                   correlation_id=None)
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
        raise authorization_service.AuthorizationAuthorityError(
            f"Actor con autoridad requerida es obligatorio para {action}"
        )
    return norm


def _lock_intent(db: Session, intent_id: str) -> Optional[ExecutionIntent]:
    q = db.query(ExecutionIntent).filter(ExecutionIntent.id == str(intent_id))
    if _is_pg(db):
        q = q.with_for_update().populate_existing()
    return q.first()


def get_intent(db: Session, intent_id: str) -> Optional[ExecutionIntent]:
    return db.query(ExecutionIntent).filter(ExecutionIntent.id == str(intent_id)).first()


def list_intents(
    db: Session,
    *,
    state: Optional[str] = None,
    authorization_id: Optional[str] = None,
    workflow_run_id: Optional[str] = None,
    mission_id: Optional[str] = None,
    limit: int = 100,
) -> list[ExecutionIntent]:
    q = db.query(ExecutionIntent).order_by(ExecutionIntent.created_at.desc())
    if state is not None:
        q = q.filter(ExecutionIntent.state == state)
    if authorization_id is not None:
        q = q.filter(ExecutionIntent.authorization_id == str(authorization_id))
    if workflow_run_id is not None:
        q = q.filter(ExecutionIntent.workflow_run_id == str(workflow_run_id))
    if mission_id is not None:
        q = q.filter(ExecutionIntent.mission_id == mission_id)
    return q.limit(limit).all()


def _latest_attempt(db: Session, intent_id: str, fencing_token: int) -> Optional[ExecutionAttempt]:
    return (
        db.query(ExecutionAttempt)
        .filter(
            ExecutionAttempt.intent_id == str(intent_id),
            ExecutionAttempt.fencing_token == int(fencing_token),
        )
        .order_by(ExecutionAttempt.started_at.desc(), ExecutionAttempt.attempt_no.desc())
        .first()
    )


# ---------------------------------------------------------------------------
# Atomic claim / lease / fencing
# ---------------------------------------------------------------------------

def _claim_locked(db: Session, intent: ExecutionIntent, worker_id: str,
                  lease_seconds: int, now: datetime) -> ExecutionIntent:
    if intent.state != "queued":
        raise ExecutionConflict(
            f"intent {intent.id} no está en estado queued (state={intent.state})"
        )
    if not worker_id or not str(worker_id).strip():
        raise ExecutionError("worker_id es obligatorio para reclamar un intent")
    intent.fencing_token = int(intent.fencing_token or 0) + 1
    intent.attempt_count = int(intent.attempt_count or 0) + 1
    intent.state = "claimed"
    intent.lease_owner = str(worker_id)[:120]
    intent.lease_expires_at = now + timedelta(seconds=int(lease_seconds))
    intent.claimed_at = now
    intent.updated_at = now
    attempt = ExecutionAttempt(
        intent_id=intent.id,
        attempt_no=intent.attempt_count,
        worker_id=intent.lease_owner,
        fencing_token=intent.fencing_token,
        state="claimed",
        provider_idempotency_key=intent.provider_idempotency_key,
        started_at=now,
    )
    db.add(attempt)
    _audit(
        db,
        event_type="execution_intent_claimed",
        actor={"id": intent.lease_owner, "username": intent.lease_owner, "role": "worker"},
        metadata={
            "intent_id": intent.id,
            "authorization_id": intent.authorization_id,
            "worker_id": intent.lease_owner,
            "fencing_token": intent.fencing_token,
            "attempt_no": intent.attempt_count,
            "lease_expires_at": _iso(intent.lease_expires_at),
            "provider_idempotency_key": intent.provider_idempotency_key,
        },
        correlation_id=intent.correlation_id,
    )
    db.commit()
    db.refresh(intent)
    return intent


def claim_intent(db: Session, intent_id: str, worker_id: str,
                 lease_seconds: int = DEFAULT_LEASE_SECONDS,
                 now: Optional[datetime] = None) -> ExecutionIntent:
    """Claim a specific queued intent (single winner; row lock)."""
    now = _now(now)
    with _proc_lock(db):
        intent = _lock_intent(db, intent_id)
        if intent is None:
            raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")
        return _claim_locked(db, intent, worker_id, lease_seconds, now)


def claim_next_intent(db: Session, worker_id: str,
                      lease_seconds: int = DEFAULT_LEASE_SECONDS,
                      now: Optional[datetime] = None,
                      exclude_intent_ids: Optional[list[str]] = None) -> Optional[ExecutionIntent]:
    """Atomically claim the oldest queued intent (SELECT ... FOR UPDATE SKIP LOCKED on PG)."""
    now = _now(now)
    with _proc_lock(db):
        q = db.query(ExecutionIntent).filter(ExecutionIntent.state == "queued")
        if exclude_intent_ids:
            q = q.filter(~ExecutionIntent.id.in_([str(x) for x in exclude_intent_ids]))
        q = q.order_by(ExecutionIntent.created_at.asc(), ExecutionIntent.id.asc())
        if _is_pg(db):
            q = q.with_for_update(skip_locked=True).populate_existing()
        intent = q.first()
        if intent is None:
            return None
        return _claim_locked(db, intent, worker_id, lease_seconds, now)


def mark_dispatching(db: Session, intent_id: str, worker_id: str, fencing_token: int,
                     now: Optional[datetime] = None) -> ExecutionIntent:
    """Conditional transition claimed -> dispatching (lease + fencing verified)."""
    now = _now(now)
    with _proc_lock(db):
        intent = _lock_intent(db, intent_id)
        if intent is None:
            raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")
        if (intent.lease_owner != str(worker_id)
                or int(intent.fencing_token) != int(fencing_token)):
            raise StaleFencingToken(
                "fencing token / lease owner no coincide: worker obsoleto"
            )
        if intent.state == "dispatching":
            raise ExecutionStateError("el intent ya está en dispatching")
        if intent.state != "claimed":
            raise ExecutionStateError(
                f"el intent no está en claimed (state={intent.state})"
            )
        if intent.lease_expires_at is not None and now > intent.lease_expires_at:
            raise StaleFencingToken("lease expirada: el worker no puede despachar")

        intent.state = "dispatching"
        intent.dispatch_started_at = now
        intent.attempt_count = int(intent.attempt_count or 0)
        intent.updated_at = now
        attempt = _latest_attempt(db, intent.id, int(fencing_token))
        if attempt is not None:
            attempt.state = "dispatching"
            attempt.dispatch_started_at = now

        # G3 compatibility + linkage: reflect dispatch attempt on the authorization.
        if intent.authorization_id:
            from app.models.action_authorization import ActionAuthorization

            auth = (
                db.query(ActionAuthorization)
                .filter(ActionAuthorization.id == intent.authorization_id)
                .first()
            )
            if auth is not None:
                auth.execution_state = "dispatched"
                auth.dispatch_attempted_at = now
                auth.lease_owner = intent.lease_owner
                auth.lease_expires_at = intent.lease_expires_at
                if intent.evidence_ref and not auth.evidence_ref:
                    auth.evidence_ref = intent.evidence_ref
                _audit(
                    db,
                    event_type="authorization_execution_attempted",
                    actor={"id": worker_id, "username": worker_id, "role": "worker"},
                    metadata={
                        "authorization_id": auth.id,
                        "execution_intent_id": intent.id,
                        "execution_state": "dispatched",
                        "payload_digest": auth.payload_digest,
                        "provider_idempotency_key": intent.provider_idempotency_key,
                        "tool_identity": auth.tool_identity,
                        "target_resource": auth.target_resource,
                        "workflow_run_id": auth.workflow_run_id,
                        "step_index": auth.step_index,
                        "worker_id": worker_id,
                        "fencing_token": int(fencing_token),
                    },
                    correlation_id=auth.correlation_id,
                )

        _audit(
            db,
            event_type="execution_intent_dispatching",
            actor={"id": worker_id, "username": worker_id, "role": "worker"},
            metadata={
                "intent_id": intent.id,
                "authorization_id": intent.authorization_id,
                "worker_id": worker_id,
                "fencing_token": int(fencing_token),
                "provider_idempotency_key": intent.provider_idempotency_key,
            },
            correlation_id=intent.correlation_id,
        )
        db.commit()
        db.refresh(intent)
        return intent


def heartbeat(db: Session, intent_id: str, worker_id: str, fencing_token: int,
              lease_seconds: int = DEFAULT_LEASE_SECONDS,
              now: Optional[datetime] = None) -> ExecutionIntent:
    """Conditional lease extension; stale/expired worker is rejected."""
    now = _now(now)
    with _proc_lock(db):
        intent = _lock_intent(db, intent_id)
        if intent is None:
            raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")
        if (intent.lease_owner != str(worker_id)
                or int(intent.fencing_token) != int(fencing_token)):
            raise StaleFencingToken("heartbeat rechazado: fencing token obsoleto")
        if intent.state not in ("claimed", "dispatching"):
            raise ExecutionStateError(
                f"heartbeat no permitido en estado {intent.state}"
            )
        if intent.lease_expires_at is not None and now > intent.lease_expires_at:
            raise StaleFencingToken("heartbeat rechazado: lease expirada")
        intent.lease_expires_at = now + timedelta(seconds=int(lease_seconds))
        intent.updated_at = now
        db.commit()
        db.refresh(intent)
        return intent


# ---------------------------------------------------------------------------
# Outcome recording + budget recovery
# ---------------------------------------------------------------------------

def _settle_budget_for_intent(db: Session, intent: ExecutionIntent,
                              actual_cost_usd: Optional[float] = None) -> Optional[dict]:
    """Apply the budget transition for the intent's authoritative state.

    Called AFTER the execution state transaction commits. Safe to re-run
    (settle/release/mark_uncertain are idempotent on the reservation).
    """
    if not intent.budget_reservation_id:
        return None
    from app.services import budget_service

    try:
        if intent.state in ("executed", "verified"):
            cost = actual_cost_usd
            if cost is None:
                cost = float((intent.outcome or {}).get("cost_usd") or 0.0)
            return budget_service.settle(
                db, intent.budget_reservation_id, float(cost or 0.0),
                attribution={
                    "execution_intent_id": intent.id,
                    "authorization_id": intent.authorization_id,
                    "workflow_run_id": intent.workflow_run_id,
                    "mission_run_id": str(intent.mission_run_id) if intent.mission_run_id else None,
                },
            )
        if intent.state == "failed_confirmed":
            try:
                return budget_service.release(
                    db, intent.budget_reservation_id,
                    note=f"execution intent {intent.id} failed_confirmed",
                )
            except budget_service.BudgetError:
                # Already released/unknown; never silently release an uncertain one.
                log.info("budget release for intent %s not applied", intent.id)
                return None
        if intent.state in ("uncertain", "reconciling"):
            return budget_service.mark_uncertain(
                db, intent.budget_reservation_id,
                reason=f"execution intent {intent.id} state={intent.state}",
            )
    except Exception:  # noqa: BLE001 — budget recovery must not lose execution state
        log.warning("budget transition for intent %s failed", intent.id, exc_info=True)
    return None


def resync_budget_for_intent(db: Session, intent_id: str) -> Optional[dict]:
    """Idempotently re-apply the budget transition for an existing intent (crash recovery)."""
    intent = get_intent(db, intent_id)
    if intent is None:
        raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")
    return _settle_budget_for_intent(db, intent)


def record_execution_outcome(
    db: Session,
    intent_id: str,
    worker_id: str,
    fencing_token: int,
    *,
    state: str,
    result_payload: Any = None,
    error: Optional[str] = None,
    outcome: Optional[dict] = None,
    actual_cost_usd: Optional[float] = None,
    now: Optional[datetime] = None,
) -> ExecutionIntent:
    """Record the authoritative outcome for an intent (conditional on fencing token).

    Allowed target states: executed | failed_confirmed | uncertain.
    A stale worker (old fencing token / different owner) cannot overwrite state.
    """
    if state not in ("executed", "failed_confirmed", "uncertain"):
        raise ExecutionStateError(f"estado de outcome inválido: {state}")
    now = _now(now)

    with _proc_lock(db):
        intent = _lock_intent(db, intent_id)
        if intent is None:
            raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")

        if (intent.lease_owner != str(worker_id)
                or int(intent.fencing_token) != int(fencing_token)):
            # Stale worker cannot overwrite newer execution state.
            raise StaleFencingToken(
                "outcome rechazado: fencing token / lease owner obsoleto"
            )

        # Idempotent duplicate outcome for the same worker/token.
        if intent.state in EXECUTION_TERMINAL_STATES or intent.state in EXECUTION_UNCERTAIN_STATES:
            if intent.state == state and intent.completed_at is not None:
                db.commit()
                return intent
            raise ExecutionStateError(
                f"el intent ya tiene un estado final ({intent.state}); no se sobrescribe"
            )

        if intent.state == "dispatching":
            pass
        elif intent.state == "claimed" and state == "failed_confirmed":
            pass  # confirmed pre-dispatch failure
        else:
            raise ExecutionStateError(
                f"outcome no permitido desde estado {intent.state} (target={state})"
            )

        previous = intent.state
        intent.state = state
        intent.completed_at = now
        intent.updated_at = now
        intent.lease_expires_at = None
        if state == "executed":
            intent.result_payload = result_payload
            intent.error = None
        elif state == "failed_confirmed":
            intent.error = (str(error) if error else None)
        else:  # uncertain
            intent.error = (str(error) if error else None)

        out = dict(outcome or {})
        if state == "executed":
            out.setdefault("status", "completed")
        elif state == "failed_confirmed":
            out.setdefault("status", "failed")
        else:
            out.setdefault("status", "uncertain")
        if actual_cost_usd is not None:
            out["cost_usd"] = float(actual_cost_usd)
        intent.outcome = out

        attempt = _latest_attempt(db, intent.id, int(fencing_token))
        if attempt is not None:
            attempt.state = state
            attempt.ended_at = now
            attempt.error = intent.error
            attempt.outcome = out

        # Authorization execution state best effort, preserved inside the same tx.
        if intent.authorization_id:
            from app.models.action_authorization import ActionAuthorization

            auth = (
                db.query(ActionAuthorization)
                .filter(ActionAuthorization.id == intent.authorization_id)
                .first()
            )
            if auth is not None:
                known = state in ("executed", "failed_confirmed")
                auth.execution_state = "outcome_known" if known else "outcome_unknown"
                auth.dispatch_outcome = out
                _audit(
                    db,
                    event_type="authorization_execution_outcome",
                    actor={"id": worker_id, "username": worker_id, "role": "worker"},
                    metadata={
                        "authorization_id": auth.id,
                        "execution_intent_id": intent.id,
                        "previous_execution_state": "dispatched",
                        "execution_state": auth.execution_state,
                        "known": known,
                        "payload_digest": auth.payload_digest,
                        "state": state,
                    },
                    correlation_id=auth.correlation_id,
                )

        _audit(
            db,
            event_type="execution_intent_outcome",
            actor={"id": worker_id, "username": worker_id, "role": "worker"},
            metadata={
                "intent_id": intent.id,
                "authorization_id": intent.authorization_id,
                "previous_state": previous,
                "resulting_state": state,
                "worker_id": worker_id,
                "fencing_token": int(fencing_token),
                "error": intent.error,
                "provider_idempotency_key": intent.provider_idempotency_key,
            },
            correlation_id=intent.correlation_id,
        )
        db.commit()
        db.refresh(intent)

    # Budget transition AFTER the authoritative state commit (idempotent).
    _settle_budget_for_intent(db, intent, actual_cost_usd=actual_cost_usd)
    db.refresh(intent)
    return intent


# ---------------------------------------------------------------------------
# Crash / lease recovery
# ---------------------------------------------------------------------------

def recover_expired_intents(db: Session, *, now: Optional[datetime] = None,
                            limit: int = 100) -> dict:
    """Recover intents whose worker lease expired.

    - claimed (dispatch never started) -> queued (safe requeue, fencing stays monotonic)
    - dispatching (external outcome unknown) -> reconciling (NEVER auto-redispatched)
    """
    now = _now(now)
    requeued: list[str] = []
    reconciling: list[str] = []

    with _proc_lock(db):
        q = (
            db.query(ExecutionIntent)
            .filter(
                ExecutionIntent.state.in_(EXECUTION_IN_FLIGHT_STATES),
                ExecutionIntent.lease_expires_at.isnot(None),
                ExecutionIntent.lease_expires_at < now,
            )
            .order_by(ExecutionIntent.created_at.asc())
            .limit(limit)
        )
        if _is_pg(db):
            q = q.with_for_update(skip_locked=True).populate_existing()
        expired = q.all()
        for intent in expired:
            previous = intent.state
            attempt = _latest_attempt(db, intent.id, int(intent.fencing_token or 0))
            intent.updated_at = now
            intent.lease_expires_at = None
            if previous == "claimed":
                # Crash after claim but before dispatch: no external call started.
                intent.state = "queued"
                intent.lease_owner = None
                if attempt is not None:
                    attempt.state = "abandoned"
                    attempt.ended_at = now
                    attempt.error = "lease_expired_before_dispatch"
                _audit(
                    db,
                    event_type="execution_intent_lease_expired_requeued",
                    actor=None,
                    metadata={
                        "intent_id": intent.id,
                        "authorization_id": intent.authorization_id,
                        "previous_state": previous,
                        "resulting_state": "queued",
                        "fencing_token": intent.fencing_token,
                        "attempt_no": intent.attempt_count,
                    },
                    correlation_id=intent.correlation_id,
                )
                requeued.append(intent.id)
            else:  # dispatching -> unknown external outcome; require reconciliation
                intent.state = "reconciling"
                if attempt is not None:
                    attempt.state = "abandoned_unknown"
                    attempt.ended_at = now
                    attempt.error = "lease_expired_during_dispatch"
                    attempt.outcome = {"status": "unknown"}
                if intent.authorization_id:
                    from app.models.action_authorization import ActionAuthorization

                    auth = (
                        db.query(ActionAuthorization)
                        .filter(ActionAuthorization.id == intent.authorization_id)
                        .first()
                    )
                    if auth is not None:
                        auth.execution_state = "outcome_unknown"
                _audit(
                    db,
                    event_type="execution_intent_lease_expired_reconciling",
                    actor=None,
                    metadata={
                        "intent_id": intent.id,
                        "authorization_id": intent.authorization_id,
                        "previous_state": previous,
                        "resulting_state": "reconciling",
                        "fencing_token": intent.fencing_token,
                        "attempt_no": intent.attempt_count,
                        "note": "not auto-redispatched; requires provider reconciliation "
                                "or authorized human intervention",
                    },
                    correlation_id=intent.correlation_id,
                )
                reconciling.append(intent.id)
        if requeued or reconciling:
            db.commit()

    # Budget: uncertain/reconciling keeps the financial commitment.
    for intent in list_intents(db, limit=limit):
        if intent.id in reconciling:
            _settle_budget_for_intent(db, intent)

    return {"requeued": requeued, "reconciling": reconciling}


def authorize_recovery_retry(db: Session, intent_id: str, *, actor: Any,
                             reason: Optional[str] = None,
                             now: Optional[datetime] = None) -> ExecutionIntent:
    """Explicit authorized retry for a reconciling/uncertain intent.

    Only allowed when the provider capability permits idempotent redispatch
    (native idempotency or safe read-only retry), preserving the SAME
    provider_idempotency_key. Non-idempotent / unknown providers are refused:
    the uncertainty must be reconciled instead.
    """
    from app.services import authorization_service

    actor_norm = _require_approver_actor(db, actor, "authorize_recovery_retry")
    now = _now(now)

    with _proc_lock(db):
        intent = _lock_intent(db, intent_id)
        if intent is None:
            raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")
        if intent.state not in EXECUTION_UNCERTAIN_STATES:
            raise ExecutionStateError(
                f"recovery retry solo aplica a estados inciertos (state={intent.state})"
            )
        capability = intent.provider_capability or provider_capabilities.capability_for(
            intent.tool_identity, intent.action_type
        )
        if not provider_capabilities.permits_idempotent_redispatch(capability):
            raise ExecutionError(
                f"provider capability '{capability}' no permite reintento automático; "
                "requiere reconciliación por un operador autorizado"
            )
        previous = intent.state
        intent.state = "queued"
        intent.lease_owner = None
        intent.lease_expires_at = None
        intent.completed_at = None
        intent.updated_at = now
        # provider_idempotency_key is preserved unchanged (same external operation).
        _audit(
            db,
            event_type="execution_intent_recovery_requeued",
            actor=actor_norm,
            metadata={
                "intent_id": intent.id,
                "authorization_id": intent.authorization_id,
                "previous_state": previous,
                "resulting_state": "queued",
                "provider_capability": capability,
                "provider_idempotency_key": intent.provider_idempotency_key,
                "reason": reason,
                "actor": actor_norm,
            },
            correlation_id=intent.correlation_id,
        )
        db.commit()
        db.refresh(intent)
        return intent


def reconcile_execution(
    db: Session,
    intent_id: str,
    *,
    actor: Any,
    resolution: str,
    actual_cost_usd: Optional[float] = None,
    evidence: Optional[dict] = None,
    reason: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ExecutionIntent:
    """Authorized manual reconciliation of an uncertain/reconciling intent.

    resolution: 'verified' (provider confirms execution happened) or
    'failed_confirmed' (provider confirms no side effect / failed).
    Requires approver authority; audit evidence is persisted.
    """
    from app.services import authorization_service

    actor_norm = _require_approver_actor(db, actor, "reconcile_execution")
    if resolution not in ("verified", "failed_confirmed"):
        raise ExecutionStateError("resolution debe ser 'verified' o 'failed_confirmed'")
    now = _now(now)

    with _proc_lock(db):
        intent = _lock_intent(db, intent_id)
        if intent is None:
            raise ExecutionNotFound(f"ExecutionIntent no encontrado: {intent_id}")
        if intent.state not in EXECUTION_UNCERTAIN_STATES:
            raise ExecutionStateError(
                f"reconciliación solo aplica a estados inciertos (state={intent.state})"
            )
        previous = intent.state
        target_state = "verified" if resolution == "verified" else "failed_confirmed"
        intent.state = target_state
        intent.verification_state = target_state
        intent.verification = {
            "verified_by": actor_norm,
            "verified_at": _iso(now),
            "resolution": resolution,
            "evidence": evidence or {},
            "reason": reason,
        }
        intent.completed_at = now
        intent.updated_at = now
        intent.lease_owner = None
        intent.lease_expires_at = None
        out = dict(intent.outcome or {})
        out["reconciled"] = True
        out["resolution"] = resolution
        if actual_cost_usd is not None:
            out["cost_usd"] = float(actual_cost_usd)
        if resolution == "verified":
            out.setdefault("status", "completed")
        else:
            out["status"] = "failed"
        intent.outcome = out
        if resolution == "failed_confirmed" and reason:
            intent.error = reason[:500] if not intent.error else intent.error

        if intent.authorization_id:
            from app.models.action_authorization import ActionAuthorization

            auth = (
                db.query(ActionAuthorization)
                .filter(ActionAuthorization.id == intent.authorization_id)
                .first()
            )
            if auth is not None:
                auth.execution_state = "outcome_known"
                auth.dispatch_outcome = out

        attempt = _latest_attempt(db, intent.id, int(intent.fencing_token or 0))
        if attempt is not None and attempt.state in ("abandoned_unknown", "dispatching"):
            attempt.state = target_state
            attempt.ended_at = now
            attempt.outcome = out

        _audit(
            db,
            event_type="execution_reconciled",
            actor=actor_norm,
            metadata={
                "intent_id": intent.id,
                "authorization_id": intent.authorization_id,
                "previous_state": previous,
                "resulting_state": target_state,
                "resolution": resolution,
                "reason": reason,
                "evidence": evidence or {},
                "provider_idempotency_key": intent.provider_idempotency_key,
                "actor": actor_norm,
            },
            correlation_id=intent.correlation_id,
        )
        db.commit()
        db.refresh(intent)

    # Budget: verified -> settle; failed_confirmed -> release (explicit operator decision).
    if resolution == "verified":
        _settle_budget_for_intent(db, intent, actual_cost_usd=actual_cost_usd)
    else:
        if intent.budget_reservation_id:
            from app.services import budget_service

            try:
                budget_service.release(
                    db, intent.budget_reservation_id,
                    note=f"reconciled failed_confirmed by {actor_norm.get('username')}",
                    allow_uncertain=True,
                )
            except Exception:  # noqa: BLE001
                log.warning("release after reconciliation failed", exc_info=True)
    db.refresh(intent)
    return intent


# ---------------------------------------------------------------------------
# Reservation reaper
# ---------------------------------------------------------------------------

def reaper_release_idle_reservations(
    db: Session,
    *,
    ttl_seconds: int = DEFAULT_RESERVATION_IDLE_TTL_SECONDS,
    now: Optional[datetime] = None,
    limit: int = 100,
) -> dict:
    """Release idle `reserved` reservations with no execution intent/gate link.

    NEVER releases `uncertain` reservations (regardless of age) and never
    releases reservations referenced by an execution intent (any state) or by a
    pending ActionAuthorization (waiting_approval / approved).
    """
    from app.models.action_authorization import ActionAuthorization
    from app.models.budget import BudgetReservation
    from app.services import budget_service

    now = _now(now)
    cutoff = now - timedelta(seconds=int(ttl_seconds))
    released: list[str] = []
    skipped: list[dict] = []

    with _proc_lock(db):
        rows = (
            db.query(BudgetReservation)
            .filter(
                BudgetReservation.status == "reserved",
                BudgetReservation.created_at < cutoff,
            )
            .order_by(BudgetReservation.created_at.asc())
            .limit(limit)
            .all()
        )
        for r in rows:
            rid = str(r.id)
            linked_intent = (
                db.query(ExecutionIntent.id)
                .filter(ExecutionIntent.budget_reservation_id == rid)
                .first()
            )
            if linked_intent is not None:
                skipped.append({"reservation_id": rid, "reason": "execution_intent"})
                continue
            linked_authz = (
                db.query(ActionAuthorization.id)
                .filter(
                    ActionAuthorization.budget_reservation_id == rid,
                    ActionAuthorization.status.in_(("waiting_approval", "approved")),
                )
                .first()
            )
            if linked_authz is not None:
                skipped.append({"reservation_id": rid, "reason": "pending_authorization"})
                continue
            try:
                budget_service.release(
                    db, rid,
                    note=f"reaper: idle reserved > {ttl_seconds}s without execution intent",
                )
                _audit(
                    db, event_type="budget_reservation_expired",
                    actor=None,
                    metadata={"reservation_id": rid, "ttl_seconds": int(ttl_seconds),
                              "scope_key": r.scope_key},
                    correlation_id=f"reaper:{rid[:8]}",
                    commit=True,
                )
                released.append(rid)
            except Exception as exc:  # noqa: BLE001
                skipped.append({"reservation_id": rid, "reason": str(exc)[:120]})

    return {"released": released, "skipped": skipped}


# ---------------------------------------------------------------------------
# Direct (policy-authorized) execution boundary
# ---------------------------------------------------------------------------

def _direct_policy_mode(db: Session) -> str:
    try:
        from app.models.setting import Setting

        row = db.query(Setting).filter(Setting.key == DIRECT_POLICY_SETTING).first()
        if row is not None and str(row.value or "").strip():
            return str(row.value).strip().lower()
    except Exception:  # noqa: BLE001
        pass
    return "governed"


def run_direct_action(
    db: Session,
    *,
    actor: Any,
    descriptor: dict,
    dispatch_fn: Callable[[ExecutionIntent], dict],
    budget_reservation_id: Optional[str] = None,
    spending_ceiling_usd: Optional[float] = 0.0,
    action_type: Optional[str] = None,
    tool_identity: Optional[str] = None,
    target_resource: Optional[str] = None,
    correlation_id: Optional[str] = None,
    evidence_ref: Optional[str] = None,
    worker_id: Optional[str] = None,
) -> dict:
    """Governed direct execution: policy-authorized ActionAuthorization -> consume
    (with durable intent) -> claim/fence -> dispatch -> record outcome.

    ``dispatch_fn(intent)`` must return a dict:
      {"ok": bool, "result": <payload>, "error": str|None,
       "cost_usd": float|None, "confirmed_failure": bool, "outcome": dict}
    (or raise an exception, treated as uncertain).

    Returns {"intent": ExecutionIntent, "snapshot": dict, "result": dict}.
    """
    from app.services import authorization_service, budget_service

    if _direct_policy_mode(db) == "blocked":
        raise authorization_service.AuthorizationError(
            "direct execution blocked by governance policy "
            f"({DIRECT_POLICY_SETTING}=blocked); use a governed workflow gate"
        )

    a_type = action_type or descriptor.get("action_type")
    tool = tool_identity or descriptor.get("tool_identity")
    target = target_resource or descriptor.get("target_resource")
    authz = authorization_service.authorize_direct_action(
        db,
        action_payload=descriptor,
        actor=actor,
        action_type=a_type,
        tool_identity=tool,
        target_resource=target,
        budget_reservation_id=budget_reservation_id,
        spending_ceiling_usd=spending_ceiling_usd,
        correlation_id=correlation_id or f"direct:{uuid.uuid4().hex[:12]}",
    )
    snapshot = authorization_service.consume_authorization(
        db, authz.id, actor=actor, dispatch_payload=descriptor,
        action_type=a_type, tool_identity=tool, target_resource=target,
        evidence_ref=evidence_ref,
    )
    intent_id = snapshot["execution_intent_id"]
    worker = worker_id or f"direct:{uuid.uuid4().hex[:10]}"
    intent = claim_intent(db, intent_id, worker)
    token = intent.fencing_token
    intent = mark_dispatching(db, intent_id, worker, token)

    result: dict
    try:
        result = dispatch_fn(intent) or {}
    except Exception as exc:  # noqa: BLE001 — treat as unknown external outcome
        ambiguous = budget_service.is_ambiguous_error(exc)
        result = {"ok": False, "error": str(exc)[:500],
                  "confirmed_failure": not ambiguous}
    finished = finish_direct_action(db, intent, worker, token, result)
    finished["snapshot"] = snapshot
    finished["dispatch_result"] = result
    return finished


def begin_direct_action(
    db: Session,
    *,
    actor: Any,
    descriptor: dict,
    budget_reservation_id: Optional[str] = None,
    spending_ceiling_usd: Optional[float] = 0.0,
    action_type: Optional[str] = None,
    tool_identity: Optional[str] = None,
    target_resource: Optional[str] = None,
    correlation_id: Optional[str] = None,
    evidence_ref: Optional[str] = None,
    worker_id: Optional[str] = None,
) -> dict:
    """Two-stage variant of run_direct_action for routers with their own dispatch."""
    from app.services import authorization_service

    if _direct_policy_mode(db) == "blocked":
        raise authorization_service.AuthorizationError(
            "direct execution blocked by governance policy "
            f"({DIRECT_POLICY_SETTING}=blocked); use a governed workflow gate"
        )
    a_type = action_type or descriptor.get("action_type")
    tool = tool_identity or descriptor.get("tool_identity")
    target = target_resource or descriptor.get("target_resource")
    authz = authorization_service.authorize_direct_action(
        db,
        action_payload=descriptor,
        actor=actor,
        action_type=a_type,
        tool_identity=tool,
        target_resource=target,
        budget_reservation_id=budget_reservation_id,
        spending_ceiling_usd=spending_ceiling_usd,
        correlation_id=correlation_id or f"direct:{uuid.uuid4().hex[:12]}",
    )
    snapshot = authorization_service.consume_authorization(
        db, authz.id, actor=actor, dispatch_payload=descriptor,
        action_type=a_type, tool_identity=tool, target_resource=target,
        evidence_ref=evidence_ref,
    )
    intent_id = snapshot["execution_intent_id"]
    worker = worker_id or f"direct:{uuid.uuid4().hex[:10]}"
    intent = claim_intent(db, intent_id, worker)
    token = intent.fencing_token
    intent = mark_dispatching(db, intent_id, worker, token)
    return {
        "authorization_id": authz.id,
        "intent": intent,
        "snapshot": snapshot,
        "worker_id": worker,
        "fencing_token": token,
    }


def finish_direct_action(
    db: Session,
    intent: ExecutionIntent,
    worker_id: str,
    fencing_token: int,
    result: dict,
) -> dict:
    """Map a dispatch result dict to the intent outcome state."""
    ok = bool(result.get("ok"))
    if ok:
        state = "executed"
    elif result.get("confirmed_failure"):
        state = "failed_confirmed"
    else:
        state = "uncertain"
    recorded = record_execution_outcome(
        db,
        intent.id,
        worker_id,
        fencing_token,
        state=state,
        result_payload=result.get("result"),
        error=result.get("error"),
        outcome=result.get("outcome") or {"status": "completed" if ok else "failed"},
        actual_cost_usd=result.get("cost_usd"),
    )
    return {"intent": recorded, "snapshot": None, "worker_id": worker_id,
            "fencing_token": fencing_token}
