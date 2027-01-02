"""Budget reservations for mission/scope enforcement (v10.1 -> G2 transactional).

Additive table: existing missions and runs are unaffected. A reservation is a
pre-execution hold; it becomes settled with the actual cost, released when the
provider confirmed failure, or uncertain pending reconciliation.

G2: mission_id nullable (non-mission dispatch scopes), scope_key, operation,
actor_id, request_hash (idempotency binding), integer micro-unit amounts
(estimated_micros/actual_micros) and attribution meta.
"""

import uuid
from datetime import datetime

from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Uuid, BigInteger, JSON

from app.database import Base


class BudgetReservation(Base):
    __tablename__ = "budget_reservations"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    mission_id = Column(Uuid, ForeignKey("missions.id"), nullable=True, index=True)
    idempotency_key = Column(String(160), nullable=True, unique=True, index=True)
    estimated_usd = Column(Float, nullable=False, default=0.0)
    actual_usd = Column(Float, nullable=True)
    status = Column(String(20), nullable=False, default="reserved")
    # G2 lifecycle statuses: reserved | settled | released | uncertain (legacy row value: committed)
    note = Column(String(300), nullable=True)

    # --- G2 additive columns ---
    scope_key = Column(String(120), nullable=True, index=True)      # mission:<id> | workflow:<id> | agent:<id> | global
    operation = Column(String(40), nullable=True)                   # mission_run | workflow_run | agent_run | ...
    actor_id = Column(String(100), nullable=True)                   # requesting actor (user id) where known
    request_hash = Column(String(64), nullable=True)                # idempotency request binding
    estimated_micros = Column(BigInteger, nullable=True)            # exact arithmetic, 1 USD = 1_000_000
    actual_micros = Column(BigInteger, nullable=True)
    meta_data = Column("meta", JSON, default=dict)                  # attribution: provider/model/run ids/etc.
    settled_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "mission_id": str(self.mission_id) if self.mission_id else None,
            "idempotency_key": self.idempotency_key,
            "estimated_usd": self.estimated_usd,
            "actual_usd": self.actual_usd,
            "status": self.status,
            "note": self.note,
            "scope_key": self.scope_key,
            "operation": self.operation,
            "actor_id": self.actor_id,
            "request_hash": self.request_hash,
            "estimated_micros": self.estimated_micros,
            "actual_micros": self.actual_micros,
            "meta": self.meta_data or {},
            "settled_at": self.settled_at.isoformat() if self.settled_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
