"""Tests v6.3 - Commercial pipeline opportunities without mandatory contact data."""

import pytest


def _create(client, auth_headers, **payload):
    return client.post("/api/v1/commercial/opportunities", headers=auth_headers, json=payload)


def test_create_opportunity_without_contact(client, auth_headers):
    res = _create(client, auth_headers, client_ref="Ramon", business_unit="MARKET_IMPRESIONES",
                  product_service="kit conversion i3200/XP600", source="owner_declared",
                  verification_level="OWNER_DECLARED")
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["client_ref"] == "Ramon"
    assert body["stage"] == "NEW_INQUIRY"
    assert body["phone"] is None and body["email"] is None
    assert body["verification_level"] == "OWNER_DECLARED"
    assert body["attribution"]["status"] == "UNKNOWN"
    assert body["internal_code"]
    assert body["stage_history"][0]["stage"] == "NEW_INQUIRY"


def test_get_by_id_and_code_and_list(client, auth_headers):
    created = _create(client, auth_headers, client_ref="Javier Gonzalez / Pelagic",
                      business_unit="MARKET_IMPRESIONES", product_service="ecosolvente 1.6 m",
                      verification_level="OWNER_DECLARED").json()
    by_id = client.get(f"/api/v1/commercial/opportunities/{created['id']}", headers=auth_headers)
    assert by_id.status_code == 200
    by_code = client.get(f"/api/v1/commercial/opportunities/{created['internal_code']}", headers=auth_headers)
    assert by_code.status_code == 200
    lst = client.get("/api/v1/commercial/opportunities?business_unit=MARKET_IMPRESIONES", headers=auth_headers)
    assert lst.status_code == 200
    assert lst.json()["count"] >= 1


def test_update_stage_and_retrieve(client, auth_headers):
    created = _create(client, auth_headers, client_ref="Consulta manual 1", business_unit="MARKET_IMPRESIONES").json()
    upd = client.patch(f"/api/v1/commercial/opportunities/{created['id']}", headers=auth_headers,
                       json={"stage": "CONTACTED", "next_action": "Llamar", "phone": "+595000000000"})
    assert upd.status_code == 200, upd.text
    body = upd.json()
    assert body["stage"] == "CONTACTED"
    assert body["phone"] == "+595000000000"
    assert len(body["stage_history"]) == 2
    assert body["stage_history"][1]["from"] == "NEW_INQUIRY"
    got = client.get(f"/api/v1/commercial/opportunities/{created['id']}", headers=auth_headers).json()
    assert got["stage"] == "CONTACTED"
    assert got["next_action"] == "Llamar"


def test_invalid_stage_rejected(client, auth_headers):
    res = _create(client, auth_headers, client_ref="X", stage="NOT_A_STAGE")
    assert res.status_code == 422
    created = _create(client, auth_headers, client_ref="X").json()
    upd = client.patch(f"/api/v1/commercial/opportunities/{created['id']}", headers=auth_headers, json={"stage": "BAD"})
    assert upd.status_code == 422


def test_duplicate_internal_code_conflict(client, auth_headers):
    r1 = _create(client, auth_headers, internal_code="OPP-V62-001", client_ref="A")
    assert r1.status_code == 201
    r2 = _create(client, auth_headers, internal_code="OPP-V62-001", client_ref="B")
    assert r2.status_code == 409


def test_evidence_and_pipeline_summary(client, auth_headers):
    created = _create(client, auth_headers, client_ref="Walter", business_unit="MARKET_IMPRESIONES",
                      value_potential=2500000, probability=40).json()
    ev = client.post(f"/api/v1/commercial/opportunities/{created['id']}/evidence", headers=auth_headers,
                     json={"kind": "note", "content": "Cliente historico reportado por owner", "source": "owner"})
    assert ev.status_code == 200
    assert len(ev.json()["evidence"]) == 1
    summ = client.get("/api/v1/commercial/pipeline/summary", headers=auth_headers)
    assert summ.status_code == 200
    s = summ.json()
    assert s["total"] >= 1
    assert "NEW_INQUIRY" in s["by_stage"]
    assert s["by_business_unit"]["MARKET_IMPRESIONES"]["count"] >= 1


def test_requires_auth(client):
    r = client.get("/api/v1/commercial/opportunities")
    assert r.status_code in (401, 403)
