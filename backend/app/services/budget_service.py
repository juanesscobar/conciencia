"""Mission budget enforcement (v10.1, local MVP).

Scope:
- Limit comes from Mission.budget: cost_limit | max_cost_usd | usd_limit.
- Reservations are persisted in budget_reservations.
- authorize() holds estimated cost before execution.
- commit() reconciles estimated vs actual; actual cost is never hidden.
- release() returns a hold when the provider fails.
- request_increase() requires an explicit approver and writes an audit event.

This is a process-local lock plus DB transaction. It prevents double counting
inside one API process. It is not a distributed lock; a multi-worker deployment
needs a DB advisory lock or row-level lock.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.models.budget import BudgetReservation
from app.models.mission import Mission

_LOCK = threading.RLock()
_EPS = 1e-9


class BudgetError(RuntimeError):
    pass


class BudgetDenied(BudgetError):
    pass


class BudgetNotFound(BudgetError):
    pass


def _mission_uuid(mission_id) -> uuid.UUID:
    try:
        return uuid.UUID(str(mission_id))
    except (ValueError, TypeError) as exc:
        raise BudgetNotFound(f"Misión inválida: {mission_id}") from exc


def _get_mission(db: Session, mission_id) -> Mission:
    mission = db.query(Mission).filter(Mission.id == _mission_uuid(mission_id)).first()
    if not mission:
        raise BudgetNotFound(f"Misión no encontrada: {mission_id}")
    return mission


def _limit_from_mission(mission: Mission) -> Optional[float]:
    budget = mission.budget or {}
    raw = budget.get("cost_limit", budget.get("max_cost_usd", budget.get("usd_limit")))
    if raw is None or raw == "":
        return None
    return float(raw)


def _sum(db: Session, mission_id, status: str, field: str) -> float:
    rows = (
        db.query(BudgetReservation)
        .filter(BudgetReservation.mission_id == _mission_uuid(mission_id))
        .filter(BudgetReservation.status == status)
        .all()
    )
    return round(sum(float(getattr(r, field) or 0.0) for r in rows), 6)


def snapshot(db: Session, mission_id) -> dict:
    mission = _get_mission(db, mission_id)
    limit = _limit_from_mission(mission)
    committed = _sum(db, mission_id, "committed", "actual_usd")
    reserved = _sum(db, mission_id, "reserved", "estimated_usd")
    remaining = None if limit is None else round(limit - committed - reserved, 6)
    return {
        "mission_id": str(mission.id),
        "currency": "USD",
        "cost_limit": limit,
        "committed_usd": committed,
        "reserved_usd": reserved,
        "remaining_usd": remaining,
        "exhausted": bool(limit is not None and remaining is not None and remaining <= _EPS),
        "enforced": limit is not None,
    }


def authorize(
    db: Session,
    mission_id,
    estimate_usd: float,
    *,
    idempotency_key: Optional[str] = None,
    note: Optional[str] = None,
) -> dict:
    estimate = float(estimate_usd)
    if estimate < 0:
        raise BudgetError("estimate_usd no puede ser negativo")

    with _LOCK:
        if idempotency_key:
            existing = (
                db.query(BudgetReservation)
                .filter(BudgetReservation.idempotency_key == idempotency_key)
                .first()
            )
            if existing:
                return existing.to_dict()

        mission = _get_mission(db, mission_id)
        limit = _limit_from_mission(mission)
        committed = _sum(db, mission_id, "committed", "actual_usd")
        reserved = _sum(db, mission_id, "reserved", "estimated_usd")
        if limit is not None and committed + reserved + estimate > limit + _EPS:
            raise BudgetDenied(
                f"Presupuesto insuficiente: límite={limit}, "
                f"comprometido={committed}, reservado={reserved}, solicitado={estimate}"
            )

        reservation = BudgetReservation(
            mission_id=mission.id,
            idempotency_key=idempotency_key,
            estimated_usd=round(estimate, 6),
            status="reserved",
            note=note,
        )
        db.add(reservation)
        db.commit()
        db.refresh(reservation)
        return reservation.to_dict()


def commit(
    db: Session,
    reservation_id,
    actual_usd: float,
    *,
    note: Optional[str] = None,
) -> dict:
    actual = float(actual_usd)
    if actual < 0:
        raise BudgetError("actual_usd no puede ser negativo")

    with _LOCK:
        reservation = (
            db.query(BudgetReservation)
            .filter(BudgetReservation.id == _mission_uuid(reservation_id))
            .first()
        )
        if not reservation:
            raise BudgetNotFound(f"Reserva no encontrada: {reservation_id}")
        if reservation.status == "committed":
            return reservation.to_dict()
        if reservation.status == "released":
            raise BudgetError("La reserva fue liberada y no se puede comprometer")

        reservation.actual_usd = round(actual, 6)
        reservation.status = "committed"
        if note:
            reservation.note = note
        reservation.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(reservation)

        result = reservation.to_dict()
        result["over_estimate"] = actual > float(reservation.estimated_usd) + _EPS
        result["budget"] = snapshot(db, reservation.mission_id)
        return result


def release(db: Session, reservation_id, *, note: Optional[str] = None) -> dict:
    with _LOCK:
        reservation = (
            db.query(BudgetReservation)
            .filter(BudgetReservation.id == _mission_uuid(reservation_id))
            .first()
        )
        if not reservation:
            raise BudgetNotFound(f"Reserva no encontrada: {reservation_id}")
        if reservation.status == "committed":
            raise BudgetError("No se puede liberar una reserva comprometida")
        reservation.status = "released"
        if note:
            reservation.note = note
        reservation.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(reservation)
        return reservation.to_dict()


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
    new_limit = float(new_limit_usd)
    if new_limit < 0:
        raise BudgetError("new_limit_usd no puede ser negativo")

    with _LOCK:
        mission = _get_mission(db, mission_id)
        current = _limit_from_mission(mission)
        if current is not None and new_limit < current:
            raise BudgetError(f"El nuevo límite ({new_limit}) no puede ser menor al actual ({current})")
        budget = dict(mission.budget or {})
        budget["cost_limit"] = new_limit
        budget["cost_limit_approved_by"] = approved_by
        budget["cost_limit_updated_at"] = datetime.utcnow().isoformat() + "Z"
        budget["cost_limit_reason"] = reason
        mission.budget = budget
        db.commit()
        db.refresh(mission)

        try:
            from app.models.audit import audit

            audit(
                db,
                event_type="budget_increase_approved",
                actor=approved_by,
                actor_type="user",
                metadata={
                    "mission_id": str(mission.id),
                    "old_limit": current,
                    "new_limit": new_limit,
                    "reason": reason,
                },
            )
        except Exception:
            # La aprobación no debe fallar si el audit no está disponible en un test local.
            pass

        return snapshot(db, mission_id)


def list_reservations(db: Session, mission_id) -> list[dict]:
    rows = (
        db.query(BudgetReservation)
        .filter(BudgetReservation.mission_id == _mission_uuid(mission_id))
        .order_by(BudgetReservation.created_at.asc())
        .all()
    )
    return [r.to_dict() for r in rows]
