"""Budget enforcement — G2 transactional reservations (mission + dispatch scopes).

Lifecycle (canonical): RESERVED -> SETTLED | RELEASED | UNCERTAIN (pending reconciliation).
Legacy rows with status "committed" are treated as SETTLED.

G2 guarantees (PostgreSQL):
- Atomic reservation: transaction-scoped advisory locks on the applicable scopes
  (acquired in deterministic sorted order), SUM of settled + reserved + uncertain
  + requested validated inside the same transaction, single winner under concurrency.
- Exact arithmetic: amounts are integer micro-USD (1 USD = 1_000_000 micros) in
  estimated_micros / actual_micros. Legacy float columns are kept in sync.
- Locks are held only for the short reservation/settlement transaction, never
  during external provider calls.
- Idempotency: idempotency_key + request_hash (operation/scope/mission/amount/actor).
  Reusing a key with different parameters raises BudgetConflict.
- No process-local lock is authoritative on PostgreSQL (SQLite/dev falls back to
  a process RLock, documented as non-production).

Scopes:
- primary scope: 'mission:<mission uuid>' (mission budget limit) or
  'workflow:<wf id>' / 'agent:<agent id>' (no intrinsic limit unless provided).
- optional global scope: setting 'budget.global_limit_usd' (or env
  GOVERNANCE_GLOBAL_BUDGET_USD) caps the sum of all active reservations.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import uuid
from contextlib import nullcontext
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.budget import BudgetReservation
from app.models.mission import Mission

log = logging.getLogger("budget")

_LOCK = threading.RLock()      # fallback for non-PostgreSQL dialects only (unit tests / local sqlite)
_EPS = 1e-9
MICROS_PER_USD = 1_000_000
SETTLED_STATUSES = ("settled", "committed")
ACTIVE_STATUSES = ("reserved", "uncertain")
ALL_ACTIVE_STATUSES = ("reserved", "uncertain", "settled", "committed")
GLOBAL_LIMIT_SETTING_KEY = "budget.global_limit_usd"
GLOBAL_LIMIT_ENV = "GOVERNANCE_GLOBAL_BUDGET_USD"


class BudgetError(RuntimeError):
    pass


class BudgetDenied(BudgetError):
    pass


class BudgetNotFound(BudgetError):
    pass


class BudgetConflict(BudgetError):
    """Idempotency key reused with different parameters (or conflicting state)."""


# ---------------------------------------------------------------------------
# Exact arithmetic helpers (integer micro-USD)
# ---------------------------------------------------------------------------

def usd_to_micros(value) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        raise BudgetError(f"Importe inválido: {value!r}")
    try:
        dec = Decimal(str(value))
        if not dec.is_finite():
            raise BudgetError(f"Importe inválido: {value!r}")
        return int((dec * MICROS_PER_USD).to_integral_value(rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, TypeError):
        raise BudgetError(f"Importe inválido: {value!r}")


def micros_to_usd(micros) -> float:
    if micros is None:
        return 0.0
    return float(Decimal(int(micros)) / Decimal(MICROS_PER_USD))


def _row_estimated_micros(r: BudgetReservation) -> int:
    if r.estimated_micros is not None:
        return int(r.estimated_micros)
    return usd_to_micros(r.estimated_usd or 0)


def _row_actual_micros(r: BudgetReservation) -> int:
    if r.actual_micros is not None:
        return int(r.actual_micros)
    if r.actual_usd is not None:
        return usd_to_micros(r.actual_usd)
    return 0


def _row_active_micros(r: BudgetReservation) -> int:
    if r.status in SETTLED_STATUSES:
        return _row_actual_micros(r)
    if r.status in ACTIVE_STATUSES:
        return _row_estimated_micros(r)
    return 0


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _is_pg(db: Session) -> bool:
    try:
        return db.get_bind().dialect.name == "postgresql"
    except Exception:
        return False


def _proc_lock(db: Session):
    """SQLite/dev only serialization; PostgreSQL relies on DB advisory locks."""
    return nullcontext() if _is_pg(db) else _LOCK


def _as_uuid(value) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise BudgetNotFound(f"ID inválido: {value}") from exc


def _mission_uuid(mission_id) -> uuid.UUID:
    return _as_uuid(mission_id)


def _get_mission(db: Session, mission_id) -> Mission:
    mission = db.query(Mission).filter(Mission.id == _mission_uuid(mission_id)).first()
    if not mission:
        raise BudgetNotFound(f"Misión no encontrada: {mission_id}")
    return mission


def _limit_micros_from_mission(mission: Mission) -> Optional[int]:
    budget = mission.budget or {}
    raw = budget.get("cost_limit", budget.get("max_cost_usd", budget.get("usd_limit")))
    if raw is None or raw == "":
        return None
    return usd_to_micros(raw)


def _limit_from_mission(mission: Mission) -> Optional[float]:
    """Backward-compatible float view of the mission budget limit."""
    micros = _limit_micros_from_mission(mission)
    return None if micros is None else micros_to_usd(micros)


def _global_limit_micros(db: Session) -> Optional[int]:
    """Optional global scope limit: Setting 'budget.global_limit_usd', else env fallback."""
    try:
        from app.models.setting import Setting

        row = db.query(Setting).filter(Setting.key == GLOBAL_LIMIT_SETTING_KEY).first()
        if row is not None and row.value not in (None, ""):
            return usd_to_micros(row.value)
    except Exception:  # noqa: BLE001 — settings optional in dev/tests
        pass
    raw = os.getenv(GLOBAL_LIMIT_ENV)
    if raw:
        try:
            return usd_to_micros(raw)
        except BudgetError:
            log.warning("invalid %s value ignored", GLOBAL_LIMIT_ENV)
    return None


def _advisory_key(scope_key: str) -> int:
    digest = hashlib.sha256(scope_key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _lock_scopes(db: Session, scope_keys: list[str]) -> None:
    """Acquire transaction-scoped advisory locks in deterministic sorted order (PostgreSQL)."""
    if not _is_pg(db):
        return
    for key in sorted(set(scope_keys)):
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _advisory_key(key)})


def _request_hash(operation: str, scope_key: str, mission_id: Optional[str],
                  estimate_micros: int, actor_id: Optional[str]) -> str:
    payload = f"{operation}|{scope_key}|{mission_id or ''}|{estimate_micros}|{actor_id or ''}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _corr_id(value: Optional[str]) -> str:
    if value:
        return str(value)[:50]
    return f"budget:{uuid.uuid4().hex[:12]}"


def _audit(db: Session, event_type: str, actor: Optional[str], metadata: dict,
           correlation: Optional[str] = None, commit: bool = False) -> None:
    """Best-effort audit event helper (callers commit with their own transaction)."""
    try:
        from app.models.audit import audit

        audit(
            db,
            event_type=event_type,
            actor=actor or "system",
            actor_type="user" if actor else "system",
            metadata=metadata,
            correlation_id=_corr_id(correlation) if correlation else None,
            commit=commit,
        )
    except Exception:  # noqa: BLE001 — audit must not silently break budgeting
        log.warning("budget audit failed for %s", event_type, exc_info=True)


def _scope_used_micros(db: Session, scope_key: str, mission_uuid: Optional[uuid.UUID] = None) -> int:
    q = db.query(BudgetReservation)
    if scope_key.startswith("mission:") or mission_uuid is not None:
        conds = [BudgetReservation.scope_key == scope_key]
        if mission_uuid is not None:
            conds.append(BudgetReservation.mission_id == mission_uuid)
        rows = q.filter(or_(*conds)).all()
    else:
        rows = q.filter(BudgetReservation.scope_key == scope_key).all()
    return sum(_row_active_micros(r) for r in rows)


def _global_used_micros(db: Session) -> int:
    rows = db.query(BudgetReservation).filter(BudgetReservation.status.in_(ALL_ACTIVE_STATUSES)).all()
    return sum(_row_active_micros(r) for r in rows)


def _sum(db: Session, mission_id, status: str, field: str) -> float:
    """Legacy helper (float) kept for backward compatibility / harness widening patch."""
    rows = (
        db.query(BudgetReservation)
        .filter(BudgetReservation.mission_id == _mission_uuid(mission_id))
        .filter(BudgetReservation.status == status)
        .all()
    )
    return round(sum(float(getattr(r, field) or 0.0) for r in rows), 6)


# ---------------------------------------------------------------------------
# Snapshots / interfaces
# ---------------------------------------------------------------------------

def _snapshot_from_rows(rows: list[BudgetReservation], limit_micros: Optional[int]) -> dict:
    settled = sum(_row_actual_micros(r) for r in rows if r.status in SETTLED_STATUSES)
    reserved = sum(_row_estimated_micros(r) for r in rows if r.status == "reserved")
    uncertain = sum(_row_estimated_micros(r) for r in rows if r.status == "uncertain")
    remaining = None if limit_micros is None else limit_micros - settled - reserved - uncertain
    return {
        "currency": "USD",
        "cost_limit": None if limit_micros is None else micros_to_usd(limit_micros),
        "committed_usd": micros_to_usd(settled),   # legacy key (= settled)
        "settled_usd": micros_to_usd(settled),
        "reserved_usd": micros_to_usd(reserved),
        "uncertain_usd": micros_to_usd(uncertain),
        "remaining_usd": None if remaining is None else micros_to_usd(remaining),
        "available_usd": None if remaining is None else micros_to_usd(remaining),
        "exhausted": bool(limit_micros is not None and remaining is not None and remaining <= 0),
        "enforced": limit_micros is not None,
        "cost_limit_micros": limit_micros,
        "settled_micros": settled,
        "reserved_micros": reserved,
        "uncertain_micros": uncertain,
        "remaining_micros": remaining,
    }


def snapshot(db: Session, mission_id) -> dict:
    mission = _get_mission(db, mission_id)
    limit_micros = _limit_micros_from_mission(mission)
    scope = f"mission:{mission.id}"
    rows = (
        db.query(BudgetReservation)
        .filter(or_(BudgetReservation.mission_id == mission.id,
                    BudgetReservation.scope_key == scope))
        .all()
    )
    out = _snapshot_from_rows(rows, limit_micros)
    out["mission_id"] = str(mission.id)
    return out


def platform_snapshot(db: Session) -> dict:
    """Global view over all reservations (used by the existing economics interface)."""
    rows = db.query(BudgetReservation).all()
    limit_micros = _global_limit_micros(db)
    out = _snapshot_from_rows(rows, limit_micros)
    out["scope"] = "all"
    return out


def scope_snapshot(db: Session, scope_key: str) -> dict:
    rows = db.query(BudgetReservation).filter(BudgetReservation.scope_key == scope_key).all()
    limit = _global_limit_micros(db) if scope_key == "global" else None
    out = _snapshot_from_rows(rows, limit)
    out["scope_key"] = scope_key
    return out


# ---------------------------------------------------------------------------
# Reservation (authorize)
# ---------------------------------------------------------------------------

def _check_idempotent_binding(existing: BudgetReservation, req_hash: str) -> None:
    """Reusing an idempotency key with different request parameters is a conflict."""
    if existing.request_hash is not None and existing.request_hash != req_hash:
        raise BudgetConflict("Idempotency-Key reutilizado con parámetros distintos")


def authorize_dispatch(
    db: Session,
    *,
    estimate_usd: float,
    operation: str,
    scope_key: Optional[str] = None,
    mission_id=None,
    scope_limit_usd: Optional[float] = None,
    actor_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    note: Optional[str] = None,
    meta: Optional[dict] = None,
) -> dict:
    """Atomic, transactional budget reservation for any dispatch scope.

    Locks the applicable scopes (sorted) with PostgreSQL transaction advisory locks,
    validates settled + reserved + uncertain + requested inside one transaction and
    creates the reservation. Idempotent by (idempotency_key, request_hash).
    """
    estimate_micros = usd_to_micros(estimate_usd)
    if estimate_micros < 0:
        raise BudgetError("estimate_usd no puede ser negativo")

    with _proc_lock(db):
        if mission_id is not None:
            mission = _get_mission(db, mission_id)
            mission_uuid = mission.id
            primary_scope = f"mission:{mission.id}"
            primary_limit = _limit_micros_from_mission(mission)
            if scope_limit_usd is not None:
                primary_limit = usd_to_micros(scope_limit_usd)
        else:
            if not scope_key:
                raise BudgetError("scope_key o mission_id requerido")
            mission_uuid = None
            primary_scope = scope_key
            primary_limit = usd_to_micros(scope_limit_usd) if scope_limit_usd is not None else None

        global_limit = _global_limit_micros(db)
        lock_keys = [primary_scope] + (["global"] if global_limit is not None else [])
        _lock_scopes(db, lock_keys)

        req_hash = _request_hash(operation, primary_scope,
                                 str(mission_uuid) if mission_uuid else None,
                                 estimate_micros, actor_id)

        if idempotency_key:
            existing = (
                db.query(BudgetReservation)
                .filter(BudgetReservation.idempotency_key == idempotency_key)
                .first()
            )
            if existing is not None:
                _check_idempotent_binding(existing, req_hash)
                if existing.request_hash is None:
                    # legacy row: basic binding check on mission/estimate
                    if (str(existing.mission_id or "") != str(mission_uuid or "")
                            or _row_estimated_micros(existing) != estimate_micros):
                        raise BudgetConflict("Idempotency-Key reutilizado con parámetros distintos")
                db.commit()  # release locks; idempotent replay returns existing
                return existing.to_dict()

        used_primary = _scope_used_micros(db, primary_scope, mission_uuid)
        if primary_limit is not None and used_primary + estimate_micros > primary_limit:
            _deny(db, operation=operation, scope_key=primary_scope, estimate_micros=estimate_micros,
                  limit_micros=primary_limit, used_micros=used_primary, actor_id=actor_id,
                  idempotency_key=idempotency_key,
                  message=f"Presupuesto insuficiente ({primary_scope}): límite={micros_to_usd(primary_limit)}, "
                          f"usado={micros_to_usd(used_primary)}, solicitado={micros_to_usd(estimate_micros)}")
        if global_limit is not None:
            used_global = _global_used_micros(db)
            if used_global + estimate_micros > global_limit:
                _deny(db, operation=operation, scope_key="global", estimate_micros=estimate_micros,
                      limit_micros=global_limit, used_micros=used_global, actor_id=actor_id,
                      idempotency_key=idempotency_key,
                      message=f"Presupuesto global insuficiente: límite={micros_to_usd(global_limit)}, "
                              f"usado={micros_to_usd(used_global)}, solicitado={micros_to_usd(estimate_micros)}")

        reservation = BudgetReservation(
            mission_id=mission_uuid,
            scope_key=primary_scope,
            operation=operation,
            actor_id=actor_id,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            estimated_micros=estimate_micros,
            estimated_usd=micros_to_usd(estimate_micros),
            status="reserved",
            note=note,
            meta_data=meta or {},
        )
        db.add(reservation)
        db.flush()
        _audit(
            db,
            "budget_reservation_created",
            actor_id,
            {
                "reservation_id": str(reservation.id),
                "mission_id": str(mission_uuid) if mission_uuid else None,
                "scope_key": primary_scope,
                "operation": operation,
                "estimate_micros": estimate_micros,
                "estimate_usd": micros_to_usd(estimate_micros),
                "idempotency_key": idempotency_key,
                "status": "reserved",
            },
            correlation=idempotency_key or str(reservation.id),
            commit=False,
        )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            if idempotency_key:
                existing = (
                    db.query(BudgetReservation)
                    .filter(BudgetReservation.idempotency_key == idempotency_key)
                    .first()
                )
                if existing is not None:
                    _check_idempotent_binding(existing, req_hash)
                    return existing.to_dict()
            raise
        db.refresh(reservation)
        return reservation.to_dict()


def _deny(db: Session, *, operation: str, scope_key: str, estimate_micros: int,
          limit_micros: int, used_micros: int, actor_id: Optional[str],
          idempotency_key: Optional[str], message: str) -> None:
    """Rollback the pending transaction and persist a denial audit event, then raise."""
    try:
        db.rollback()  # releases advisory locks; no budget state changed
    except Exception:  # noqa: BLE001
        pass
    _audit(
        db,
        "budget_reservation_denied",
        actor_id,
        {
            "scope_key": scope_key,
            "operation": operation,
            "estimate_micros": estimate_micros,
            "limit_micros": limit_micros,
            "used_micros": used_micros,
            "idempotency_key": idempotency_key,
            "reason": "insufficient_budget",
        },
        correlation=idempotency_key or scope_key,
        commit=True,
    )
    raise BudgetDenied(message)


def authorize(
    db: Session,
    mission_id,
    estimate_usd: float,
    *,
    idempotency_key: Optional[str] = None,
    note: Optional[str] = None,
    actor_id: Optional[str] = None,
    operation: str = "mission_run",
    meta: Optional[dict] = None,
) -> dict:
    """Backward-compatible mission-scoped reservation wrapper."""
    return authorize_dispatch(
        db,
        estimate_usd=estimate_usd,
        operation=operation,
        mission_id=mission_id,
        actor_id=actor_id,
        idempotency_key=idempotency_key,
        note=note,
        meta=meta,
    )


# ---------------------------------------------------------------------------
# Settlement / release / uncertainty
# ---------------------------------------------------------------------------

def _lock_reservation(db: Session, reservation_id) -> Optional[BudgetReservation]:
    q = db.query(BudgetReservation).filter(BudgetReservation.id == _as_uuid(reservation_id))
    if _is_pg(db):
        q = q.with_for_update()
    return q.first()


def _settle_result(db: Session, reservation: BudgetReservation) -> dict:
    result = reservation.to_dict()
    actual = _row_actual_micros(reservation)
    estimated = _row_estimated_micros(reservation)
    result["over_estimate"] = actual > estimated
    if reservation.mission_id is not None:
        try:
            result["budget"] = snapshot(db, reservation.mission_id)
        except BudgetNotFound:
            result["budget"] = None
    else:
        result["budget"] = scope_snapshot(db, reservation.scope_key or "global")
    return result


def settle(
    db: Session,
    reservation_id,
    actual_usd: float,
    *,
    note: Optional[str] = None,
    attribution: Optional[dict] = None,
) -> dict:
    """Settle a reservation with the actual cost. Idempotent on duplicate settlement."""
    actual_micros = usd_to_micros(actual_usd)
    if actual_micros < 0:
        raise BudgetError("actual_usd no puede ser negativo")

    with _proc_lock(db):
        reservation = _lock_reservation(db, reservation_id)
        if not reservation:
            raise BudgetNotFound(f"Reserva no encontrada: {reservation_id}")
        if reservation.status in SETTLED_STATUSES:
            db.commit()  # release any lock; duplicate settlement is a no-op
            return _settle_result(db, reservation)
        if reservation.status == "released":
            raise BudgetError("La reserva fue liberada y no se puede liquidar")

        previous_status = reservation.status
        reservation.actual_micros = actual_micros
        reservation.actual_usd = micros_to_usd(actual_micros)
        reservation.status = "settled"
        reservation.settled_at = datetime.utcnow()
        if note:
            reservation.note = note
        if attribution:
            meta = dict(reservation.meta_data or {})
            meta["attribution"] = {**(meta.get("attribution") or {}), **attribution}
            reservation.meta_data = meta
        _audit(
            db,
            "budget_reservation_settled",
            reservation.actor_id,
            {
                "reservation_id": str(reservation.id),
                "mission_id": str(reservation.mission_id) if reservation.mission_id else None,
                "scope_key": reservation.scope_key,
                "operation": reservation.operation,
                "previous_status": previous_status,
                "status": "settled",
                "estimated_micros": _row_estimated_micros(reservation),
                "actual_micros": actual_micros,
                "over_estimate": actual_micros > _row_estimated_micros(reservation),
            },
            correlation=str(reservation.id),
            commit=False,
        )
        db.commit()
        db.refresh(reservation)
        return _settle_result(db, reservation)


def commit(db: Session, reservation_id, actual_usd: float, *, note: Optional[str] = None,
           attribution: Optional[dict] = None) -> dict:
    """Backward-compatible alias of settle()."""
    return settle(db, reservation_id, actual_usd, note=note, attribution=attribution)


def mark_uncertain(db: Session, reservation_id, *, reason: Optional[str] = None,
                   note: Optional[str] = None) -> dict:
    """Mark a reservation uncertain (ambiguous provider outcome) pending reconciliation.

    The reservation keeps counting against the budget; it is never auto-released on
    lease/timeout expiry.
    """
    with _proc_lock(db):
        reservation = _lock_reservation(db, reservation_id)
        if not reservation:
            raise BudgetNotFound(f"Reserva no encontrada: {reservation_id}")
        if reservation.status in SETTLED_STATUSES:
            db.commit()
            return reservation.to_dict()
        if reservation.status == "released":
            raise BudgetError("La reserva fue liberada; no puede marcarse incierta")
        if reservation.status == "uncertain":
            db.commit()
            return reservation.to_dict()

        reservation.status = "uncertain"
        if note:
            reservation.note = note
        meta = dict(reservation.meta_data or {})
        meta["uncertain_reason"] = reason or "ambiguous_provider_outcome"
        meta["uncertain_at"] = datetime.utcnow().isoformat() + "Z"
        reservation.meta_data = meta
        _audit(
            db,
            "budget_reservation_uncertain",
            reservation.actor_id,
            {
                "reservation_id": str(reservation.id),
                "mission_id": str(reservation.mission_id) if reservation.mission_id else None,
                "scope_key": reservation.scope_key,
                "operation": reservation.operation,
                "previous_status": "reserved",
                "status": "uncertain",
                "reason": reason or "ambiguous_provider_outcome",
                "estimated_micros": _row_estimated_micros(reservation),
            },
            correlation=str(reservation.id),
            commit=False,
        )
        db.commit()
        db.refresh(reservation)
        return reservation.to_dict()


def release(db: Session, reservation_id, *, note: Optional[str] = None,
            allow_uncertain: bool = False) -> dict:
    """Release a reservation (confirmed pre-dispatch failure only).

    An uncertain reservation is NOT released automatically; requires allow_uncertain=True
    and an explicit operator decision.
    """
    with _proc_lock(db):
        reservation = _lock_reservation(db, reservation_id)
        if not reservation:
            raise BudgetNotFound(f"Reserva no encontrada: {reservation_id}")
        if reservation.status in SETTLED_STATUSES:
            raise BudgetError("No se puede liberar una reserva liquidada")
        if reservation.status == "uncertain" and not allow_uncertain:
            raise BudgetError("Una reserva incierta requiere reconciliación (no se libera automáticamente)")
        if reservation.status == "released":
            db.commit()
            return reservation.to_dict()

        previous_status = reservation.status
        reservation.status = "released"
        if note:
            reservation.note = note
        _audit(
            db,
            "budget_reservation_released",
            reservation.actor_id,
            {
                "reservation_id": str(reservation.id),
                "mission_id": str(reservation.mission_id) if reservation.mission_id else None,
                "scope_key": reservation.scope_key,
                "operation": reservation.operation,
                "previous_status": previous_status,
                "status": "released",
            },
            correlation=str(reservation.id),
            commit=False,
        )
        db.commit()
        db.refresh(reservation)
        return reservation.to_dict()


# ---------------------------------------------------------------------------
# Budget limit changes & listing (unchanged surface + micros)
# ---------------------------------------------------------------------------

def request_increase(
    db: Session,
    mission_id,
    new_limit_usd: float,
    *,
    approved_by: str,
    reason: str = "",
) -> dict:
    if not approved_by or not approved_by.strip():
        raise BudgetError("Se requiere approved_by para aumentar el presupuesto")
    new_limit_micros = usd_to_micros(new_limit_usd)
    if new_limit_micros < 0:
        raise BudgetError("new_limit_usd no puede ser negativo")

    with _proc_lock(db):
        mission = _get_mission(db, mission_id)
        if _is_pg(db):
            db.execute(
                text("SELECT pg_advisory_xact_lock(:k)"),
                {"k": _advisory_key(f"mission:{mission.id}")},
            )
            mission = _get_mission(db, mission_id)
        current_micros = _limit_micros_from_mission(mission)
        if current_micros is not None and new_limit_micros < current_micros:
            raise BudgetError(
                f"El nuevo límite ({micros_to_usd(new_limit_micros)}) no puede ser menor al actual "
                f"({micros_to_usd(current_micros)})"
            )
        budget = dict(mission.budget or {})
        budget["cost_limit"] = micros_to_usd(new_limit_micros)
        budget["cost_limit_approved_by"] = approved_by
        budget["cost_limit_updated_at"] = datetime.utcnow().isoformat() + "Z"
        budget["cost_limit_reason"] = reason
        mission.budget = budget
        _audit(
            db,
            "budget_increase_approved",
            approved_by,
            {
                "mission_id": str(mission.id),
                "old_limit": None if current_micros is None else micros_to_usd(current_micros),
                "new_limit": micros_to_usd(new_limit_micros),
                "reason": reason,
            },
            correlation=str(mission.id),
            commit=False,
        )
        db.commit()
        db.refresh(mission)
        return snapshot(db, mission_id)


def list_reservations(db: Session, mission_id) -> list[dict]:
    rows = (
        db.query(BudgetReservation)
        .filter(BudgetReservation.mission_id == _mission_uuid(mission_id))
        .order_by(BudgetReservation.created_at.asc())
        .all()
    )
    return [r.to_dict() for r in rows]


def is_ambiguous_error(exc) -> bool:
    """Classify an execution/adaptor failure as an ambiguous provider outcome."""
    if isinstance(exc, str):
        s = exc.lower()
    else:
        if isinstance(exc, (TimeoutError, ConnectionError)):
            return True
        s = str(exc).lower()
    return any(w in s for w in ("timeout", "timed out", "ambiguous", "unknown outcome",
                                "connection reset", "502", "503", "504", "bad gateway"))


def estimate_workflow_usd(workflow) -> float:
    """Estimate a workflow run cost from declared step max_cost values (default 0)."""
    total = 0.0

    def walk(steps):
        nonlocal total
        for st in steps or []:
            if not isinstance(st, dict):
                continue
            mc = st.get("max_cost")
            if isinstance(mc, (int, float)):
                total += float(mc)
            if st.get("steps"):
                walk(st.get("steps"))

    walk(getattr(workflow, "definition", None) or [])
    return round(total, 6)
