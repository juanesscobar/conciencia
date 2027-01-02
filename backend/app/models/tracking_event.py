"""Tracking events ingested from Cloudflare KV (v6.4)."""
import uuid
from datetime import datetime

from sqlalchemy import Column, String, Float, Boolean, DateTime, JSON

from app.database import Base


class TrackingEvent(Base):
    __tablename__ = "tracking_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    event_id = Column(String, unique=True, nullable=False, index=True)
    type = Column(String, nullable=False, index=True)
    ref = Column(String, nullable=True, index=True)
    lead_id = Column(String, nullable=True, index=True)
    value = Column(Float, nullable=True)
    currency = Column(String, nullable=True)
    consent_advertising = Column(Boolean, default=False)
    occurred_at = Column(String, nullable=True)
    received_at = Column(DateTime, default=datetime.utcnow, index=True)
    metadata_json = Column("metadata", JSON, nullable=True)
    is_test = Column(Boolean, default=False, index=True)
    source = Column(String, nullable=False, default="kv_sync")
    raw = Column(JSON, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "event_id": self.event_id,
            "type": self.type,
            "ref": self.ref,
            "lead_id": self.lead_id,
            "value": self.value,
            "currency": self.currency,
            "consent_advertising": self.consent_advertising,
            "occurred_at": self.occurred_at,
            "received_at": self.received_at.isoformat() if self.received_at else None,
            "metadata": self.metadata_json or {},
            "is_test": bool(self.is_test),
            "source": self.source,
        }
