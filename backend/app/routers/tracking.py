"""Tracking ingestion + funnel API (v6.4).

POST /api/v1/tracking/ingest      authenticated by X-Sync-Token (local sync job)
GET  /api/v1/tracking/events      authenticated user; filters type/ref/is_test
GET  /api/v1/tracking/funnel      authenticated user; counts excluding TEST events
"""
import json
import os
import secrets
import pathlib
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.auth import get_current_user
from app.models.tracking_event import TrackingEvent
from app.models.commercial_opportunity import CommercialOpportunity

router = APIRouter(prefix="/api/v1/tracking", tags=["tracking"])

TOKEN_FILE = pathlib.Path(__file__).resolve().parents[2] / ".tracking_sync_token"
SYNC_STATE_FILE = pathlib.Path(__file__).resolve().parents[2] / ".tracking_sync_state.json"
ALLOWED_TYPES = ["landing_view", "wa_click", "lead_submitted", "qualified", "quote_sent", "reservation_paid", "sale_confirmed"]
FUNNEL_ORDER = [
    ("landing_view", "LandingView"),
    ("wa_click", "WhatsAppCTAClick"),
    ("lead_submitted", "ContactReceived"),
    ("qualified", "LeadQualified"),
    ("opportunity_created", "OpportunityCreated"),
    ("quote_sent", "ProposalSent"),
    ("reservation_paid", "ReservationPaid"),
    ("sale_confirmed", "PurchaseConfirmed"),
]


def _expected_sync_token() -> Optional[str]:
    t = os.environ.get("TRACKING_SYNC_TOKEN")
    if t:
        return t.strip()
    try:
        if TOKEN_FILE.exists():
            return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return None


def require_sync_token(x_sync_token: Optional[str] = Header(default=None, alias="X-Sync-Token")):
    expected = _expected_sync_token()
    if not expected:
        raise HTTPException(status_code=503, detail="sync token not configured")
    if not x_sync_token or not secrets.compare_digest(x_sync_token, expected):
        raise HTTPException(status_code=403, detail="invalid sync token")


class IngestRequest(BaseModel):
    events: List[Dict[str, Any]] = Field(default_factory=list)


def _is_test_event(e: dict) -> bool:
    md = e.get("metadata") or {}
    ref = str(e.get("ref") or "")
    if not isinstance(md, dict):
        md = {}
    if md.get("test") is True or md.get("smoke") is True:
        return True
    if ref.startswith("MC-TEST") or ref.startswith("MC-V64SMOKE") or ref.startswith("MC-SMOKE"):
        return True
    return False


@router.post("/ingest", dependencies=[Depends(require_sync_token)])
def ingest_events(req: IngestRequest, db: Session = Depends(get_db)):
    inserted = 0
    duplicates = 0
    rejected: List[dict] = []
    seen = set()
    for e in req.events:
        if not isinstance(e, dict):
            rejected.append({"error": "event must be object"})
            continue
        eid = e.get("event_id")
        etype = e.get("type")
        if not eid or not isinstance(eid, str) or len(eid) > 80 or etype not in ALLOWED_TYPES:
            rejected.append({"event_id": eid, "error": "invalid event_id or type"})
            continue
        if eid in seen or db.query(TrackingEvent).filter(TrackingEvent.event_id == eid).first():
            duplicates += 1
            continue
        seen.add(eid)
        db.add(TrackingEvent(
            event_id=eid,
            type=etype,
            ref=e.get("ref"),
            lead_id=e.get("lead_id"),
            value=e.get("value") if isinstance(e.get("value"), (int, float)) else None,
            currency=e.get("currency"),
            consent_advertising=bool(e.get("consent_advertising", False)),
            occurred_at=str(e.get("occurred_at")) if e.get("occurred_at") else None,
            metadata_json=e.get("metadata") or {},
            is_test=_is_test_event(e),
            source=str(e.get("source") or "kv_sync"),
            raw=e,
        ))
        try:
            db.commit()
            inserted += 1
        except IntegrityError:
            # Unique constraint on event_id is the definitive dedupe (race-safe).
            db.rollback()
            duplicates += 1
    return {"ok": True, "inserted": inserted, "duplicates": duplicates, "rejected": rejected}


