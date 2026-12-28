"""Costos de LLM persistidos (Control Plane - Costs).

Cada uso del harness (proveedor/modelo/tokens/costo) se persiste
para observabilidad y reporting real de costos.
"""

import uuid
from datetime import datetime

from sqlalchemy import Column, String, DateTime, Float, Integer, JSON, ForeignKey, Uuid

from app.database import Base


class CostRecord(Base):
    __tablename__ = "cost_records"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    provider = Column(String(50), nullable=False)
    model = Column(String(100), nullable=False)
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)
    cost_usd = Column(Float, default=0.0)
    meta = Column(JSON, default=dict)

    # CP-002 P0 economics foundation (all nullable: never backfilled without evidence)
    mission_id = Column(Uuid, ForeignKey("missions.id", ondelete="SET NULL"), nullable=True, index=True)
    project_id = Column(Uuid, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    source = Column(String(60), nullable=True)                # provider/billing source
    environment = Column(String(30), nullable=True)           # production|staging|local
    provenance = Column(String(30), nullable=True)            # instrumented|imported
    billing_period = Column(String(20), nullable=True)        # YYYY-MM
    cost_kind = Column(String(20), nullable=True)             # actual|estimated
    reconciliation_status = Column(String(30), nullable=True)  # unreconciled|reconciled|variance
    dedupe_hash = Column(String(64), nullable=True, index=True)
    import_batch = Column(String(60), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "provider": self.provider,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": self.cost_usd,
            "metadata": self.meta or {},
            "mission_id": str(self.mission_id) if self.mission_id else None,
            "project_id": str(self.project_id) if self.project_id else None,
            "source": self.source,
            "environment": self.environment,
            "provenance": self.provenance,
            "billing_period": self.billing_period,
            "cost_kind": self.cost_kind,
            "reconciliation_status": self.reconciliation_status,
            "dedupe_hash": self.dedupe_hash,
            "import_batch": self.import_batch,
        }
