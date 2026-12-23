"""Budget reservations for mission-level enforcement (v10.1).

Additive table: existing missions and runs are unaffected. A reservation is a
pre-execution hold; it becomes committed with the actual cost or released when
the provider fails.
"""

import uuid
from datetime import datetime

from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Uuid

from app.database import Base


class BudgetReservation(Base):
    __tablename__ = "budget_reservations"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    mission_id = Column(Uuid, ForeignKey("missions.id"), nullable=False, index=True)
    idempotency_key = Column(String(160), nullable=True, unique=True, index=True)
    estimated_usd = Column(Float, nullable=False, default=0.0)
    actual_usd = Column(Float, nullable=True)
    status = Column(String(20), nullable=False, default="reserved")  # reserved|committed|released
    note = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "mission_id": str(self.mission_id),
            "idempotency_key": self.idempotency_key,
            "estimated_usd": self.estimated_usd,
            "actual_usd": self.actual_usd,
            "status": self.status,
            "note": self.note,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
