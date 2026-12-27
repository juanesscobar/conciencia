"""G3 Authorization Service - lifecycle + atomic consumption + audit.

Central service for ActionAuthorization:

- propose_authorization(): bind a canonical action descriptor (RFC 8785 digest)
  to mission/workflow context, requesting actor, policy snapshot and budget
  reservation / spending ceiling.
- approve_authorization() / reject_authorization(): authenticated approver with
  approver role, idempotency bound to (actor, operation, payload digest),
  expiry check, single-winner row lock, AuditEvent in the same transaction.
- revoke_authorization() / expire_authorization(): explicit terminal states.
- consume_authorization(): re-verify state, expiration, actor/authority,
  digest of the ACTUAL dispatch payload, tool identity, target and applicable
  budget reservation, then atomically mark CONSUMED (single winner).
- record_dispatch_attempt() / record_dispatch_outcome(): execution state kept
  distinct from authorization state (APPROVED != EXECUTED, CONSUMED != VERIFIED).

PostgreSQL: row-level SELECT ... FOR UPDATE inside a short transaction; the
lock is released before any external provider call. SQLite/dev falls back to a
process lock (documented as non-production).
"""

from __future__ import annotations

import copy
import hashlib
import threading
import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.action_authorization import (
    AUTHORIZATION_SCHEMA_VERSION,
    AUTHORIZATION_TERMINAL_STATUSES,
    ActionAuthorization,
)
from app.services import canonical_json

# Same approver roles used by G1 (existing User.role values).
APPROVER_ROLES = frozenset({"admin", "owner", "ceo"})

DEFAULT_TTL_SECONDS = 3600
TTL_SETTING_KEY = "approval.authorization_ttl_seconds"
POLICY_VERSION_DEFAULT = "g3-default-v1"


class AuthorizationError(RuntimeError):
    """Base error for the authorization boundary."""


class AuthorizationNotFound(AuthorizationError):
    pass


class AuthorizationStateError(AuthorizationError):
    """Invalid lifecycle transition / state."""


class AuthorizationExpired(AuthorizationStateError):
    pass


class AuthorizationRevoked(AuthorizationStateError):
    pass


class AuthorizationRejected(AuthorizationStateError):
    pass


class AuthorizationConsumed(AuthorizationStateError):
    """Replay of an already consumed authorization."""


class AuthorizationMismatch(AuthorizationError):
    """Digest / target / tool identity / payload binding mismatch."""


class AuthorizationAuthorityError(AuthorizationError):
    """Actor identity missing or actor lacks the required authority."""


class AuthorizationBudgetError(AuthorizationError):
    """Applicable budget reservation missing or invalid."""


_TRANSITIONS = {
    "proposed": {"waiting_approval", "approved", "rejected", "revoked", "expired"},
    "waiting_approval": {"approved", "rejected", "revoked", "expired"},
    "approved": {"consumed", "revoked", "expired"},
    "consumed": set(),
    "rejected": set(),
    "revoked": set(),
    "expired": set(),
}

# SQLite/dev fallback serialization (non-authoritative on PostgreSQL).
_LOCK = threading.RLock()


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


def _corr(value: Optional[str], auth_id: Optional[str] = None) -> str:
    return (str(value) if value else f"authz:{auth_id or uuid.uuid4().hex[:12]}")[:50]


def _normalize_actor(actor: Any) -> Optional[dict]:
    from app.services.approval_service import normalize_actor

    return normalize_actor(actor)


def _actor_label(actor_norm: Optional[dict]) -> str:
    if not actor_norm:
        return "system"
    return actor_norm.get("username") or actor_norm.get("id") or "unknown"


def _audit(db: Session, *, event_type: str, actor: Optional[dict], metadata: dict,
           correlation_id: Optional[str], commit: bool = False):
    """Write an AuditEvent in the caller's transaction (no swallowing)."""
    from app.models.audit import audit

    return audit(
        db,
        event_type=event_type,
        actor=_actor_label(actor),
        actor_type="user" if actor else "system",
        metadata=metadata,
        correlation_id=_corr(correlation_id),
        commit=commit,
    )


def _ttl_seconds(db: Session) -> int:
    try:
        from app.models.setting import Setting

        row = db.query(Setting).filter(Setting.key == TTL_SETTING_KEY).first()
        if row is not None and str(row.value or "").strip():
            value = int(str(row.value).strip())
            if value > 0:
                return value
    except Exception:  # noqa: BLE001 — setting optional
        pass
    return DEFAULT_TTL_SECONDS


def _lock_row(db: Session, auth_id: str) -> Optional[ActionAuthorization]:
    q = db.query(ActionAuthorization).filter(ActionAuthorization.id == str(auth_id))
    if _is_pg(db):
        q = q.with_for_update().populate_existing()
    return q.first()


def get_authorization(db: Session, auth_id: str) -> Optional[ActionAuthorization]:
    return db.query(ActionAuthorization).filter(ActionAuthorization.id == str(auth_id)).first()


def _check_transition(current: str, target: str) -> None:
    if target not in _TRANSITIONS.get(current, set()):
        raise AuthorizationStateError(
            f"transición de autorización inválida: {current} -> {target}"
        )


def _is_expired(row: ActionAuthorization, now: datetime) -> bool:
    return bool(row.expires_at is not None and now >= row.expires_at)


