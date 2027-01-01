"""Update 3.6 tests: terminal UX, manifest v2, backup/restore, deterministic workspace audit."""

import json
import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

from app.services import backup_service, scheduler_service, workspace_intelligence, workspace_manifest, workspace_registry
from cli import app

runner = CliRunner()


def _root(tmp_path, name="proj"):
    d = tmp_path / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text("x\n", encoding="utf-8")
    return d


def _make_sqlite_db(path: Path):
    con = sqlite3.connect(str(path))
    con.execute("create table workspace_roots (id text primary key, label text)")
    con.execute("create table settings (key text primary key, value text)")
    con.execute("create table missions (id text primary key, name text)")
    con.execute("insert into workspace_roots values ('r1','proj')")
    con.commit()
    con.close()


def test_alias_normalization_maps_renamed_repo():
    assert workspace_intelligence.normalize_remote("https://github.com/juanesscobar/mission-control.git") == "github.com/juanesscobar/conciencia"
    assert workspace_intelligence.normalize_remote("git@github.com:juanesscobar/Mission-Control.git") == "github.com/juanesscobar/conciencia"


def test_insights_reports_duplicates_total(db, tmp_path):
    workspace_registry.add_root(db, _root(tmp_path, "a"))
    workspace_registry.add_root(db, _root(tmp_path, "b"))
    for r in workspace_registry.list_roots(db):
        workspace_registry.scan_root(db, workspace_registry.find_root(db, r["short_id"]))
    res = workspace_intelligence.workspace_insights(db)
    assert res["observed"]["duplicates_total"] >= 1


def test_home_ui_and_json(db, tmp_path):
    workspace_registry.add_root(db, _root(tmp_path))
    json_res = runner.invoke(app, ["home", "--json"])
    assert json_res.exit_code == 0, json_res.stdout
    data = json.loads(json_res.stdout)
    assert "context_packs" in data and data["deterministic"] is True
    human = runner.invoke(app, ["home"])
    assert human.exit_code == 0, human.stdout
    assert "conciencia home" in human.stdout.lower()
    assert "Workspaces" in human.stdout


def test_manifest_v2_sections_and_text_redaction(db, tmp_path):
    from app.models.mission import Mission

    workspace_registry.add_root(db, _root(tmp_path))
    db.add(Mission(name="m", objective="use token ghp_" + "SYNTHETICTOKEN0000000000000000",
                   type="research", status="draft"))
    db.commit()
    man = workspace_manifest.build_manifest(db)
    assert man["manifest_version"] == 2
    payload = man["payload"]
    for sec in ("missions", "deliverables", "schedules", "meta"):
        assert sec in payload
    assert "ghp_SYNTHETIC" not in json.dumps(payload)
    assert payload["meta"]["caches_excluded"]


def test_manifest_sections_filter_and_v1_compat(db, tmp_path):
    workspace_registry.add_root(db, _root(tmp_path))
    m = workspace_manifest.build_manifest(db)
    filtered = workspace_manifest.filter_sections(m, ["projects"])
    assert set(filtered["payload"]) <= {"projects", "meta"}
    v1 = {"manifest_version": 1, "kind": workspace_manifest.MANIFEST_KIND, "generated_at": "x", "generator": "t",
          "secrets_excluded": True,
          "payload": {"projects": [], "workspaces": [], "settings": {}, "context_packs": [], "agents": [], "workflows": []}}
    v1["checksum"] = workspace_manifest.checksum(v1["payload"])
    plan = workspace_manifest.preview_import(db, v1)
    assert plan["applied"] is False


def test_manifest_import_remap_paths(db, tmp_path):
    old = tmp_path / "old-place" / "proj"
    new = tmp_path / "new-place" / "proj"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (new / "README.md").write_text("x", encoding="utf-8")
    manifest = {"manifest_version": 2, "kind": workspace_manifest.MANIFEST_KIND, "generated_at": "x",
                "generator": "t", "secrets_excluded": True,
                "payload": {"workspaces": [{"label": "proj", "kind": "folder", "path": str(old),
                                            "active": True, "exclude_globs": []}],
                            "projects": [], "settings": {}, "context_packs": [], "agents": [],
                            "workflows": [], "missions": [], "deliverables": [], "schedules": []}}
    manifest["checksum"] = workspace_manifest.checksum(manifest["payload"])
    remap = {str(tmp_path / "old-place"): str(tmp_path / "new-place")}
    prev = workspace_manifest.import_manifest(db, manifest, apply=False, remap=remap)
    assert prev["applied"] is False
    applied = workspace_manifest.import_manifest(db, manifest, apply=True, remap=remap)
    assert applied["created"]["workspaces"] == 1
    roots = workspace_registry.list_roots(db)
    assert Path(roots[0]["path"]).resolve() == new.resolve()


def test_backup_create_verify_restore_cycle(tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    db_file = tmp_path / "data.db"
    _make_sqlite_db(db_file)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.as_posix())
    meta = backup_service.create_backup(str(db_file))
    assert meta["sha256"] and meta["counts"]["workspace_roots"] == 1
    assert backup_service.list_backups()[0]["id"] == meta["id"]
    assert backup_service.verify_backup(meta["id"])["ok"] is True
    con = sqlite3.connect(str(db_file))
    con.execute("insert into workspace_roots values ('r2','second')")
    con.commit()
    con.close()
    prev = backup_service.restore_preview(meta["id"])
    assert prev["applied"] is False and prev["current_counts"]["workspace_roots"] == 2
    res = backup_service.restore_apply(meta["id"])
    assert res["applied"] is True and res.get("safety_backup")
    con = sqlite3.connect(str(db_file))
    n = con.execute("select count(*) from workspace_roots").fetchone()[0]
    con.close()
    assert n == 1


def test_backup_tamper_detected(tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    db_file = tmp_path / "data.db"
    _make_sqlite_db(db_file)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.as_posix())
    meta = backup_service.create_backup(str(db_file))
    (backup_service.backups_dir() / meta["file"]).write_bytes(b"corrupted")
    assert backup_service.verify_backup(meta["id"])["ok"] is False
    with pytest.raises(ValueError):
        backup_service.restore_apply(meta["id"])


def test_workspace_audit_schedule_produces_real_deliverable(db, tmp_path, monkeypatch):
    from app.models.deliverable import Deliverable

    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    workspace_registry.add_root(db, _root(tmp_path))
    add = scheduler_service.create_schedule(db, kind="workspace.audit", interval_minutes=60)
    run = scheduler_service.run_schedule(db, add["ref"])
    assert run["status"] == "completed"
    audit = run["stats"]["audit"]
    assert audit["digest"].startswith("sha256:") and audit["deliverable_id"]
    assert run["stats"]["cost_llm_usd"] == 0.0 and run["stats"]["simulated"] is False
    d = db.query(Deliverable).first()
    assert d is not None and d.external_id == audit["digest"].split(":")[1][:16]
    assert Path(audit["report_path"]).is_file()


def test_period_key_unique_transactional(db, tmp_path):
    workspace_registry.add_root(db, _root(tmp_path))
    add = scheduler_service.create_schedule(db, kind="workspace.rescan", interval_minutes=60)
    scheduler_service.run_schedule(db, add["ref"], period_key="fixed-period")
    with pytest.raises(ValueError, match="already_ran_period"):
        scheduler_service.run_schedule(db, add["ref"], period_key="fixed-period")
