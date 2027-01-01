"""Update 3.7 tests: manifest export/import reliability, backup recovery, deterministic workspace audit mission."""

import json
import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

import cli as cli_module
from app.services import backup_service, scheduler_service, workspace_manifest, workspace_registry
from cli import app

runner = CliRunner()


def _root(tmp_path, name="proj"):
    d = tmp_path / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text("hello\n", encoding="utf-8")
    return d


def test_export_sections_without_projects_prints_ok(db, tmp_path):
    workspace_registry.add_root(db, _root(tmp_path))
    out = tmp_path / "m.json"
    res = runner.invoke(app, ["workspace", "export", "--sections", "settings", "--out", str(out)])
    assert res.exit_code == 0, res.stdout
    assert "KeyError" not in res.stdout
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "projects" not in data["payload"]


def test_manifest_meta_limits_and_harnesses(db, tmp_path):
    workspace_registry.add_root(db, _root(tmp_path))
    man = workspace_manifest.build_manifest(db)
    payload = man["payload"]
    assert "harnesses" in payload
    assert payload["meta"]["export_limits"]["missions"] == 100
    assert "truncated" in payload["meta"]


def _v2(payload):
    man = {"manifest_version": 2, "kind": workspace_manifest.MANIFEST_KIND, "generated_at": "x",
           "generator": "t", "secrets_excluded": True, "payload": payload}
    man["checksum"] = workspace_manifest.checksum(payload)
    return man


def test_manifest_import_real_sections_and_safety(db):
    from app.models.connect import Schedule
    from app.models.deliverable import Deliverable
    from app.models.mission import Mission

    payload = {
        "workspaces": [], "projects": [], "settings": {}, "context_packs": [], "agents": [], "workflows": [],
        "missions": [{"name": "Imported Mission", "objective": "from manifest", "type": "research",
                      "status": "running", "outcome": {}}],
        "deliverables": [{"title": "Imported Report", "description": "d", "type": "report",
                          "status": "final", "external_id": "abc123", "url": None}],
        "schedules": [{"name": "nightly scan", "kind": "workspace.rescan", "interval_minutes": 30}],
    }
    man = _v2(payload)
    prev = workspace_manifest.import_manifest(db, man, apply=False)
    assert prev["applied"] is False
    assert "Imported Mission" in prev["missions"]["new"]
    assert "nightly scan" in prev["schedules"]["new"]

    applied = workspace_manifest.import_manifest(db, man, apply=True)
    assert applied["created"]["missions"] == 1
    assert applied["created"]["deliverables"] == 1
    assert applied["created"]["schedules"] == 1

    mission = db.query(Mission).filter(Mission.name == "Imported Mission").first()
    assert mission is not None
    assert mission.status == "draft"  # imported running mission is NOT auto-runnable
    assert (mission.budget or {}) == {} and (mission.approval_policy or {}) == {}
    sched = db.query(Schedule).filter(Schedule.name == "nightly scan").first()
    assert sched is not None and sched.paused is True and sched.enabled is False
    assert db.query(Deliverable).filter(Deliverable.title == "Imported Report").count() == 1

    again = workspace_manifest.import_manifest(db, man, apply=True)
    assert again["created"]["missions"] == 0
    assert "Imported Mission" in again["missions"]["existing"]


def _make_sqlite_db(path: Path):
    con = sqlite3.connect(str(path))
    con.execute("create table workspace_roots (id text primary key, label text)")
    con.execute("create table settings (key text primary key, value text)")
    con.execute("create table missions (id text primary key, name text)")
    con.execute("create table local_devices (id text primary key, fingerprint text)")
    con.execute("insert into workspace_roots values ('r1','proj')")
    con.execute("insert into settings values ('LLM_PROVIDER','simulated')")
    con.execute("insert into settings values ('GITHUB_TOKEN','ghp_" + "SYNTHETIC0000000000000000000000')")
    con.execute("insert into local_devices values ('d1','fp')")
    con.commit()
    con.close()


def test_portable_backup_strips_identity_and_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    db_file = tmp_path / "data.db"
    _make_sqlite_db(db_file)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.as_posix())
    meta = backup_service.create_backup(str(db_file), portable=True)
    assert meta["portable"] is True
    assert meta["stripped"].get("local_devices", 0) == 1
    assert meta["stripped"].get("settings", 0) >= 1
    con = sqlite3.connect(str(backup_service.backups_dir() / meta["file"]))
    keys = {r[0] for r in con.execute("select key from settings").fetchall()}
    devices = con.execute("select count(*) from local_devices").fetchone()[0]
    con.close()
    assert "GITHUB_TOKEN" not in keys and "LLM_PROVIDER" in keys
    assert devices == 0


def test_include_reports_and_encrypted_backup(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    db_file = tmp_path / "data.db"
    _make_sqlite_db(db_file)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.as_posix())
    rdir = tmp_path / "home" / "reports"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "workspace-audit-1.json").write_text(json.dumps({"k": 1}), encoding="utf-8")

    meta = backup_service.create_backup(str(db_file), include_reports=True, passphrase="pass-123")
    assert meta["encrypted"] is True
    assert meta["reports"]["count"] == 1
    assert meta["file"].endswith(".enc")

    assert backup_service.verify_backup(meta["id"], passphrase="pass-123")["ok"] is True
    assert backup_service.verify_backup(meta["id"])["ok"] is False
    assert backup_service.verify_backup(meta["id"], passphrase="wrong")["ok"] is False

    res = backup_service.restore_apply(meta["id"], passphrase="pass-123")
    assert res["applied"] is True


def test_workspace_audit_mission_deterministic(db, tmp_path, monkeypatch):
    from app.models.deliverable import Deliverable
    from app.models.mission import Mission

    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    root = _root(tmp_path)
    workspace_registry.add_root(db, root)
    ws_root = workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"])
    workspace_registry.scan_root(db, ws_root)

    res = runner.invoke(app, ["workspace", "audit", "--json"])
    assert res.exit_code == 0, res.stdout + (res.stderr or "")
    data = json.loads(res.stdout)
    assert data["mission"]["type"] == "workspace-audit"
    assert data["mission"]["status"] == "completed"
    assert data["run"]["status"] == "completed"
    assert data["deliverable"] is not None
    mission = db.query(Mission).filter(Mission.type == "workspace-audit").first()
    assert mission is not None and mission.status == "completed"
    assert float((mission.budget or {}).get("cost", 0) or 0) == 0
    d = db.query(Deliverable).first()
    assert d is not None
