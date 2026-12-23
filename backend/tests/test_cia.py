"""CIA read-only API tests (v10.1)."""

from app.modules.leadhunter.models import Lead


def seed_leads(db):
    db.add_all([
        Lead(company="Acme PY", email="a@acme.com", industry="comercio", region="Asuncion", score=80),
        Lead(company="Acme PY", phone="+595981111111", industry="comercio", region="Asuncion", score=70),
        Lead(company="Clinica Sur", website="https://clinicasur.com.py", industry="salud", region="Lambare", score=60),
        Lead(company="Sin Contacto", industry="otro", score=10),
    ])
    db.commit()


def test_cia_overview_counts(client, db, auth_headers):
    seed_leads(db)
    res = client.get("/api/v1/cia/overview", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["read_only"] is True
    assert body["leadhunter"]["total"] == 4
    assert body["leadhunter"]["with_contact"] == 3
    assert body["leadhunter"]["without_contact"] == 1
    assert body["leadhunter"]["unique_companies"] == 3
    assert "meta" in body


def test_cia_leadhunter_pagination(client, db, auth_headers):
    seed_leads(db)
    res = client.get("/api/v1/cia/leadhunter?limit=2&offset=0", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 4
    assert len(body["items"]) == 2
    assert body["items"][0]["score"] >= body["items"][1]["score"]


def test_cia_campaigns_is_read_only(client, auth_headers):
    res = client.get("/api/v1/cia/campaigns", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "meta_snapshot"
    assert "available" in body
    if body["available"]:
        assert body["campaign_count"] >= 1
        assert "account" in body
