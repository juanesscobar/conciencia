"""Tests v6.5 - sync_tracking_kv, lock, pending, estado y health de tracking."""
import json
import pathlib
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import sync_tracking_kv as sync  # noqa: E402
import app.routers.tracking as tracking_router  # noqa: E402


def _event(eid, etype="landing_view", ref="MC-ABC123-XY9Z", **extra):
    base = {"event_id": eid, "type": etype, "ref": ref, "metadata": {}}
    base.update(extra)
    return base


def test_skip_test_and_dedupe(monkeypatch, tmp_path):
    calls = []

    def fake_post(base_url, auth_value, events, timeout=20):
        calls.append(events)
        return {"ok": True, "inserted": len(events), "duplicates": 0, "rejected": []}

    monkeypatch.setattr(sync, "post_events", fake_post)
    events = [
        _event("e1"),
        _event("e1"),
        _event("e_test", ref="MC-TEST01-AB12", metadata={"test": True}),
    ]
    result = sync.run_sync(
        base_url="http://test", auth_value="x", events=events,
        state_path=tmp_path / "state.json", lock_path=tmp_path / "lock",
    )
    assert result["ok"] is True
    assert result["inserted"] == 1
    assert result["test_skipped"] == 1
    assert calls and len(calls[0]) == 1
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["pending_count"] == 0
    assert state["last_success_at"]
    assert state["totals"]["test_skipped"] == 1


def test_pending_on_transient_failure_and_recovery(monkeypatch, tmp_path):
    state_path = tmp_path / "state.json"
    lock_path = tmp_path / "lock"

    def fail_post(*args, **kwargs):
        raise sync.SyncTransientError("network down")

    monkeypatch.setattr(sync, "post_events", fail_post)
    r1 = sync.run_sync(base_url="http://test", auth_value="x", events=[_event("e1")],
                       state_path=state_path, lock_path=lock_path)
    assert r1["ok"] is False and r1["pending_count"] == 1
    state = json.loads(state_path.read_text())
    assert state["pending_events"][0]["event_id"] == "e1"
    assert state["consecutive_failures"] == 1

    def ok_post(base_url, auth_value, events, timeout=20):
        return {"ok": True, "inserted": len(events), "duplicates": 0, "rejected": []}

    monkeypatch.setattr(sync, "post_events", ok_post)
    r2 = sync.run_sync(base_url="http://test", auth_value="x", events=[], state_path=state_path, lock_path=lock_path)
    assert r2["ok"] is True and r2["inserted"] == 1
    state = json.loads(state_path.read_text())
    assert state["pending_events"] == []
    assert state["consecutive_failures"] == 0


def test_auth_failure_does_not_loop(monkeypatch, tmp_path):
    def reject(*args, **kwargs):
        raise sync.SyncAuthError("HTTP 403 autenticacion rechazada")

    monkeypatch.setattr(sync, "post_events", reject)
    r = sync.run_sync(base_url="http://test", auth_value="bad", events=[_event("e1")],
                      state_path=tmp_path / "state.json", lock_path=tmp_path / "lock")
    assert r["ok"] is False and r.get("auth_required") is True
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["auth"]["last_error"].startswith("HTTP 403")
    assert state["pending_count"] == 1


def test_lock_prevents_simultaneous_run(monkeypatch, tmp_path):
    lock_path = tmp_path / "lock"
    lock = sync.SyncLock(lock_path, stale_seconds=900)
    assert lock.acquire() is True
    try:
        r = sync.run_sync(base_url="http://test", auth_value="x", events=[_event("e1")],
                          state_path=tmp_path / "state.json", lock_path=lock_path)
        assert r.get("skipped") is True and r.get("reason") == "sync_already_running"
    finally:
        lock.release()


def test_health_endpoint_reports_events_and_sync_state(client, auth_headers, monkeypatch, tmp_path):
    monkeypatch.setenv("TRACKING_SYNC_TOKEN", "test-sync-token")
    state_file = tmp_path / ".tracking_sync_state.json"
    state_file.write_text(json.dumps({
        "last_success_at": "2026-12-22T12:00:00+00:00",
        "last_attempt_at": "2026-12-22T12:00:00+00:00",
        "pending_count": 2,
        "last_error": None,
    }), encoding="utf-8")
    monkeypatch.setattr(tracking_router, "SYNC_STATE_FILE", state_file)
    r = client.post("/api/v1/tracking/ingest", headers={"X-Sync-Token": "test-sync-token"}, json={
        "events": [{"event_id": "health_1", "type": "landing_view", "ref": "MC-ABC123-XY9Z", "metadata": {}}],
    })
    assert r.status_code == 200
    h = client.get("/api/v1/tracking/health", headers=auth_headers)
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "RECEIVING_EVENTS"
    assert body["by_type"].get("landing_view", 0) >= 1
    assert body["sync"]["pending_count"] == 2
    # sync token tambien puede consultar salud
    hs = client.get("/api/v1/tracking/health/sync", headers={"X-Sync-Token": "test-sync-token"})
    assert hs.status_code == 200
    # sin credenciales no
    assert client.get("/api/v1/tracking/health/sync").status_code in (403, 503)
