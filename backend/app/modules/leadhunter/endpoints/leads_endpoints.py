"""Endpoints CRUD de leads + pipeline actions + import CSV + intake webhook."""

import csv
import hashlib
import hmac
import io
import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.commercial_opportunity import CommercialOpportunity
from app.models.tracking_event import TrackingEvent
from app.services.auth import get_current_user

from ..models import Lead, LeadStatus, LeadEvent, LeadIntakeRateLimit
from ..schemas import (
    LeadCreate,
    LeadUpdate,
    LeadIntake,
    LeadIntakeReceipt,
    LeadResponse,
    LeadEventResponse,
    ActionRequest,
    ImportResult,
    EnrichResult,
)
from ..helpers import _to_response, _get_lead_or_404, _recompute_score
from ..discovery import add_event, _is_duplicate
from ..entity import apply_normalization
from ..enrich import enrich_from_website
from app.core.cache import invalidate_prefix


def _invalidate_search_cache() -> None:
    """Invalida el cache de búsquedas cuando cambian los leads."""
    invalidate_prefix("search:")

router = APIRouter(tags=["leadhunter"], dependencies=[Depends(get_current_user)])
intake_router = APIRouter(tags=["leadhunter-intake"])  # webhook público, SIN auth


# ================== PIPELINE (acciones) ==================


@router.post("/{lead_id}/contact", response_model=LeadResponse)
def contact_lead(lead_id: str, req: ActionRequest = ActionRequest(), db: Session = Depends(get_db)):
    """Marca el lead como contactado (primer acercamiento)."""
    lead = _get_lead_or_404(db, lead_id)
    lead.status = LeadStatus.CONTACTED
    db.add(add_event(db, lead.id, "contacted", req.reason or "Primer contacto realizado"))
    db.commit()
    db.refresh(lead)
    return _to_response(lead, db=db)


@router.post("/{lead_id}/qualify", response_model=LeadResponse)
def qualify_lead(lead_id: str, req: ActionRequest = ActionRequest(), db: Session = Depends(get_db)):
    """Califica el lead (validado como prospecto real)."""
    lead = _get_lead_or_404(db, lead_id)
    lead.status = LeadStatus.QUALIFIED
    db.add(add_event(db, lead.id, "qualified", req.reason or "Lead calificado como prospecto"))
    db.commit()
    db.refresh(lead)
    return _to_response(lead, db=db)


@router.post("/{lead_id}/won", response_model=LeadResponse)
def won_lead(lead_id: str, req: ActionRequest = ActionRequest(), db: Session = Depends(get_db)):
    """Cierra el lead como ganado."""
    lead = _get_lead_or_404(db, lead_id)
    lead.status = LeadStatus.WON
    db.add(add_event(db, lead.id, "won", req.reason or "Cliente ganado"))
    db.commit()
    db.refresh(lead)
    return _to_response(lead, db=db)


@router.post("/{lead_id}/lost", response_model=LeadResponse)
def lost_lead(lead_id: str, req: ActionRequest = ActionRequest(), db: Session = Depends(get_db)):
    """Cierra el lead como perdido (con motivo)."""
    lead = _get_lead_or_404(db, lead_id)
    lead.status = LeadStatus.LOST
    db.add(add_event(db, lead.id, "lost", req.reason or "Lead perdido"))
    db.commit()
    db.refresh(lead)
    return _to_response(lead, db=db)


@router.post("/{lead_id}/note", response_model=LeadResponse)
def add_note(lead_id: str, req: ActionRequest, db: Session = Depends(get_db)):
    """Agrega una nota al lead (se guarda en el timeline)."""
    if not req.note or not req.note.strip():
        raise HTTPException(status_code=400, detail="note no puede estar vacía")
    lead = _get_lead_or_404(db, lead_id)
    db.add(add_event(db, lead.id, "note", req.note.strip()))
    db.commit()
    db.refresh(lead)
    return _to_response(lead, db=db)


# ================== TIMELINE ==================


