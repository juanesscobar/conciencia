"""Connect foundation (device identity, workspace policy, sync preview) + scheduler tests (v0.7.0b1)."""

import json

import pytest
from typer.testing import CliRunner

from app.services import device_identity, scheduler_service, workspace_manifest, workspace_registry
from cli import app

runner = CliRunner()


def _root(db, tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "a.md").write_text("hello", encoding="utf-8")
    return workspace_registry.add_root(db, folder)


def test_device_identity_ensure_list_revoke(db):
    d1 = device_identity.ensure_device(db)
    assert d1["created"] is True and len(d1["fingerprint"]) == 32
    d2 = device_identity.ensure_device(db)
    assert d2["created"] is False and d2["id"] == d1["id"]
    assert len(device_identity.list_devices(db)) == 1
    rev = device_identity.revoke_device(db)
    assert rev["active"] is False
    assert device_identity.list_devices(db) == []
    d3 = device_identity.ensure_device(db)
    assert d3["id"] != d1["id"]


def test_workspace_uid_policy_and_set_policy(db, tmp_path):
    r = _root(db, tmp_path)
    assert r.get("uid") and len(r["uid"]) == 32
    assert r["policy"] == "local-only"
    row = workspace_registry.set_policy(db, r["short_id"], "synchronized")
    assert row["policy"] == "synchronized"
    with pytest.raises(ValueError):
        workspace_registry.set_policy(db, r["short_id"], "bogus")


def test_manifest_includes_uid_and_policy(db, tmp_path):
    r = _root(db, tmp_path)
    m = workspace_manifest.build_manifest(db)
    ws = m["payload"]["workspaces"][0]
    assert ws["uid"] == r["uid"] and ws["policy"] == "local-only"


def test_connect_cli_status_devices_logout(db):
    res = runner.invoke(app, ["connect", "status", "--json"])
    assert res.exit_code == 0, res.stdout
    assert json.loads(res.stdout)["remote"]["status"] == "not_available"
    dev = runner.invoke(app, ["connect", "devices", "--json"])
    assert dev.exit_code == 0 and json.loads(dev.stdout)["devices"]
    out = runner.invoke(app, ["connect", "logout", "--json"])
    assert out.exit_code == 0
    login = runner.invoke(app, ["connect", "login"])
    assert login.exit_code == 1 and "not available" in login.stdout.lower()


def test_sync_preview_local_only(db, tmp_path):
    _root(db, tmp_path)
    res = runner.invoke(app, ["sync", "preview", "--json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    assert data["uploaded"] is False and data["remote"] == "not_configured"
    assert "file contents" in data["never_uploaded_by_default"]
    assert data["counts"]["workspaces"] >= 1


def test_schedule_lifecycle(db, tmp_path):
    _root(db, tmp_path)
    add = scheduler_service.create_schedule(db, kind="workspace.maintenance", interval_minutes=30)
    ref = add["ref"]
    with pytest.raises(ValueError):
        scheduler_service.create_schedule(db, kind="rm -rf /", interval_minutes=30)
    run = scheduler_service.run_schedule(db, ref)
    assert run["status"] == "completed"
    entry = run["stats"]["roots"][0]
    assert "scan" in entry and "doctor_state" in entry
    assert run["stats"]["deterministic"] is True and run["stats"]["external_calls"] == 0
    run2 = scheduler_service.run_schedule(db, ref)
    scan2 = run2["stats"]["roots"][0]["scan"]
    assert scan2["reused"] >= 1 and scan2.get("new", 0) == 0
    assert scheduler_service.pause_schedule(db, ref)["paused"] is True
    with pytest.raises(ValueError):
        scheduler_service.run_schedule(db, ref)
    assert scheduler_service.resume_schedule(db, ref)["paused"] is False
    hist = scheduler_service.history(db)
    assert len(hist) >= 2
    assert scheduler_service.remove_schedule(db, ref)["removed"] is True


def test_schedule_cli_run_and_history(db, tmp_path):
    _root(db, tmp_path)
    add = runner.invoke(app, ["schedule", "add", "--every", "30", "--json"])
    assert add.exit_code == 0, add.stdout
    ref = json.loads(add.stdout)["ref"]
    run = runner.invoke(app, ["schedule", "run", ref, "--json"])
    assert run.exit_code == 0, run.stdout
    assert json.loads(run.stdout)["status"] == "completed"
    hist = runner.invoke(app, ["schedule", "history", "--json"])
    assert hist.exit_code == 0 and json.loads(hist.stdout)
