"""Tests v8.1 - Action Center aggregation endpoint."""


def test_action_center_shape(client, auth_headers):
    r = client.get("/api/v1/action-center", headers=auth_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "generated_at" in body
    assert body["verification"] == "LOCAL_REAL_DB"
    assert "summary" in body and "items" in body
    assert set(body["indicators"].keys()) == {"tasks", "signals", "approvals"}
    for name, meta in body["indicators"].items():
        assert meta["source"] and meta["timestamp"] and meta["status"] == "live"
    for item in body["items"]:
        assert item["source"] in {"tasks", "signals", "workflow_runs"}
        assert item["verification"] == "LOCAL_REAL_DB"


def test_action_center_requires_auth(client):
    assert client.get("/api/v1/action-center").status_code in (401, 403)
