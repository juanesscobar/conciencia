"""Commercial pipeline opportunities (v6.3).

Minimal commercial pipeline inside Mission Control, separate from the jobscout
`opportunities` table (which models job/gig listings) and reusing the existing
leads/lead_events model where contact data becomes available.
"""
import uuid
from datetime import datetime

from sqlalchemy import Column, String, Text, Integer, DateTime, JSON, Float

from app.database import Base

COMMERCIAL_STAGES = [
    "NEW_INQUIRY",
    "CONTACTED",
    "QUALIFIED",
    "PROPOSAL",
    "NEGOTIATION",
    "RESERVED",
    "WON",
    "LOST",
]

VERIFICATION_LEVELS = [
    "OWNER_DECLARED",
    "PARTIAL",
    "VERIFIED",
]

RECORD_TYPES = [
    "sales_opportunity",
    "provisional_inquiry",
    "historical_client",
    "supplier",
    "market_opportunity",
]


class CommercialOpportunity(Base):
    __tablename__ = "commercial_opportunities"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    internal_code = Column(String, unique=True, nullable=False, index=True)

    client_ref = Column(String, nullable=True)
    contact_name = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    email = Column(String, nullable=True)

    business_unit = Column(String, nullable=True, index=True)
    product_service = Column(String, nullable=True)
    source = Column(String, nullable=False, default="owner_declared", index=True)
    record_type = Column(String, nullable=False, default="sales_opportunity", index=True)
    stage = Column(String, nullable=False, default="NEW_INQUIRY", index=True)

    value_potential = Column(Float, nullable=True)
    currency = Column(String, nullable=False, default="PYG")
    probability = Column(Integer, nullable=True)

    next_action = Column(Text, nullable=True)
    follow_up_date = Column(DateTime, nullable=True)

    verification_level = Column(String, nullable=False, default="OWNER_DECLARED", index=True)
    attribution = Column(JSON, nullable=True)
    evidence = Column(JSON, nullable=True, default=list)
    notes = Column(Text, nullable=True)

    lead_id = Column(String, nullable=True, index=True)
    tracking_ref = Column(String, nullable=True, index=True)
    stage_history = Column(JSON, nullable=True, default=list)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "internal_code": self.internal_code,
            "client_ref": self.client_ref,
            "contact_name": self.contact_name,
            "phone": self.phone,
            "email": self.email,
            "business_unit": self.business_unit,
            "product_service": self.product_service,
            "source": self.source,
            "record_type": self.record_type or "sales_opportunity",
            "stage": self.stage,
            "value_potential": self.value_potential,
            "currency": self.currency,
            "probability": self.probability,
            "next_action": self.next_action,
            "follow_up_date": self.follow_up_date.isoformat() if self.follow_up_date else None,
            "verification_level": self.verification_level,
            "attribution": self.attribution if self.attribution is not None else {"status": "UNKNOWN"},
            "evidence": self.evidence or [],
            "notes": self.notes,
            "lead_id": self.lead_id,
            "tracking_ref": self.tracking_ref,
            "stage_history": self.stage_history or [],
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