def _sync_state() -> Dict[str, Any]:
    try:
        if SYNC_STATE_FILE.exists():
            data = json.loads(SYNC_STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _tracking_health_payload(db: Session) -> Dict[str, Any]:
    base = db.query(TrackingEvent).filter(TrackingEvent.is_test == False)  # noqa: E712
    rows = base.all()
    by_type: Dict[str, int] = {}
    last_received = None
    for row in rows:
        by_type[row.type] = by_type.get(row.type, 0) + 1
        if row.received_at and (last_received is None or row.received_at > last_received):
            last_received = row.received_at
    since = datetime.utcnow() - timedelta(hours=24)
    last_24h = base.filter(TrackingEvent.received_at >= since).count()
    linked = db.query(CommercialOpportunity).filter(CommercialOpportunity.tracking_ref.isnot(None)).count()
    state = _sync_state()
    pending = state.get("pending_events") or []
    pending_count = int(state.get("pending_count") or len(pending))
    last_success = state.get("last_success_at")
    last_error = state.get("last_error")
    verified_events = len(rows)
    if verified_events == 0:
        status = "NO_REAL_EVENTS"
        diagnosis = [
            "ausencia de visitantes",
            "activacion del tracking",
            "consentimiento de advertising",
            "recepcion en el endpoint de ingesta",
            "sincronizacion desde KV",
        ]
    else:
        status = "RECEIVING_EVENTS"
        diagnosis = []
    return {
        "status": status,
        "verified_events": verified_events,
        "events_last_24h": last_24h,
        "last_event_at": last_received.isoformat() if last_received else None,
        "by_type": by_type,
        "test_events_excluded": db.query(TrackingEvent).filter(TrackingEvent.is_test == True).count(),  # noqa: E712
        "sales_opportunities_linked": linked,
        "sync": {
            "last_attempt_at": state.get("last_attempt_at"),
            "last_success_at": last_success,
            "pending_count": pending_count,
            "last_error": last_error,
            "consecutive_failures": state.get("consecutive_failures", 0),
            "last_batch": state.get("last_batch") or {},
            "auth_last_ok_at": (state.get("auth") or {}).get("last_ok_at"),
            "auth_last_error": (state.get("auth") or {}).get("last_error"),
        },
        "diagnosis": diagnosis,
        "note": "Salud basada en eventos no-test persistidos. Un evento tecnico no es una venta.",
    }


@router.get("/health", dependencies=[Depends(get_current_user)])
def tracking_health(db: Session = Depends(get_db)):
    return _tracking_health_payload(db)


@router.get("/health/sync", dependencies=[Depends(require_sync_token)])
def tracking_health_sync(db: Session = Depends(get_db)):
    return _tracking_health_payload(db)


@router.get("/events", dependencies=[Depends(get_current_user)])
def list_events(
    type: Optional[str] = Query(default=None),
    ref: Optional[str] = Query(default=None),
    is_test: Optional[bool] = Query(default=None),
    include_test: bool = Query(default=False),
    limit: int = Query(default=200, le=1000),
    db: Session = Depends(get_db),
):
    q = db.query(TrackingEvent)
    if type:
        q = q.filter(TrackingEvent.type == type)
    if ref:
        q = q.filter(TrackingEvent.ref == ref)
    if is_test is not None:
        q = q.filter(TrackingEvent.is_test == is_test)
    elif not include_test:
        q = q.filter(TrackingEvent.is_test == False)  # noqa: E712
    rows = q.order_by(TrackingEvent.received_at.desc()).limit(limit).all()
    return {"items": [r.to_dict() for r in rows], "count": len(rows)}


@router.get("/funnel", dependencies=[Depends(get_current_user)])
def funnel_summary(db: Session = Depends(get_db)):
    rows = db.query(TrackingEvent).filter(TrackingEvent.is_test == False).all()  # noqa: E712
    counts: Dict[str, int] = {t: 0 for t, _ in FUNNEL_ORDER if t != "opportunity_created"}
    for r in rows:
        counts[r.type] = counts.get(r.type, 0) + 1
    opp_total = db.query(CommercialOpportunity).filter(
        (CommercialOpportunity.record_type == "sales_opportunity")
        | (CommercialOpportunity.record_type.is_(None))
    ).count()
    linked = db.query(CommercialOpportunity).filter(CommercialOpportunity.tracking_ref.isnot(None)).count()
    counts["opportunity_created"] = linked
    chain = [{"event": ev, "label": label, "count": counts.get(ev, 0)} for ev, label in FUNNEL_ORDER]
    return {
        "chain": chain,
        "verified_events": len(rows),
        "sales_opportunities": opp_total,
        "opportunities_linked_to_ref": linked,
        "test_events_excluded": db.query(TrackingEvent).filter(TrackingEvent.is_test == True).count(),  # noqa: E712
        "note": "Conteos verificados y no-test. Un evento tecnico no es una venta; opportunity_created cuenta oportunidades de venta con tracking_ref capturado.",
    }
