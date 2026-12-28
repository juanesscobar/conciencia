"""Isolated PostgreSQL staging validation for the secured lead intake (V2.4).

Synthetic contacts only. Requires an isolated PostgreSQL database provided via
DATABASE_URL (e.g. a throwaway local cluster on port 55432).
"""

import concurrent.futures
import json
import os
import sys
import uuid
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@127.0.0.1:55432/intake_staging")
os.environ["LEADS_INTAKE_TOKEN"] = "pg-staging-token-0123456789"
os.environ["LEADS_INTAKE_RATE_LIMIT_PER_MIN"] = "50"

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine, SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.leadhunter.models import Lead  # noqa: E402
from app.models.commercial_opportunity import CommercialOpportunity  # noqa: E402

TOKEN = os.environ["LEADS_INTAKE_TOKEN"]
HDR = {"X-Intake-Token": TOKEN}


def payload(**kw):
    base = {
        "company": "PG Synthetic Co",
        "contact_name": "PG Synthetic Contact",
        "email": "pg-staging@qa-intake.conciencia.software",
        "phone": "+595000000000",
        "industry": "Software a medida",
        "notes": "Synthetic PG staging probe",
        "consent": True,
        "idempotency_key": "pg-idem-" + uuid.uuid4().hex[:12],
        "locale": "es",
        "landing": "/crecer",
        "need": "Software a medida",
        "attribution": {"utm_source": "meta", "utm_campaign": "v24-pg"},
        "metadata": {"source": "conciencia", "channel": "conciencia-web"},
    }
    base.update(kw)
    return base


def main():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    client = TestClient(app)
    out = {}

    # 1. auth
    r_no = client.post("/api/v1/leads/intake", json=payload())
    r_bad = client.post("/api/v1/leads/intake", json=payload(), headers={"X-Intake-Token": "wrong"})
    out["auth"] = {"no_token": r_no.status_code, "wrong_token": r_bad.status_code}

    # 2. consent
    p = payload(); p.pop("consent")
    r_consent = client.post("/api/v1/leads/intake", json=p, headers=HDR)
    out["consent_missing_status"] = r_consent.status_code

    # 3. valid lead -> lead + commercial opportunity + metadata
    p1 = payload(idempotency_key="pg-valid-0001")
    r1 = client.post("/api/v1/leads/intake", json=p1, headers=HDR)
    out["valid_status"] = r1.status_code
    out["valid_receipt"] = r1.json()
    with SessionLocal() as db:
        lead = db.query(Lead).filter(Lead.idempotency_key == "pg-valid-0001").first()
        opp = db.query(CommercialOpportunity).filter(CommercialOpportunity.lead_id == lead.id).first() if lead else None
        out["persisted"] = {
            "lead_found": lead is not None,
            "email_normalized": lead.email if lead else None,
            "consent": bool(lead.consent) if lead else None,
            "locale": (lead.meta or {}).get("locale") if lead else None,
            "landing": (lead.meta or {}).get("landing") if lead else None,
            "attribution": (lead.meta or {}).get("attribution") if lead else None,
            "opportunity_found": opp is not None,
            "opportunity_stage": opp.stage if opp else None,
            "opportunity_lead_id_matches": (opp.lead_id == lead.id) if (opp and lead) else None,
        }

    # 4. concurrent duplicate requests (same idempotency key)
    p_conc = payload(idempotency_key="pg-concurrent-0001")

    def post_once(_):
        return client.post("/api/v1/leads/intake", json=p_conc, headers=HDR).status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        statuses = list(ex.map(post_once, range(6)))
    with SessionLocal() as db:
        leads = db.query(Lead).filter(Lead.idempotency_key == "pg-concurrent-0001").all()
        opps = db.query(CommercialOpportunity).filter(CommercialOpportunity.lead_id.in_([l.id for l in leads])).all() if leads else []
    out["concurrent_duplicates"] = {
        "statuses": statuses,
        "lead_rows": len(leads),
        "opportunity_rows": len(opps),
    }

    # 5. durable rate limit (5/min per IP)
    os.environ["LEADS_INTAKE_RATE_LIMIT_PER_MIN"] = "5"
    ip = "203.0.113.77"
    statuses_rl = []
    for i in range(6):
        pr = payload(idempotency_key=f"pg-rate-{i:04d}")
        rr = client.post("/api/v1/leads/intake", json=pr, headers={**HDR, "X-Forwarded-For": ip})
        statuses_rl.append(rr.status_code)
    out["rate_limit"] = {"statuses": statuses_rl, "retry_after": rr.headers.get("Retry-After")}
    os.environ["LEADS_INTAKE_RATE_LIMIT_PER_MIN"] = "50"

    # 6. persistence failure -> 503
    key_fail = "pg-fail-0001"

    def broken_commit(self):
        raise OperationalError("db down", {}, Exception("connection lost"))

    with patch.object(Session, "commit", broken_commit):
        r_fail = client.post("/api/v1/leads/intake", json=payload(idempotency_key=key_fail), headers=HDR)
    out["persistence_failure"] = {"status": r_fail.status_code, "body": r_fail.json()}
    with SessionLocal() as db:
        out["persistence_failure"]["lead_created"] = (
            db.query(Lead).filter(Lead.idempotency_key == key_fail).first() is not None
        )

    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
