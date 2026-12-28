"""Commercial pipeline API v6.3.

POST   /api/v1/commercial/opportunities            create (contact data optional)
GET    /api/v1/commercial/opportunities            list (?stage=&business_unit=&q=&verification_level=)
GET    /api/v1/commercial/opportunities/{id}       detail (id or internal_code)
PATCH  /api/v1/commercial/opportunities/{id}       update fields / stage
POST   /api/v1/commercial/opportunities/{id}/evidence  append evidence
GET    /api/v1/commercial/pipeline/summary         counts by stage + totals per unit
"""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.auth import get_current_user
from app.models.commercial_opportunity import (
    CommercialOpportunity,
    COMMERCIAL_STAGES,
    VERIFICATION_LEVELS,
    RECORD_TYPES,
)

router = APIRouter(
    prefix="/api/v1/commercial",
    tags=["commercial"],
    dependencies=[Depends(get_current_user)],
)

UNITS = {"MARKET_PERSONALIZADOS", "MARKET_IMPRESIONES", "CONCIENCIA", "UNKNOWN"}


class OpportunityCreate(BaseModel):
    internal_code: Optional[str] = Field(default=None, max_length=80)
    client_ref: Optional[str] = Field(default=None, max_length=240)
    contact_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    business_unit: Optional[str] = None
    product_service: Optional[str] = None
    source: str = "owner_declared"
    record_type: str = "sales_opportunity"
    stage: str = "NEW_INQUIRY"
    value_potential: Optional[float] = None
    currency: str = "PYG"
    probability: Optional[int] = Field(default=None, ge=0, le=100)
    next_action: Optional[str] = None
    follow_up_date: Optional[str] = None
    verification_level: str = "OWNER_DECLARED"
    attribution: Optional[dict] = None
    evidence: Optional[List[dict]] = None
    notes: Optional[str] = None
    lead_id: Optional[str] = None
    tracking_ref: Optional[str] = None


class OpportunityUpdate(BaseModel):
    client_ref: Optional[str] = None
    contact_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    business_unit: Optional[str] = None
    product_service: Optional[str] = None
    source: Optional[str] = None
    record_type: Optional[str] = None
    stage: Optional[str] = None
    value_potential: Optional[float] = None
    currency: Optional[str] = None
    probability: Optional[int] = Field(default=None, ge=0, le=100)
    next_action: Optional[str] = None
    follow_up_date: Optional[str] = None
    verification_level: Optional[str] = None
    attribution: Optional[dict] = None
    notes: Optional[str] = None
    lead_id: Optional[str] = None
    tracking_ref: Optional[str] = None


class EvidenceIn(BaseModel):
    kind: str = "note"
    content: str = Field(..., min_length=1)
    source: Optional[str] = None


def _parse_date(value: Optional[str]):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise HTTPException(status_code=400, detail="follow_up_date must be ISO-8601")


def _get(db: Session, ident: str) -> CommercialOpportunity:
    obj = db.query(CommercialOpportunity).filter(CommercialOpportunity.id == ident).first()
    if not obj:
        obj = db.query(CommercialOpportunity).filter(CommercialOpportunity.internal_code == ident).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return obj


def _new_code() -> str:
    return "OPP-" + uuid.uuid4().hex[:8].upper()