@router.get("/{lead_id}/events", response_model=list[LeadEventResponse])
def lead_events(lead_id: str, db: Session = Depends(get_db)):
    """Timeline de acciones del lead."""
    _get_lead_or_404(db, lead_id)
    events = db.query(LeadEvent).filter(LeadEvent.lead_id == lead_id).order_by(LeadEvent.created_at.desc()).all()
    return [LeadEventResponse(**e.to_dict()) for e in events]


# ================== IMPORT CSV ==================


@router.post("/import", response_model=ImportResult)
async def import_leads_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Importa leads desde un CSV (company requerida; contact_name, email, phone, website,
    industry, segment, region, notes, source opcionales). Dedupe automático."""
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="El archivo debe ser .csv")

    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV vacío o sin encabezados")

    added = duplicates = errors = 0
    total = 0
    for row in reader:
        total += 1
        try:
            company = (row.get("company") or row.get("empresa") or "").strip()
            if not company:
                errors += 1
                continue
            if _is_duplicate(db, company, row.get("website"), row.get("phone")):
                duplicates += 1
                continue

            lead = Lead(
                company=company,
                contact_name=(row.get("contact_name") or row.get("contacto") or "").strip() or None,
                email=(row.get("email") or "").strip() or None,
                phone=(row.get("phone") or row.get("telefono") or "").strip() or None,
                website=(row.get("website") or row.get("web") or "").strip() or None,
                source=(row.get("source") or row.get("fuente") or "import").strip() or "import",
                industry=(row.get("industry") or row.get("sector") or "").strip() or None,
                segment=(row.get("segment") or "").strip() or None,
                region=(row.get("region") or row.get("ciudad") or "").strip() or None,
                status=LeadStatus.NEW,
                notes=(row.get("notes") or row.get("notas") or "").strip() or None,
                meta={"source_detail": "csv_import"},
            )
            apply_normalization(lead)
            _recompute_score(lead)
            db.add(lead)
            db.flush()
            db.add(add_event(db, lead.id, "created", "Lead importado por CSV"))
            added += 1
        except Exception:  # noqa: BLE001
            errors += 1

    db.commit()
    _invalidate_search_cache()
    return ImportResult(total=total, added=added, duplicates=duplicates, errors=errors)


# ================== CRUD básico ==================


@router.post("/", response_model=LeadResponse, status_code=201)
def create_lead(req: LeadCreate, db: Session = Depends(get_db)):
    """Crea un lead manual y calcula su score."""
    lead = Lead(
        company=req.company.strip(),
        contact_name=req.contact_name,
        email=req.email,
        phone=req.phone,
        website=req.website,
        source=req.source or "manual",
        industry=req.industry,
        segment=req.segment,
        region=req.region,
        status=req.status,
        notes=req.notes,
        meta=req.metadata,
    )
    apply_normalization(lead)
    _recompute_score(lead)
    db.add(lead)
    db.flush()
    db.add(add_event(db, lead.id, "created", "Lead creado manualmente"))
    db.commit()
    db.refresh(lead)
    _invalidate_search_cache()
    return _to_response(lead, db=db)


# ================== SECURED PUBLIC INTAKE (V2.4) ==================

def _authorize_intake(request: Request) -> None:
    """Scoped server-to-server token (X-Intake-Token or Authorization: Bearer)."""
    expected = (os.getenv("LEADS_INTAKE_TOKEN") or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="intake_auth_unconfigured")
    provided = (request.headers.get("x-intake-token") or "").strip()
    if not provided:
        auth = request.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            provided = auth[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="invalid_intake_token")


def _consent_given(req: LeadIntake) -> bool:
    if req.consent is True:
        return True
    md = req.metadata or {}
    return md.get("consent") is True


def _intake_rate_limit_per_min() -> int:
    raw = (os.getenv("LEADS_INTAKE_RATE_LIMIT_PER_MIN") or "20").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 20


def _enforce_intake_rate(db: Session, request: Request) -> None:
    """Durable fixed-window rate limit shared across instances (DB upsert)."""
    limit = _intake_rate_limit_per_min()
    fwd = request.headers.get("x-forwarded-for") or ""
    ip = fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")
    key = hashlib.sha256(f"intake:{ip}".encode("utf-8")).hexdigest()[:32]
    window = datetime.utcnow().replace(second=0, microsecond=0)
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else ""

    if dialect == "postgresql":
        stmt = pg_insert(LeadIntakeRateLimit).values(key=key, window_start=window, count=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=[LeadIntakeRateLimit.key, LeadIntakeRateLimit.window_start],
            set_={"count": LeadIntakeRateLimit.count + 1},
        ).returning(LeadIntakeRateLimit.count)
        count = db.execute(stmt).scalar_one()
    elif dialect == "sqlite":
        stmt = sqlite_insert(LeadIntakeRateLimit).values(key=key, window_start=window, count=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=[LeadIntakeRateLimit.key, LeadIntakeRateLimit.window_start],
            set_={"count": LeadIntakeRateLimit.count + 1},
        )
        db.execute(stmt)
        row = (
            db.query(LeadIntakeRateLimit)
            .filter(LeadIntakeRateLimit.key == key, LeadIntakeRateLimit.window_start == window)
            .first()
        )
        count = row.count if row else 0
    else:
        row = (
            db.query(LeadIntakeRateLimit)
            .filter(LeadIntakeRateLimit.key == key, LeadIntakeRateLimit.window_start == window)
            .with_for_update()
            .first()
        )
        if row is None:
            row = LeadIntakeRateLimit(key=key, window_start=window, count=0)
            db.add(row)
            db.flush()
        row.count += 1
        count = row.count

    if count > limit:
        raise HTTPException(
            status_code=429,
            detail="rate_limited",
            headers={"Retry-After": "60"},
        )


@intake_router.post("/intake", response_model=LeadIntakeReceipt, status_code=201)
async def intake_lead(request: Request, response: Response, db: Session = Depends(get_db)):
    """Authenticated server-to-server webhook for lead capture (V2.4 hardening).

    - Scoped service token (X-Intake-Token or Authorization: Bearer)
    - Mandatory consent (top-level or metadata.consent)
    - Validated/normalized payload with length limits
    - Durable multi-instance rate limit (DB window bucket)
    - Transactional idempotency + duplicate receipt
    - Lead + CommercialOpportunity created in one transaction
    - Minimal public receipt (no PII)
    """
    _authorize_intake(request)

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid_body")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid_body")

    try:
        req = LeadIntake.model_validate(payload)
    except ValidationError:
        raise HTTPException(status_code=422, detail="invalid_payload")

    if not _consent_given(req):
        raise HTTPException(status_code=422, detail="consent_required")

    _enforce_intake_rate(db, request)

    idem = req.idempotency_key or uuid.uuid4().hex
    existing = db.query(Lead).filter(Lead.idempotency_key == idem).first()
    if existing:
        db.commit()  # persist the rate-limit increment
        opp = db.query(CommercialOpportunity).filter(CommercialOpportunity.lead_id == existing.id).first()
        response.status_code = 200
        return LeadIntakeReceipt(
            id=existing.id,
            receipt_id=existing.id,
            status=existing.status.value if hasattr(existing.status, "value") else str(existing.status),
            duplicate=True,
            opportunity_id=opp.id if opp else None,
        )

    meta = dict(req.metadata or {})
    attribution = dict(req.attribution or {})
    if attribution:
        meta["attribution"] = attribution
    if req.locale:
        meta["locale"] = req.locale
    if req.landing:
        meta["landing"] = req.landing
    if req.need:
        meta["need"] = req.need
    meta["consent"] = True
    meta["idempotency_key"] = idem
    meta.setdefault("channel", "conciencia-web")
    source = str(meta.get("source") or "conciencia")

    lead = Lead(
        company=req.company,
        contact_name=req.contact_name,
        email=str(req.email) if req.email else None,
        phone=req.phone,
        website=req.website,
        source=source,
        industry=req.industry,
        segment=req.segment,
        region=req.region,
        status=LeadStatus.NEW,
        notes=req.notes,
        meta=meta,
        idempotency_key=idem,
        consent=True,
    )
    apply_normalization(lead)
    _recompute_score(lead)

    now_iso = datetime.utcnow().isoformat()
    opportunity = CommercialOpportunity(
        internal_code="OPP-" + uuid.uuid4().hex[:8].upper(),
        client_ref=(req.company or "")[:240] or None,
        contact_name=req.contact_name,
        phone=req.phone,
        email=lead.email,
        business_unit="CONCIENCIA",
        product_service=((req.need or req.industry or "")[:240]) or None,
        source=source,
        record_type="sales_opportunity",
        stage="NEW_INQUIRY",
        verification_level="OWNER_DECLARED",
        attribution=attribution or {"status": "UNKNOWN"},
        evidence=[{"type": "lead_intake", "at": now_iso}],
        notes=req.notes,
        stage_history=[{"stage": "NEW_INQUIRY", "at": now_iso}],
    )

    try:
        db.add(lead)
        db.flush()
        opportunity.lead_id = lead.id
        db.add(opportunity)
        db.flush()
        db.add(add_event(db, lead.id, "created", "Lead capturado por webhook autenticado (landing/formulario)"))
        db.add(TrackingEvent(
            event_id=f"lead_created:{lead.id}",
            type="lead_created",
            ref=opportunity.id,
            lead_id=lead.id,
            value=None,
            currency=None,
            consent_advertising=bool((req.metadata or {}).get("consent_advertising") is True),
            occurred_at=now_iso,
            metadata_json={
                "source": source,
                "landing": req.landing,
                "locale": req.locale,
                "need": req.need,
                "attribution": attribution,
                "opportunity_id": opportunity.id,
            },
            is_test=False,
            source="lead_intake",
            raw={"landing": req.landing, "locale": req.locale, "need": req.need},
        ))
        db.commit()
    except IntegrityError:
        # Concurrent duplicate with the same idempotency key: return the existing receipt.
        db.rollback()
        existing = db.query(Lead).filter(Lead.idempotency_key == idem).first()
        if existing:
            opp = db.query(CommercialOpportunity).filter(CommercialOpportunity.lead_id == existing.id).first()
            response.status_code = 200
            return LeadIntakeReceipt(
                id=existing.id,
                receipt_id=existing.id,
                status=existing.status.value if hasattr(existing.status, "value") else str(existing.status),
                duplicate=True,
                opportunity_id=opp.id if opp else None,
            )
        raise HTTPException(status_code=409, detail="duplicate_conflict")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="intake_unavailable")

    db.refresh(lead)
    db.refresh(opportunity)
    _invalidate_search_cache()
    return LeadIntakeReceipt(
        id=lead.id,
        receipt_id=lead.id,
        status="new",
        duplicate=False,
        opportunity_id=opportunity.id,
    )


@router.get("/{lead_id}", response_model=LeadResponse)
def get_lead(lead_id: str, db: Session = Depends(get_db)):
    lead = _get_lead_or_404(db, lead_id)
    return _to_response(lead, db=db)


@router.patch("/{lead_id}", response_model=LeadResponse)
def update_lead(lead_id: str, req: LeadUpdate, db: Session = Depends(get_db)):
    lead = _get_lead_or_404(db, lead_id)

    data = req.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(lead, field, value)

    apply_normalization(lead)

    _recompute_score(lead)
    db.commit()
    db.refresh(lead)
    _invalidate_search_cache()
    return _to_response(lead, db=db)


@router.delete("/{lead_id}", status_code=204)
def delete_lead(lead_id: str, db: Session = Depends(get_db)):
    lead = _get_lead_or_404(db, lead_id)
    db.delete(lead)
    db.commit()
    _invalidate_search_cache()
    return None


@router.post("/{lead_id}/enrich-website", response_model=EnrichResult)
def enrich_lead_website(lead_id: str, db: Session = Depends(get_db)):
    """Raspa el website del lead para completar email/teléfono."""
    lead = _get_lead_or_404(db, lead_id)
    result = enrich_from_website(lead)
    if result.get("changed"):
        _recompute_score(lead)
        db.add(add_event(db, lead.id, "enriched", f"Enriquecido desde website: email={result.get('email')} tel={result.get('phone')}"))
        db.commit()
        db.refresh(lead)
    return EnrichResult(**result)


@router.post("/{lead_id}/enrich", response_model=dict)
def enrich_lead_ai(lead_id: str, db: Session = Depends(get_db)):
    """Enriquece el lead con IA (DeepSeek si está configurado).

    Guarda el análisis en meta.analysis y lo deja visible en el timeline.
    Si el LLM no está configurado devuelve 409 para que la UI avise.
    """
    from ..service import enrich_with_ai

    lead = _get_lead_or_404(db, lead_id)
    analysis = enrich_with_ai(lead)
    if not analysis:
        raise HTTPException(status_code=409, detail="IA no configurada — cargá la API key en Settings → Integraciones para enriquecer con IA")

    meta = dict(lead.meta or {})
    meta["analysis"] = analysis[:2000]
    lead.meta = meta
    _recompute_score(lead)
    db.add(add_event(db, lead.id, "enriched", "Enriquecido con IA (análisis guardado en el lead)"))
    db.commit()
    db.refresh(lead)
    return {"analysis": analysis, "score": lead.score, "lead": _to_response(lead, db=db)}


class LeadAgentRequest(BaseModel):
    """Ejecuta un agente LeadHunter sobre el lead (Fase 8, spec §17/§18)."""
    action: Optional[str] = None   # research | classify | contacts
    agent: Optional[str] = None    # role exacto: lead_research | business_classification | contact_discovery


@router.post("/{lead_id}/enrich/agent", response_model=dict)
def enrich_lead_agent(lead_id: str, req: LeadAgentRequest, db: Session = Depends(get_db)):
    """Corre un agente LeadHunter sobre el lead (AgentRuntime + SOUL.md).

    - action=research → LeadResearchAgent (perfil accionable)
    - action=classify → BusinessClassificationAgent (categoría + scores)
    - action=contacts → ContactDiscoveryAgent (+ raspado real del website)

    Permisos ALLOW/DENY por agente (spec §28); cada run queda en AgentExecution + audit (§29).
    Si el LLM no está configurado devuelve 409 (los agentes corren en modo simulado).
    """
    from ..agents import ACTION_TO_ROLE, get_agent_by_role, run_lead_agent, save_agent_output

    lead = _get_lead_or_404(db, lead_id)

    # Resolver acción + agente
    action = (req.action or "").strip().lower()
    if req.agent:
        role = req.agent.strip().lower()
        action = next((a for a, r in ACTION_TO_ROLE.items() if r == role), action or "classify")
    else:
        action = action or "classify"
    if action not in ACTION_TO_ROLE:
        raise HTTPException(status_code=400, detail=f"Acción inválida: {action}. Válidas: {', '.join(ACTION_TO_ROLE)}")
    role = ACTION_TO_ROLE[action]

    agent = get_agent_by_role(db, role)
    if not agent:
        raise HTTPException(
            status_code=404,
            detail=f"Agente '{role}' no registrado — corré `python scripts/seed_agents.py` para sembrarlo",
        )

    try:
        result = run_lead_agent(db, agent, lead, action=action)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    if not result.get("ok"):
        if result.get("simulated"):
            raise HTTPException(status_code=409, detail="IA no configurada — cargá la API key en Settings → Integraciones (el agente corrió en modo simulado)")
        raise HTTPException(status_code=502, detail=result.get("error") or "El agente falló")

    save_agent_output(lead, action, result)
    db.add(add_event(db, lead.id, "enriched", f"Agente {agent.name} ({action}) completó el análisis del lead"))
    db.commit()
    db.refresh(lead)
    return {"action": action, "agent": agent.name, **result, "lead": _to_response(lead, db=db)}
