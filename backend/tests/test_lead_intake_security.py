"""V2.4 â€” Secure lead intake tests (isolated in-memory harness).

Covers: scoped auth, consent, validation/limits, minimal receipt (no PII),
transactional idempotency, CommercialOpportunity association, durable rate limit
and persistence-failure handling.
"""

import pytest
from sqlalchemy.exc import OperationalError

from app.modules.leadhunter.models import Lead, LeadIntakeRateLimit
from app.models.commercial_opportunity import CommercialOpportunity

TOKEN = "test-intake-token-0123456789"


def _payload(**overrides):
    base = {
        "company": "QA Synthetic Co",
        "contact_name": "QA Synthetic Contact",
        "email": "QA-Staging-V24@qa-intake.conciencia.software",
        "phone": "+595000000000",
        "industry": "Software a medida",
        "notes": "Synthetic intake probe",
        "consent": True,
        "idempotency_key": "qa-idem-key-0001",
        "locale": "es",
        "landing": "/crecer",
        "need": "Software a medida",
        "attribution": {"utm_source": "meta", "utm_campaign": "v24"},
        "metadata": {"source": "conciencia", "channel": "conciencia-web"},
    }
    base.update(overrides)
    return base


@pytest.fixture(autouse=True)
def intake_env(monkeypatch):
    monkeypatch.setenv("LEADS_INTAKE_TOKEN", TOKEN)
    monkeypatch.setenv("LEADS_INTAKE_RATE_LIMIT_PER_MIN", "50")


def _post(client, payload, headers=None, token=TOKEN):
    hdrs = {"X-Intake-Token": token} if token is not None else {}
    if headers:
        hdrs.update(headers)
    return client.post("/api/v1/leads/intake", json=payload, headers=hdrs)


def test_intake_requires_scoped_token(client):
    p = _payload()
    assert _post(client, p, token=None).status_code == 401
    assert _post(client, p, token="wrong-token").status_code == 401
    assert client.post("/api/v1/leads/intake", json=p, headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = client.post("/api/v1/leads/intake", json=p, headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.status_code == 201


def test_intake_auth_unconfigured_fails_closed(client, monkeypatch):
    monkeypatch.delenv("LEADS_INTAKE_TOKEN", raising=False)
    res = _post(client, _payload(), token="anything")
    assert res.status_code == 503


def test_intake_requires_consent(client):
    p = _payload()
    p.pop("consent")
    assert _post(client, p).status_code == 422
    assert _post(client, _payload(consent=False)).status_code == 422
    # legacy compatibility: consent accepted from metadata.consent
    legacy = _payload()
    legacy.pop("consent")
    legacy["metadata"] = {**legacy["metadata"], "consent": True}
    assert _post(client, legacy).status_code == 201


def test_intake_validates_and_normalizes_payload(client):
    assert _post(client, _payload(email="not-an-email")).status_code == 422
    assert _post(client, _payload(notes="x" * 4001)).status_code == 422
    assert _post(client, _payload(idempotency_key="bad key!")).status_code == 422
    assert _post(client, _payload(metadata={"blob": "x" * 9000})).status_code == 422
    res = _post(client, _payload(idempotency_key="qa-normalize-0001"))
    assert res.status_code == 201


def test_receipt_has_no_pii_and_persists_lead_and_opportunity(client, db):
    res = _post(client, _payload(idempotency_key="qa-receipt-0001"))
    assert res.status_code == 201
    body = res.json()
    assert set(body.keys()) == {"id", "receipt_id", "status", "duplicate", "opportunity_id"}
    for forbidden in ("email", "phone", "contact_name", "company", "notes", "message"):
        assert forbidden not in body
    assert body["duplicate"] is False
    assert body["receipt_id"] == body["id"]

    lead = db.query(Lead).filter(Lead.idempotency_key == "qa-receipt-0001").first()
    assert lead is not None
    assert lead.email == "qa-staging-v24@qa-intake.conciencia.software"  # normalized lowercase
    assert lead.consent is True
    assert lead.meta.get("locale") == "es"
    assert lead.meta.get("landing") == "/crecer"
    assert lead.meta.get("need") == "Software a medida"
    assert lead.meta.get("attribution", {}).get("utm_source") == "meta"
    assert lead.meta.get("consent") is True

    opp = db.query(CommercialOpportunity).filter(CommercialOpportunity.lead_id == lead.id).first()
    assert opp is not None
    assert opp.stage == "NEW_INQUIRY"
    assert opp.business_unit == "CONCIENCIA"
    assert opp.lead_id == lead.id
    assert opp.attribution.get("utm_campaign") == "v24"
    assert body["opportunity_id"] == opp.id


def test_idempotency_returns_same_receipt_and_creates_once(client, db):
    p = _payload(idempotency_key="qa-idem-dup-0001")
    r1 = _post(client, p)
    r2 = _post(client, p)
    assert r1.status_code == 201
    assert r2.status_code == 200
    assert r2.json()["duplicate"] is True
    assert r2.json()["id"] == r1.json()["id"]
    assert r2.json()["opportunity_id"] == r1.json()["opportunity_id"]
    leads = db.query(Lead).filter(Lead.idempotency_key == "qa-idem-dup-0001").all()
    assert len(leads) == 1
    opps = db.query(CommercialOpportunity).filter(CommercialOpportunity.lead_id == leads[0].id).all()
    assert len(opps) == 1


def test_rate_limit_is_durable_and_returns_429(client, monkeypatch):
    monkeypatch.setenv("LEADS_INTAKE_RATE_LIMIT_PER_MIN", "3")
    for i in range(3):
        r = _post(client, _payload(idempotency_key=f"qa-rate-ok-{i:04d}"))
        assert r.status_code == 201, r.text
    r4 = _post(client, _payload(idempotency_key="qa-rate-blocked-0001"))
    assert r4.status_code == 429
    assert r4.headers.get("Retry-After") == "60"


def test_persistence_failure_returns_503_without_success(client, monkeypatch):
    from sqlalchemy.orm import Session

    original_commit = Session.commit

    def broken_commit(self):
        raise OperationalError("db down", {}, Exception("connection lost"))

    monkeypatch.setattr(Session, "commit", broken_commit)
    res = _post(client, _payload(idempotency_key="qa-fail-0001"))
    monkeypatch.setattr(Session, "commit", original_commit)
    assert res.status_code == 503
    body = res.json()
    assert "email" not in str(body)
    assert body.get("detail") == "intake_unavailable"


def test_tracking_event_created_once_with_opportunity_correlation(client, db):
    from app.models.tracking_event import TrackingEvent

    p = _payload(
        idempotency_key="qa-track-0001",
        email="qa-track@qa-intake.conciencia.software",
    )
    r1 = _post(client, p)
    assert r1.status_code == 201
    body = r1.json()

    ev = db.query(TrackingEvent).filter(
        TrackingEvent.event_id == f"lead_created:{body['id']}"
    ).first()
    assert ev is not None
    assert ev.type == "lead_created"
    assert ev.lead_id == body["id"]
    assert ev.ref == body["opportunity_id"]
    assert (ev.metadata_json or {}).get("opportunity_id") == body["opportunity_id"]
    assert (ev.metadata_json or {}).get("landing") == "/crecer"
    assert (ev.metadata_json or {}).get("locale") == "es"
    assert ev.consent_advertising is False

    # Duplicate request must not create a second tracking event.
    r2 = _post(client, p)
    assert r2.status_code == 200
    count = db.query(TrackingEvent).filter(TrackingEvent.lead_id == body["id"]).count()
    assert count == 1