def _mark_expired(db: Session, row: ActionAuthorization, *, actor: Optional[dict],
                  now: datetime, correlation_id: Optional[str]) -> None:
    _check_transition(row.status, "expired")
    previous = row.status
    row.status = "expired"
    row.expired_at = now
    row.updated_at = now
    _audit(
        db,
        event_type="authorization_expired",
        actor=actor,
        metadata={
            "authorization_id": row.id,
            "previous_state": previous,
            "resulting_state": "expired",
            "payload_digest": row.payload_digest,
            "expires_at": _iso(row.expires_at),
        },
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(row)


def _require_approver_actor(db: Session, actor: Any, action: str,
                            authorization_id: Optional[str] = None,
                            correlation_id: Optional[str] = None) -> dict:
    """Fail-closed authority check with an audited authority-validation failure."""
    norm = _normalize_actor(actor)
    if not norm or norm.get("role") not in APPROVER_ROLES:
        try:
            _audit(
                db,
                event_type="authorization_authority_failed",
                actor=norm,
                metadata={
                    "authorization_id": authorization_id,
                    "attempted_action": action,
                    "actor": norm,
                    "reason": "missing_actor" if not norm else "insufficient_role",
                    "required_roles": sorted(APPROVER_ROLES),
                },
                correlation_id=correlation_id,
            )
            db.commit()
        except Exception:  # noqa: BLE001 — audit best effort on the failure path
            db.rollback()
        raise AuthorizationAuthorityError(
            f"Actor con autoridad requerida es obligatorio para {action}"
            + ("" if norm else " (actor ausente)")
            + (f" (rol={norm.get('role') or 'desconocido'})" if norm else "")
        )
    return norm


def build_action_descriptor(
    *,
    action_type: str,
    tool_identity: str,
    target_resource: str,
    parameters: dict,
    workflow_id: Optional[str] = None,
    step_index: Optional[int] = None,
) -> dict:
    """Canonical action descriptor bound to an authorization.

    Field order is irrelevant (canonicalization sorts keys) but the descriptor
    must be deterministic for the same action.
    """
    return {
        "schema_version": AUTHORIZATION_SCHEMA_VERSION,
        "action_type": str(action_type),
        "tool_identity": str(tool_identity),
        "target_resource": str(target_resource),
        "workflow_id": str(workflow_id) if workflow_id is not None else None,
        "step_index": int(step_index) if step_index is not None else None,
        "parameters": parameters,
    }


def canonical_action(digest_input: Any) -> tuple[str, str]:
    """Return (canonical_json_text, sha256_hex) for a descriptor, strict."""
    canonical = canonical_json.canonicalize(digest_input)
    return canonical, canonical_json.digest_text(canonical)


# ---------------------------------------------------------------------------
# Proposal
# ---------------------------------------------------------------------------

def propose_authorization(
    db: Session,
    *,
    action_payload: dict,
    requesting_actor: Any,
    action_type: Optional[str] = None,
    tool_identity: Optional[str] = None,
    target_resource: Optional[str] = None,
    mission_id: Any = None,
    mission_run_id: Any = None,
    workflow_id: Optional[str] = None,
    workflow_run_id: Optional[str] = None,
    step_index: Optional[int] = None,
    budget_reservation_id: Optional[str] = None,
    spending_ceiling_usd: Optional[float] = None,
    policy_version: Optional[str] = None,
    policy_snapshot: Optional[dict] = None,
    expires_at: Optional[datetime] = None,
    ttl_seconds: Optional[int] = None,
    status: str = "waiting_approval",
    correlation_id: Optional[str] = None,
) -> ActionAuthorization:
    """Create an ActionAuthorization bound to a canonical action descriptor.

    ``action_payload`` should be created with ``build_action_descriptor``.
    Default state is WAITING_APPROVAL (an approval gate). Fail-closed: the
    descriptor must canonicalize under RFC 8785 and contain action_type, tool
    identity and target resource as explicit top-level fields.
    """
    if status not in ("proposed", "waiting_approval"):
        raise AuthorizationStateError("una autorización nueva solo puede estar proposed o waiting_approval")
    if not isinstance(action_payload, dict):
        raise AuthorizationError("action_payload debe ser un objeto")

    a_type = action_type or action_payload.get("action_type")
    tool = tool_identity or action_payload.get("tool_identity")
    target = target_resource or action_payload.get("target_resource")
    if not a_type or not tool or not target:
        raise AuthorizationError("action_type, tool_identity y target_resource son obligatorios")

    actor_norm = _normalize_actor(requesting_actor)
    if not actor_norm:
        raise AuthorizationAuthorityError("requesting actor es obligatorio para proponer una autorización")

    try:
        canonical, digest = canonical_action(action_payload)
    except canonical_json.CanonicalizationError as exc:
        raise AuthorizationError(f"action_payload no canonicalizable: {exc}") from exc

    now = _now()
    expiry = expires_at or now + timedelta(seconds=int(ttl_seconds or _ttl_seconds(db)))

    def _as_uuid_opt(value):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        try:
            return uuid.UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            raise AuthorizationError(f"ID inválido: {value!r}")

    mission_uuid = _as_uuid_opt(mission_id)
    mission_run_uuid = _as_uuid_opt(mission_run_id)

    # Duplicate waiting authorization for the same workflow gate/step -> reuse
    # the existing record (deterministic re-proposal, avoids duplicate gates).
    if workflow_run_id is not None and step_index is not None:
        existing = (
            db.query(ActionAuthorization)
            .filter(
                ActionAuthorization.workflow_run_id == str(workflow_run_id),
                ActionAuthorization.step_index == int(step_index),
                ActionAuthorization.status.in_(("proposed", "waiting_approval")),
            )
            .first()
        )
        if existing is not None:
            if existing.payload_digest != digest:
                raise AuthorizationMismatch(
                    "ya existe una autorización pendiente con payload distinto para este step"
                )
            return existing

    row = ActionAuthorization(
        schema_version=AUTHORIZATION_SCHEMA_VERSION,
        status=status,
        action_type=str(a_type),
        tool_identity=str(tool),
        target_resource=str(target),
        action_payload=copy.deepcopy(action_payload),
        canonical_payload=canonical,
        payload_digest=digest,
        mission_id=mission_uuid,
        mission_run_id=mission_run_uuid,
        workflow_id=str(workflow_id) if workflow_id is not None else None,
        workflow_run_id=str(workflow_run_id) if workflow_run_id is not None else None,
        step_index=int(step_index) if step_index is not None else None,
        requesting_actor_id=actor_norm.get("id"),
        requesting_actor_username=actor_norm.get("username"),
        budget_reservation_id=str(budget_reservation_id) if budget_reservation_id else None,
        spending_ceiling_micros=(
            int(round(spending_ceiling_usd * 1_000_000))
            if spending_ceiling_usd is not None else None
        ),
        policy_version=policy_version or POLICY_VERSION_DEFAULT,
        policy_snapshot=policy_snapshot or {},
        created_at=now,
        proposed_at=now,
        expires_at=expiry,
        correlation_id=_corr(correlation_id),
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        event_type="authorization_proposed",
        actor=actor_norm,
        metadata={
            "authorization_id": row.id,
            "status": row.status,
            "action_type": row.action_type,
            "tool_identity": row.tool_identity,
            "target_resource": row.target_resource,
            "payload_digest": row.payload_digest,
            "mission_id": str(mission_uuid) if mission_uuid else None,
            "mission_run_id": str(mission_run_uuid) if mission_run_uuid else None,
            "workflow_id": row.workflow_id,
            "workflow_run_id": row.workflow_run_id,
            "step_index": row.step_index,
            "budget_reservation_id": row.budget_reservation_id,
            "spending_ceiling_micros": row.spending_ceiling_micros,
            "policy_version": row.policy_version,
            "expires_at": _iso(row.expires_at),
        },
        correlation_id=correlation_id or row.id,
    )
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------------------------
# Direct (policy-authorized) action - G4
# ---------------------------------------------------------------------------

def authorize_direct_action(
    db: Session,
    *,
    action_payload: dict,
    actor: Any,
    action_type: Optional[str] = None,
    tool_identity: Optional[str] = None,
    target_resource: Optional[str] = None,
    budget_reservation_id: Optional[str] = None,
    spending_ceiling_usd: Optional[float] = 0.0,
    policy_snapshot: Optional[dict] = None,
    correlation_id: Optional[str] = None,
    mission_id=None,
    mission_run_id=None,
    workflow_id: Optional[str] = None,
    workflow_run_id: Optional[str] = None,
    step_index: Optional[int] = None,
    now: Optional[datetime] = None,
) -> ActionAuthorization:
    """Policy-authorized direct action (no human gate) for governed direct APIs.

    Creates an ActionAuthorization already in ``approved`` state under an explicit
    policy snapshot (``mode=policy_authorized``). The approving authority is the
    policy, NOT a human approver: this is audited distinctly and must not be
    presented as human approval. The authenticated actor is required and is
    recorded as the requesting actor (and consumer). The G3 execution-boundary
    checks (digest, target, tool identity, budget/ceiling, single-use consume)
    still apply unchanged.
    """
    from datetime import datetime as _dt

    now = now or _dt.utcnow()
    actor_norm = _normalize_actor(actor)
    if not actor_norm:
        raise AuthorizationAuthorityError(
            "actor autenticado es obligatorio para una autorización directa"
        )
    if not isinstance(action_payload, dict):
        raise AuthorizationError("action_payload debe ser un objeto")
    a_type = action_type or action_payload.get("action_type")
    tool = tool_identity or action_payload.get("tool_identity")
    target = target_resource or action_payload.get("target_resource")
    if not a_type or not tool or not target:
        raise AuthorizationError("action_type, tool_identity y target_resource son obligatorios")
    try:
        canonical, digest = canonical_action(action_payload)
    except canonical_json.CanonicalizationError as exc:
        raise AuthorizationError(f"action_payload no canonicalizable: {exc}") from exc

    def _as_uuid_opt(value):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        try:
            return uuid.UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            raise AuthorizationError(f"ID inválido: {value!r}")

    mission_uuid = _as_uuid_opt(mission_id)
    mission_run_uuid = _as_uuid_opt(mission_run_id)
    policy_version = POLICY_VERSION_DEFAULT + "+direct"
    snapshot = dict(policy_snapshot or {})
    snapshot.setdefault("source", "direct_api")
    snapshot.setdefault("mode", "policy_authorized")
    snapshot.setdefault("require_human_approval", False)
    snapshot.setdefault("policy_version", policy_version)

    row = ActionAuthorization(
        schema_version=AUTHORIZATION_SCHEMA_VERSION,
        status="approved",
        action_type=str(a_type),
        tool_identity=str(tool),
        target_resource=str(target),
        action_payload=copy.deepcopy(action_payload),
        canonical_payload=canonical,
        payload_digest=digest,
        mission_id=mission_uuid,
        mission_run_id=mission_run_uuid,
        workflow_id=str(workflow_id) if workflow_id is not None else None,
        workflow_run_id=str(workflow_run_id) if workflow_run_id is not None else None,
        step_index=int(step_index) if step_index is not None else None,
        requesting_actor_id=actor_norm.get("id"),
        requesting_actor_username=actor_norm.get("username"),
        approving_actor_id=actor_norm.get("id"),
        approving_actor_username=actor_norm.get("username"),
        approving_authority="policy:" + policy_version,
        budget_reservation_id=str(budget_reservation_id) if budget_reservation_id else None,
        spending_ceiling_micros=(
            int(round(spending_ceiling_usd * 1_000_000))
            if spending_ceiling_usd is not None else None
        ),
        policy_version=policy_version,
        policy_snapshot=snapshot,
        created_at=now,
        proposed_at=now,
        approved_at=now,
        expires_at=now + timedelta(seconds=_ttl_seconds(db)),
        correlation_id=_corr(correlation_id),
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        event_type="authorization_proposed",
        actor=actor_norm,
        metadata={
            "authorization_id": row.id,
            "status": "approved",
            "mode": "policy_authorized",
            "action_type": row.action_type,
            "tool_identity": row.tool_identity,
            "target_resource": row.target_resource,
            "payload_digest": row.payload_digest,
            "budget_reservation_id": row.budget_reservation_id,
            "spending_ceiling_micros": row.spending_ceiling_micros,
            "policy_version": row.policy_version,
            "expires_at": _iso(row.expires_at),
        },
        correlation_id=correlation_id or row.id,
    )
    _audit(
        db,
        event_type="authorization_approved",
        actor=actor_norm,
        metadata={
            "authorization_id": row.id,
            "previous_state": "proposed",
            "resulting_state": "approved",
            "decision": "approved",
            "mode": "policy_authorized",
            "approving_authority": row.approving_authority,
            "payload_digest": row.payload_digest,
            "actor": actor_norm,
            "policy_version": row.policy_version,
            "human_approval": False,
        },
        correlation_id=correlation_id or row.id,
    )
    db.commit()
    db.refresh(row)
    return row


# ---------------------------------------------------------------------------
# Approval decision
# ---------------------------------------------------------------------------

def _approval_hash(row: ActionAuthorization, actor_norm: dict, approved: bool) -> str:
    """Bind an approval idempotency key to actor + operation + payload digest."""
    material = "|".join([
        "approval",
        row.id,
        str(actor_norm.get("id") or ""),
        str(actor_norm.get("role") or ""),
        "approve" if approved else "reject",
        row.payload_digest,
    ])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def approve_authorization(
    db: Session,
    authorization_id: str,
    *,
    actor: Any,
    idempotency_key: Optional[str] = None,
    budget_reservation_id: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ActionAuthorization:
    """Transition WAITING_APPROVAL -> APPROVED (atomic, idempotent, audited)."""
    actor_norm = _require_approver_actor(db, actor, "approve", authorization_id)
    now = _now(now)

    with _proc_lock(db):
        row = _lock_row(db, authorization_id)
        if row is None:
            raise AuthorizationNotFound(f"Authorization no encontrada: {authorization_id}")

        req_hash = _approval_hash(row, actor_norm, True)

        # Idempotent replay: same key, same actor, same payload, already approved.
        if idempotency_key and row.status == "approved":
            if (row.approval_idempotency_key == str(idempotency_key)
                    and row.approval_request_hash == req_hash
                    and row.approving_actor_id == actor_norm.get("id")):
                db.commit()
                return row
            raise AuthorizationStateError(
                "Idempotency-Key reutilizada con distinto actor, operación o payload, "
                "o la autorización ya fue aprobada con otra clave"
            )

        # Idempotency key already bound to a different authorization/request.
        if idempotency_key:
            other = (
                db.query(ActionAuthorization)
                .filter(ActionAuthorization.approval_idempotency_key == str(idempotency_key))
                .first()
            )
            if other is not None and other.id != row.id:
                raise AuthorizationStateError(
                    "Idempotency-Key ya utilizada para otra autorización"
                )

        if row.status == "consumed":
            raise AuthorizationConsumed("la autorización ya fue consumida")
        if row.status == "revoked":
            raise AuthorizationRevoked("la autorización fue revocada")
        if row.status == "rejected":
            raise AuthorizationRejected("la autorización fue rechazada")
        if row.status == "expired":
            raise AuthorizationExpired("la autorización expiró")
        if row.status == "approved" and not idempotency_key:
            raise AuthorizationStateError("la autorización ya fue aprobada")
        if _is_expired(row, now):
            _mark_expired(db, row, actor=actor_norm, now=now,
                          correlation_id=row.correlation_id)
            raise AuthorizationExpired(
                f"la autorización {row.id} expiró en {_iso(row.expires_at)}"
            )

        _check_transition(row.status, "approved")

        # Policy snapshot: explicit approvers list, when present, restricts who may approve.
        snapshot = row.policy_snapshot or {}
        approvers = snapshot.get("approvers") if isinstance(snapshot, dict) else None
        if approvers:
            allowed = {str(a).strip().lower() for a in approvers if str(a).strip()}
            candidates = {
                str(row.requesting_actor_username or "").strip().lower(),
                str(actor_norm.get("username") or "").strip().lower(),
                str(actor_norm.get("id") or "").strip().lower(),
            }
            if allowed and not (allowed & candidates):
                try:
                    _audit(
                        db,
                        event_type="authorization_authority_failed",
                        actor=actor_norm,
                        metadata={
                            "authorization_id": row.id,
                            "attempted_action": "approve",
                            "actor": actor_norm,
                            "reason": "actor_not_in_policy_approvers",
                            "policy_version": row.policy_version,
                        },
                        correlation_id=row.correlation_id,
                    )
                    db.commit()
                except Exception:  # noqa: BLE001
                    db.rollback()
                raise AuthorizationAuthorityError(
                    "el actor no está en la lista de aprobadores de la policy"
                )

        if budget_reservation_id is not None:
            row.budget_reservation_id = str(budget_reservation_id)

        previous = row.status
        row.status = "approved"
        row.approved_at = now
        row.approving_actor_id = actor_norm.get("id")
        row.approving_actor_username = actor_norm.get("username")
        row.approving_authority = actor_norm.get("role")
        row.updated_at = now
        if idempotency_key:
            row.approval_idempotency_key = str(idempotency_key)
            row.approval_request_hash = req_hash

        _audit(
            db,
            event_type="authorization_approved",
            actor=actor_norm,
            metadata={
                "authorization_id": row.id,
                "previous_state": previous,
                "resulting_state": "approved",
                "decision": "approved",
                "payload_digest": row.payload_digest,
                "action_type": row.action_type,
                "tool_identity": row.tool_identity,
                "target_resource": row.target_resource,
                "actor": actor_norm,
                "approving_authority": row.approving_authority,
                "policy_version": row.policy_version,
                "budget_reservation_id": row.budget_reservation_id,
                "idempotency_key": idempotency_key,
                "workflow_run_id": row.workflow_run_id,
                "step_index": row.step_index,
                "mission_id": str(row.mission_id) if row.mission_id else None,
            },
            correlation_id=idempotency_key or row.correlation_id,
        )
        db.commit()
        db.refresh(row)
        return row


def reject_authorization(
    db: Session,
    authorization_id: str,
    *,
    actor: Any,
    reason: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ActionAuthorization:
    """Transition PROPOSED|WAITING_APPROVAL -> REJECTED (idempotent, audited)."""
    actor_norm = _require_approver_actor(db, actor, "reject", authorization_id)
    now = _now(now)

    with _proc_lock(db):
        row = _lock_row(db, authorization_id)
        if row is None:
            raise AuthorizationNotFound(f"Authorization no encontrada: {authorization_id}")

        req_hash = _approval_hash(row, actor_norm, False)
        if idempotency_key and row.status == "rejected":
            if (row.approval_idempotency_key == str(idempotency_key)
                    and row.approval_request_hash == req_hash
                    and row.rejected_by == actor_norm.get("id")):
                db.commit()
                return row
            raise AuthorizationStateError("Idempotency-Key reutilizada con distinto actor o payload")

        if row.status in ("consumed", "revoked", "expired"):
            raise AuthorizationStateError(f"no se puede rechazar una autorización en estado {row.status}")

        if row.status == "rejected" and not idempotency_key:
            raise AuthorizationStateError("la autorización ya fue rechazada")

        if _is_expired(row, now):
            _mark_expired(db, row, actor=actor_norm, now=now,
                          correlation_id=row.correlation_id)
            raise AuthorizationExpired("la autorización expiró antes de rechazarse")

        _check_transition(row.status, "rejected")
        previous = row.status
        row.status = "rejected"
        row.rejected_at = now
        row.rejected_by = actor_norm.get("id")
        row.updated_at = now
        if idempotency_key:
            row.approval_idempotency_key = str(idempotency_key)
            row.approval_request_hash = req_hash

        _audit(
            db,
            event_type="authorization_rejected",
            actor=actor_norm,
            metadata={
                "authorization_id": row.id,
                "previous_state": previous,
                "resulting_state": "rejected",
                "decision": "rejected",
                "reason": reason,
                "payload_digest": row.payload_digest,
                "actor": actor_norm,
                "idempotency_key": idempotency_key,
                "workflow_run_id": row.workflow_run_id,
                "step_index": row.step_index,
            },
            correlation_id=idempotency_key or row.correlation_id,
        )
        db.commit()
        db.refresh(row)
        return row


def revoke_authorization(
    db: Session,
    authorization_id: str,
    *,
    actor: Any,
    reason: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ActionAuthorization:
    """Explicit revocation. Allowed only before CONSUMED (dispatch boundary).

    After CONSUMED, revocation cannot prevent the already-dispatched action;
    this service refuses (terminal state) and records nothing but the refusal.
    """
    actor_norm = _require_approver_actor(db, actor, "revoke", authorization_id)
    now = _now(now)

    with _proc_lock(db):
        row = _lock_row(db, authorization_id)
        if row is None:
            raise AuthorizationNotFound(f"Authorization no encontrada: {authorization_id}")

        if row.status == "revoked":
            db.commit()
            return row
        if row.status == "consumed":
            raise AuthorizationStateError(
                "la autorización ya fue consumida: la revocación no puede impedir "
                "una acción externa ya despachada"
            )
        if row.status in ("rejected", "expired"):
            raise AuthorizationStateError(f"no se puede revocar una autorización en estado {row.status}")

        _check_transition(row.status, "revoked")
        previous = row.status
        row.status = "revoked"
        row.revoked_at = now
        row.revoked_by = actor_norm.get("id")
        row.revoke_reason = (reason or "")[:255] or None
        row.updated_at = now

        _audit(
            db,
            event_type="authorization_revoked",
            actor=actor_norm,
            metadata={
                "authorization_id": row.id,
                "previous_state": previous,
                "resulting_state": "revoked",
                "reason": row.revoke_reason,
                "payload_digest": row.payload_digest,
                "actor": actor_norm,
                "workflow_run_id": row.workflow_run_id,
                "step_index": row.step_index,
            },
            correlation_id=row.correlation_id,
        )
        db.commit()
        db.refresh(row)
        return row


def expire_if_needed(db: Session, row: ActionAuthorization, *, actor: Optional[dict] = None,
                     now: Optional[datetime] = None) -> ActionAuthorization:
    """Persist EXPIRED for an overdue non-terminal authorization (fail-closed)."""
    now = _now(now)
    if row.status in AUTHORIZATION_TERMINAL_STATUSES or not _is_expired(row, now):
        return row
    with _proc_lock(db):
        locked = _lock_row(db, row.id)
        if locked is None:
            raise AuthorizationNotFound(row.id)
        if locked.status in AUTHORIZATION_TERMINAL_STATUSES or not _is_expired(locked, now):
            return locked
        _mark_expired(db, locked, actor=actor, now=now,
                      correlation_id=locked.correlation_id)
        return locked


# ---------------------------------------------------------------------------
# Consumption (execution boundary)
# ---------------------------------------------------------------------------

def _verify_budget(db: Session, row: ActionAuthorization) -> None:
    """Verify the applicable budget reservation or approved spending ceiling."""
    reservation = None
    if row.budget_reservation_id:
        from app.models.budget import BudgetReservation

        try:
            reservation_uuid = uuid.UUID(str(row.budget_reservation_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise AuthorizationBudgetError(
                f"reserva de presupuesto inválida: {row.budget_reservation_id}"
            ) from exc
        reservation = (
            db.query(BudgetReservation)
            .filter(BudgetReservation.id == reservation_uuid)
            .first()
        )
        if reservation is None:
            raise AuthorizationBudgetError(
                f"reserva de presupuesto {row.budget_reservation_id} no encontrada"
            )
        if reservation.status not in ("reserved", "uncertain"):
            raise AuthorizationBudgetError(
                f"reserva de presupuesto {row.budget_reservation_id} no está activa "
                f"(status={reservation.status})"
            )
    if reservation is None and row.spending_ceiling_micros is None:
        raise AuthorizationBudgetError(
            "la autorización no tiene reserva de presupuesto ni techo de gasto aprobado"
        )


def consume_authorization(
    db: Session,
    authorization_id: str,
    *,
    actor: Any,
    dispatch_payload: Optional[dict] = None,
    action_type: Optional[str] = None,
    tool_identity: Optional[str] = None,
    target_resource: Optional[str] = None,
    evidence_ref: Optional[str] = None,
    now: Optional[datetime] = None,
) -> dict:
    """Atomically consume an APPROVED authorization for the actual dispatch.

    Returns an immutable snapshot dict:
      {authorization_id, action_type, tool_identity, target_resource,
       action_payload, payload_digest, budget_reservation_id,
       provider_idempotency_key, ...}

    The caller MUST dispatch exactly ``snapshot["action_payload"]`` (a deep
    copy taken before consumption), never live mutable state.
    """
    now = _now(now)
    actor_norm = _normalize_actor(actor)

    with _proc_lock(db):
        row = _lock_row(db, authorization_id)
        if row is None:
            raise AuthorizationNotFound(f"Authorization no encontrada: {authorization_id}")

        # --- actor and applicable authority ---
        if not actor_norm:
            try:
                _audit(db, event_type="authorization_authority_failed", actor=None,
                       metadata={"authorization_id": row.id, "attempted_action": "consume",
                                 "reason": "missing_actor"}, correlation_id=row.correlation_id)
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
            raise AuthorizationAuthorityError("actor es obligatorio para consumir una autorización")

        authorized = (
            (row.requesting_actor_id is not None
             and actor_norm.get("id") == row.requesting_actor_id)
            or actor_norm.get("role") in APPROVER_ROLES
        )
        if not authorized:
            try:
                _audit(
                    db,
                    event_type="authorization_authority_failed",
                    actor=actor_norm,
                    metadata={
                        "authorization_id": row.id,
                        "attempted_action": "consume",
                        "actor": actor_norm,
                        "reason": "actor_mismatch",
                        "requesting_actor_id": row.requesting_actor_id,
                    },
                    correlation_id=row.correlation_id,
                )
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
            raise AuthorizationAuthorityError(
                "actor no coincide con el solicitante ni con una autoridad aprobadora"
            )

        # --- lifecycle state and expiration ---
        if row.status == "consumed":
            raise AuthorizationConsumed(
                f"replay rechazado: autorización {row.id} ya consumida en {_iso(row.consumed_at)}"
            )
        if row.status == "revoked":
            raise AuthorizationRevoked(
                f"autorización {row.id} revocada: {row.revoke_reason or 'sin motivo'}"
            )
        if row.status == "rejected":
            raise AuthorizationRejected("autorización rechazada")
        if row.status == "expired":
            raise AuthorizationExpired("autorización expirada")
        if row.status != "approved":
            raise AuthorizationStateError(
                f"la autorización no está aprobada (status={row.status})"
            )
        if _is_expired(row, now):
            _mark_expired(db, row, actor=actor_norm, now=now,
                          correlation_id=row.correlation_id)
            raise AuthorizationExpired(
                f"autorización expirada en {_iso(row.expires_at)}"
            )

        # --- recompute digest from the ACTUAL dispatch payload ---
        actual_payload = dispatch_payload if dispatch_payload is not None else row.action_payload
        try:
            actual_canonical, actual_digest = canonical_action(actual_payload)
        except canonical_json.CanonicalizationError as exc:
            raise AuthorizationMismatch(f"dispatch payload no canonicalizable: {exc}") from exc
        if actual_digest != row.payload_digest:
            _audit(
                db,
                event_type="authorization_digest_mismatch",
                actor=actor_norm,
                metadata={
                    "authorization_id": row.id,
                    "expected_digest": row.payload_digest,
                    "actual_digest": actual_digest,
                    "field": "payload_digest",
                    "action_type": row.action_type,
                    "target_resource": row.target_resource,
                },
                correlation_id=row.correlation_id,
            )
            db.commit()
            raise AuthorizationMismatch(
                "el digest del payload real de dispatch no coincide con la autorización aprobada"
            )

        # --- target / tool identity / action type binding ---
        if action_type is not None and str(action_type) != row.action_type:
            _audit(db, event_type="authorization_digest_mismatch", actor=actor_norm,
                   metadata={"authorization_id": row.id, "field": "action_type",
                             "expected": row.action_type, "actual": str(action_type)},
                   correlation_id=row.correlation_id)
            db.commit()
            raise AuthorizationMismatch("action_type no coincide con la autorización")
        if tool_identity is not None and str(tool_identity) != row.tool_identity:
            _audit(db, event_type="authorization_digest_mismatch", actor=actor_norm,
                   metadata={"authorization_id": row.id, "field": "tool_identity",
                             "expected": row.tool_identity, "actual": str(tool_identity)},
                   correlation_id=row.correlation_id)
            db.commit()
            raise AuthorizationMismatch("tool_identity no coincide con la autorización")
        if target_resource is not None and str(target_resource) != row.target_resource:
            _audit(db, event_type="authorization_digest_mismatch", actor=actor_norm,
                   metadata={"authorization_id": row.id, "field": "target_resource",
                             "expected": row.target_resource, "actual": str(target_resource)},
                   correlation_id=row.correlation_id)
            db.commit()
            raise AuthorizationMismatch("target_resource no coincide con la autorización")

        # --- applicable budget reservation / ceiling ---
        try:
            _verify_budget(db, row)
        except AuthorizationBudgetError as exc:
            _audit(
                db,
                event_type="authorization_budget_invalid",
                actor=actor_norm,
                metadata={
                    "authorization_id": row.id,
                    "budget_reservation_id": row.budget_reservation_id,
                    "spending_ceiling_micros": row.spending_ceiling_micros,
                    "reason": str(exc)[:200],
                },
                correlation_id=row.correlation_id,
            )
            db.commit()
            raise

        # --- atomic single-use consumption ---
        _check_transition(row.status, "consumed")
        previous = row.status
        row.status = "consumed"
        row.consumed_at = now
        row.consumed_by = _actor_label(actor_norm)
        row.updated_at = now
        row.provider_idempotency_key = row.provider_idempotency_key or (
            "authz-" + hashlib.sha256(f"{row.id}:{row.payload_digest}".encode()).hexdigest()[:40]
        )
        if evidence_ref and not row.evidence_ref:
            row.evidence_ref = str(evidence_ref)[:160]

        # G4: durable execution intent (outbox) in the SAME transaction as the
        # consumption. A crash cannot leave a consumed authorization without a
        # durable intent: both commit or neither does.
        from app.models.execution_intent import ExecutionIntent
        from app.services import provider_capabilities

        provider_cap = provider_capabilities.capability_for(row.tool_identity, row.action_type)
        intent = ExecutionIntent(
            authorization_id=row.id,
            authorization_digest=row.payload_digest,
            mission_id=row.mission_id,
            mission_run_id=row.mission_run_id,
            workflow_id=row.workflow_id,
            workflow_run_id=row.workflow_run_id,
            step_index=row.step_index,
            action_type=row.action_type,
            tool_identity=row.tool_identity,
            target_resource=row.target_resource,
            action_payload=copy.deepcopy(row.action_payload),
            canonical_payload=row.canonical_payload,
            payload_digest=row.payload_digest,
            budget_reservation_id=row.budget_reservation_id,
            provider_idempotency_key=row.provider_idempotency_key,
            provider_capability=provider_cap,
            state="queued",
            attempt_count=0,
            fencing_token=0,
            evidence_ref=row.evidence_ref,
            correlation_id=row.correlation_id,
        )
        db.add(intent)
        db.flush()

        _audit(
            db,
            event_type="authorization_consumed",
            actor=actor_norm,
            metadata={
                "authorization_id": row.id,
                "previous_state": previous,
                "resulting_state": "consumed",
                "payload_digest": row.payload_digest,
                "action_type": row.action_type,
                "tool_identity": row.tool_identity,
                "target_resource": row.target_resource,
                "actor": actor_norm,
                "budget_reservation_id": row.budget_reservation_id,
                "provider_idempotency_key": row.provider_idempotency_key,
                "execution_intent_id": intent.id,
                "workflow_run_id": row.workflow_run_id,
                "step_index": row.step_index,
                "mission_id": str(row.mission_id) if row.mission_id else None,
            },
            correlation_id=row.correlation_id,
        )
        db.commit()
        db.refresh(row)

        return {
            "authorization_id": row.id,
            "status": row.status,
            "action_type": row.action_type,
            "tool_identity": row.tool_identity,
            "target_resource": row.target_resource,
            "action_payload": copy.deepcopy(row.action_payload),
            "canonical_payload": row.canonical_payload,
            "payload_digest": row.payload_digest,
            "budget_reservation_id": row.budget_reservation_id,
            "spending_ceiling_micros": row.spending_ceiling_micros,
            "provider_idempotency_key": row.provider_idempotency_key,
            "execution_intent_id": intent.id,
            "provider_capability": provider_cap,
            "evidence_ref": row.evidence_ref,
            "requesting_actor_id": row.requesting_actor_id,
            "approving_actor_id": row.approving_actor_id,
            "approving_authority": row.approving_authority,
            "mission_id": str(row.mission_id) if row.mission_id else None,
            "mission_run_id": str(row.mission_run_id) if row.mission_run_id else None,
            "workflow_id": row.workflow_id,
            "workflow_run_id": row.workflow_run_id,
            "step_index": row.step_index,
            "consumed_at": _iso(row.consumed_at),
        }


# ---------------------------------------------------------------------------
# Execution state (distinct from authorization state) - P5 / G4 compatible
# ---------------------------------------------------------------------------

def record_dispatch_attempt(
    db: Session,
    authorization_id: str,
    *,
    actor: Optional[dict] = None,
    lease_owner: Optional[str] = None,
    fencing_token: Optional[int] = None,
    evidence_ref: Optional[str] = None,
) -> ActionAuthorization:
    """Record that the dispatch of a consumed authorization was attempted."""
    row = _lock_row(db, authorization_id)
    if row is None:
        raise AuthorizationNotFound(authorization_id)
    if row.status != "consumed":
        raise AuthorizationStateError(
            f"solo una autorización consumida puede despacharse (status={row.status})"
        )
    now = datetime.utcnow()
    if row.execution_state in ("dispatched", "outcome_known", "outcome_unknown") and row.dispatch_attempted_at:
        # A retry must not silently reuse the consumed authorization.
        raise AuthorizationConsumed(
            "reintento rechazado: la autorización consumida ya tiene un intento de dispatch"
        )
    row.execution_state = "dispatched"
    row.dispatch_attempted_at = now
    row.lease_owner = lease_owner
    if evidence_ref and not row.evidence_ref:
        row.evidence_ref = str(evidence_ref)[:160]
    if fencing_token is not None:
        row.fencing_token = int(fencing_token)
    if lease_owner:
        from datetime import timedelta as _td

        row.lease_expires_at = now + _td(minutes=5)
    row.updated_at = now
    _audit(
        db,
        event_type="authorization_execution_attempted",
        actor=actor,
        metadata={
            "authorization_id": row.id,
            "execution_state": "dispatched",
            "payload_digest": row.payload_digest,
            "provider_idempotency_key": row.provider_idempotency_key,
            "tool_identity": row.tool_identity,
            "target_resource": row.target_resource,
            "workflow_run_id": row.workflow_run_id,
            "step_index": row.step_index,
        },
        correlation_id=row.correlation_id,
    )
    db.commit()
    db.refresh(row)
    return row


def record_dispatch_outcome(
    db: Session,
    authorization_id: str,
    *,
    known: bool,
    outcome: Optional[dict] = None,
    error: Optional[str] = None,
    actor: Optional[dict] = None,
) -> ActionAuthorization:
    """Record the dispatch outcome when known; preserve uncertainty otherwise.

    If the outcome is unknown (ambiguous provider failure / crash), the record
    stays ``outcome_unknown`` and the budget reservation is NOT released.
    """
    row = _lock_row(db, authorization_id)
    if row is None:
        raise AuthorizationNotFound(authorization_id)
    if row.status != "consumed":
        raise AuthorizationStateError(
            f"solo una autorización consumida puede registrar outcome (status={row.status})"
        )
    previous = row.execution_state
    now = datetime.utcnow()
    row.execution_state = "outcome_known" if known else "outcome_unknown"
    payload = dict(outcome or {})
    if error:
        payload["error"] = str(error)[:500]
    row.dispatch_outcome = payload
    row.updated_at = now
    _audit(
        db,
        event_type="authorization_execution_outcome",
        actor=actor,
        metadata={
            "authorization_id": row.id,
            "previous_execution_state": previous,
            "execution_state": row.execution_state,
            "known": bool(known),
            "payload_digest": row.payload_digest,
        },
        correlation_id=row.correlation_id,
    )
    db.commit()
    db.refresh(row)
    return row


def list_authorizations(
    db: Session,
    *,
    workflow_run_id: Optional[str] = None,
    mission_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
) -> list[ActionAuthorization]:
    q = db.query(ActionAuthorization).order_by(ActionAuthorization.created_at.desc())
    if workflow_run_id is not None:
        q = q.filter(ActionAuthorization.workflow_run_id == str(workflow_run_id))
    if mission_id is not None:
        q = q.filter(ActionAuthorization.mission_id == mission_id)
    if status is not None:
        q = q.filter(ActionAuthorization.status == status)
    return q.limit(limit).all()
