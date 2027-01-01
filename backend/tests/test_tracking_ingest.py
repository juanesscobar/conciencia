"""Tests v6.4 - KV tracking ingestion, funnel, dedupe, TEST exclusion, ref linking."""

import os
import pytest
from app.models.tracking_event import TrackingEvent
from app.models.commercial_opportunity import CommercialOpportunity


SYNC = {"X-Sync-Token": "test-sync-token"}


@pytest.fixture(autouse=True)
def sync_token(monkeypatch):
    monkeypatch.setenv("TRACKING_SYNC_TOKEN", "test-sync-token")


def _ingest(client, events):
    return client.post("/api/v1/tracking/ingest", headers=SYNC, json={"events": events})


def test_ingest_requires_token(client):
    r = client.post("/api/v1/tracking/ingest", json={"events": []})
    assert r.status_code in (403, 503)
    r2 = client.post("/api/v1/tracking/ingest", headers={"X-Sync-Token": "wrong"}, json={"events": []})
    assert r2.status_code == 403


def test_ingest_dedupe_and_test_flag(client, db):
    events = [
        {"event_id": "evt_1", "type": "landing_view", "ref": "MC-ABC123-XY9Z", "metadata": {}, "currency": "PYG"},
        {"event_id": "evt_1", "type": "landing_view", "ref": "MC-ABC123-XY9Z", "metadata": {}},
        {"event_id": "evt_test", "type": "landing_view", "ref": "MC-TEST01-AB12", "metadata": {"test": True}},
        {"event_id": "evt_bad", "type": "nope"},
    ]
    r = _ingest(client, events)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["inserted"] == 2
    assert body["duplicates"] == 1
    assert len(body["rejected"]) == 1
    rows = db.query(TrackingEvent).all()
    assert len(rows) == 2
    test_row = db.query(TrackingEvent).filter(TrackingEvent.event_id == "evt_test").first()
    assert test_row.is_test is True
    real = db.query(TrackingEvent).filter(TrackingEvent.event_id == "evt_1").first()
    assert real.is_test is False
    # second ingest -> all duplicates
    r2 = _ingest(client, events[:1])
    assert r2.json()["duplicates"] == 1 and r2.json()["inserted"] == 0


def test_funnel_excludes_test(client, auth_headers):
    _ingest(client, [
        {"event_id": "e_lv", "type": "landing_view", "ref": "MC-ABC123-XY9Z", "metadata": {}},
        {"event_id": "e_wa", "type": "wa_click", "ref": "MC-ABC123-XY9Z", "metadata": {}},
        {"event_id": "e_t", "type": "wa_click", "ref": "MC-TEST01-AB12", "metadata": {"test": True}},
        {"event_id": "e_s", "type": "sale_confirmed", "ref": "MC-ABC123-XY9Z", "metadata": {"smoke": True}},
    ])
    r = client.get("/api/v1/tracking/funnel", headers=auth_headers)
    assert r.status_code == 200
    s = r.json()
    counts = {c["event"]: c["count"] for c in s["chain"]}
    assert counts["landing_view"] == 1
    assert counts["wa_click"] == 1
    assert counts["sale_confirmed"] == 0
    assert s["test_events_excluded"] == 2
    assert "LandingView" in [c["label"] for c in s["chain"]]


def test_events_list_and_auth(client, auth_headers):
    _ingest(client, [{"event_id": "e_1", "type": "landing_view", "ref": "MC-ABC123-XY9Z", "metadata": {}}])
    assert client.get("/api/v1/tracking/events").status_code in (401, 403)
    r = client.get("/api/v1/tracking/events", headers=auth_headers)
    assert r.status_code == 200 and r.json()["count"] >= 1


def test_opportunity_linked_to_tracking_ref(client, auth_headers, db):
    created = client.post("/api/v1/commercial/opportunities", headers=auth_headers, json={
        "client_ref": "Chequeo E2E", "record_type": "sales_opportunity",
        "business_unit": "MARKET_PERSONALIZADOS",
    }).json()
    upd = client.patch(f"/api/v1/commercial/opportunities/{created['id']}", headers=auth_headers,
                       json={"tracking_ref": "MC-ABC123-XY9Z"})
    assert upd.status_code == 200
    assert upd.json()["tracking_ref"] == "MC-ABC123-XY9Z"
    lst = client.get("/api/v1/commercial/opportunities?ref=MC-ABC123-XY9Z", headers=auth_headers)
    assert lst.status_code == 200
    assert any(i["id"] == created["id"] for i in lst.json()["items"])
    fn = client.get("/api/v1/tracking/funnel", headers=auth_headers).json()
    assert fn["opportunities_linked_to_ref"] >= 1