@router.post("/opportunities", status_code=201)
def create_opportunity(req: OpportunityCreate, db: Session = Depends(get_db)):
    code = (req.internal_code or _new_code()).strip().upper()
    if db.query(CommercialOpportunity).filter(CommercialOpportunity.internal_code == code).first():
        raise HTTPException(status_code=409, detail="internal_code already exists")
    if req.stage not in COMMERCIAL_STAGES:
        raise HTTPException(status_code=422, detail=f"stage must be one of {COMMERCIAL_STAGES}")
    if req.verification_level not in VERIFICATION_LEVELS:
        raise HTTPException(status_code=422, detail=f"verification_level must be one of {VERIFICATION_LEVELS}")
    if req.record_type not in RECORD_TYPES:
        raise HTTPException(status_code=422, detail=f"record_type must be one of {RECORD_TYPES}")
    if req.business_unit and req.business_unit not in UNITS:
        raise HTTPException(status_code=422, detail=f"business_unit must be one of {sorted(UNITS)}")
    obj = CommercialOpportunity(
        internal_code=code,
        client_ref=req.client_ref,
        contact_name=req.contact_name,
        phone=req.phone,
        email=req.email,
        business_unit=req.business_unit,
        product_service=req.product_service,
        source=req.source,
        record_type=req.record_type,
        stage=req.stage,
        value_potential=req.value_potential,
        currency=req.currency,
        probability=req.probability,
        next_action=req.next_action,
        follow_up_date=_parse_date(req.follow_up_date),
        verification_level=req.verification_level,
        attribution=req.attribution if req.attribution is not None else {"status": "UNKNOWN"},
        evidence=req.evidence or [],
        notes=req.notes,
        lead_id=req.lead_id,
        tracking_ref=req.tracking_ref,
        stage_history=[{"stage": req.stage, "at": datetime.utcnow().isoformat(), "note": "created"}],
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj.to_dict()


@router.get("/opportunities")
def list_opportunities(
    stage: Optional[str] = Query(default=None),
    business_unit: Optional[str] = Query(default=None),
    verification_level: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    ref: Optional[str] = Query(default=None),
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(CommercialOpportunity)
    if stage:
        query = query.filter(CommercialOpportunity.stage == stage.upper())
    if business_unit:
        query = query.filter(CommercialOpportunity.business_unit == business_unit.upper())
    if verification_level:
        query = query.filter(CommercialOpportunity.verification_level == verification_level.upper())
    if q:
        like = f"%{q.lower()}%"
        query = query.filter(
            (CommercialOpportunity.client_ref.ilike(like))
            | (CommercialOpportunity.product_service.ilike(like))
            | (CommercialOpportunity.internal_code.ilike(like))
            | (CommercialOpportunity.contact_name.ilike(like))
        )
    if ref:
        query = query.filter(CommercialOpportunity.tracking_ref == ref)
    rows = query.order_by(CommercialOpportunity.created_at.desc()).limit(limit).all()
    return {"items": [r.to_dict() for r in rows], "count": len(rows)}


@router.get("/opportunities/{ident}")
def get_opportunity(ident: str, db: Session = Depends(get_db)):
    return _get(db, ident).to_dict()


@router.patch("/opportunities/{ident}")
def update_opportunity(ident: str, req: OpportunityUpdate, db: Session = Depends(get_db)):
    obj = _get(db, ident)
    data = req.model_dump(exclude_unset=True) if hasattr(req, "model_dump") else req.dict(exclude_unset=True)
    if "stage" in data:
        if data["stage"] not in COMMERCIAL_STAGES:
            raise HTTPException(status_code=422, detail=f"stage must be one of {COMMERCIAL_STAGES}")
        if data["stage"] != obj.stage:
            hist = list(obj.stage_history or [])
            hist.append({"stage": data["stage"], "from": obj.stage, "at": datetime.utcnow().isoformat()})
            obj.stage_history = hist
    if "verification_level" in data and data["verification_level"] not in VERIFICATION_LEVELS:
        raise HTTPException(status_code=422, detail=f"verification_level must be one of {VERIFICATION_LEVELS}")
    if "record_type" in data and data["record_type"] not in RECORD_TYPES:
        raise HTTPException(status_code=422, detail=f"record_type must be one of {RECORD_TYPES}")
    if "business_unit" in data and data["business_unit"] and data["business_unit"] not in UNITS:
        raise HTTPException(status_code=422, detail=f"business_unit must be one of {sorted(UNITS)}")
    if "follow_up_date" in data:
        data["follow_up_date"] = _parse_date(data["follow_up_date"])
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj.to_dict()


@router.post("/opportunities/{ident}/evidence")
def add_evidence(ident: str, ev: EvidenceIn, db: Session = Depends(get_db)):
    obj = _get(db, ident)
    items = list(obj.evidence or [])
    items.append({"kind": ev.kind, "content": ev.content, "source": ev.source, "added_at": datetime.utcnow().isoformat()})
    obj.evidence = items
    db.commit()
    db.refresh(obj)
    return obj.to_dict()


@router.get("/pipeline/summary")
def pipeline_summary(db: Session = Depends(get_db)):
    rows = db.query(CommercialOpportunity).all()
    by_stage = {s: 0 for s in COMMERCIAL_STAGES}
    by_record_type = {r: 0 for r in RECORD_TYPES}
    by_unit = {}
    value_by_stage = {s: 0.0 for s in COMMERCIAL_STAGES}
    sales_by_stage = {s: 0 for s in COMMERCIAL_STAGES}
    for r in rows:
        rt = r.record_type or "sales_opportunity"
        by_record_type[rt] = by_record_type.get(rt, 0) + 1
        by_stage[r.stage] = by_stage.get(r.stage, 0) + 1
        if rt == "sales_opportunity":
            sales_by_stage[r.stage] = sales_by_stage.get(r.stage, 0) + 1
        by_unit.setdefault(r.business_unit or "UNKNOWN", {"count": 0, "value_potential": 0.0})
        by_unit[r.business_unit or "UNKNOWN"]["count"] += 1
        if r.value_potential:
            by_unit[r.business_unit or "UNKNOWN"]["value_potential"] += r.value_potential
            value_by_stage[r.stage] = value_by_stage.get(r.stage, 0.0) + r.value_potential
    return {
        "total": len(rows),
        "by_stage": by_stage,
        "sales_by_stage": sales_by_stage,
        "by_record_type": by_record_type,
        "value_by_stage": value_by_stage,
        "by_business_unit": by_unit,
        "stages": COMMERCIAL_STAGES,
        "record_types": RECORD_TYPES,
        "note": "Only record_type=sales_opportunity counts as sales pipeline. Suppliers and market opportunities are not sales leads. UNKNOWN/empty fields are not estimated. Declared opportunities are not advertising-attributed conversions.",
    }
