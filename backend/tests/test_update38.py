"""Update 3.8 tests: backup security closure (P0) + daily UX / mission continuity (P5)."""

import hashlib
import json
import sqlite3

import pytest
from typer.testing import CliRunner

from app.services import backup_service, workspace_registry
from cli import app

runner = CliRunner()

SECRET_LIKE = "ghp_" + "SYNTHETIC0000000000000000000000"


def _make_db(path):
    con = sqlite3.connect(str(path))
    con.execute("create table workspace_roots (id text primary key, label text)")
    con.execute("create table settings (key text primary key, value text)")
    con.execute("create table missions (id text primary key, name text, description text)")
    con.execute("create table local_devices (id text primary key, fingerprint text)")
    con.execute("create table schedules (id text primary key, name text, paused integer, enabled integer)")
    con.execute("create table action_authorizations (id text primary key, status text)")
    con.execute("create table budget_reservations (id text primary key, status text)")
    con.execute("create table execution_intents (id text primary key, status text)")
    con.execute("insert into workspace_roots values ('r1','proj')")
    con.execute("insert into settings values ('LLM_PROVIDER','simulated')")
    con.execute("insert into settings values ('GITHUB_TOKEN', ?)", (SECRET_LIKE,))
    con.execute("insert into local_devices values ('d1','fp')")
    con.execute("insert into missions values ('m1','Audit', ?)", ("leaked " + SECRET_LIKE,))
    con.execute("insert into schedules values ('s1','nightly',0,1)")
    con.execute("insert into action_authorizations values ('a1','active')")
    con.execute("insert into budget_reservations values ('b1','reserved')")
    con.execute("insert into execution_intents values ('e1','pending')")
    con.commit()
    con.close()


def _setup(tmp_path, monkeypatch, with_report=False, report_body=None):
    pytest.importorskip("cryptography")
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    db_file = tmp_path / "data.db"
    _make_db(db_file)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.as_posix())
    if with_report:
        rdir = tmp_path / "home" / "reports"
        rdir.mkdir(parents=True, exist_ok=True)
        body = report_body if report_body is not None else json.dumps({"kind": "workspace.audit", "n": 1})
        (rdir / "workspace-audit-1.json").write_text(body, encoding="utf-8")
    return db_file


def test_encrypted_bundle_restores_db_and_reports_verified(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch, with_report=True)
    meta = backup_service.create_backup(str(db_file), include_reports=True, passphrase="s3cret-pass")
    assert meta["encrypted"] is True and meta["file"].endswith(".bundle.enc")
    assert meta["reports"]["bundled"] is True
    assert not (backup_service.backups_dir() / (meta["id"] + ".db")).exists()

    # destroy local reports, then restore
    rdir = tmp_path / "home" / "reports"
    (rdir / "workspace-audit-1.json").unlink()
    assert not (rdir / "workspace-audit-1.json").exists()

    res = backup_service.restore_apply(meta["id"], passphrase="s3cret-pass")
    assert res["applied"] is True
    assert "workspace-audit-1.json" in res["reports_restored"]
    restored = (rdir / "workspace-audit-1.json").read_bytes()
    declared = meta["reports"]["files"][0]["sha256"]
    assert hashlib.sha256(restored).hexdigest() == declared


def test_tampered_bundle_and_wrong_passphrase_refused(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), passphrase="ok-pass")
    ref = meta["id"]
    assert backup_service.verify_backup(ref, passphrase="wrong-pass")["ok"] is False
    assert backup_service.verify_backup(ref)["ok"] is False

    blob = backup_service.backups_dir() / meta["file"]
    original = blob.read_bytes()
    blob.write_bytes(original[:-8] + b"TAMPERED")
    res = backup_service.verify_backup(ref, passphrase="ok-pass")
    assert res["ok"] is False
    assert res["checks"]["sha256_matches"] is False
    with pytest.raises(ValueError):
        backup_service.restore_apply(ref, passphrase="ok-pass")
    # tampered restore never touched the live DB
    con = sqlite3.connect(str(db_file))
    assert con.execute("select count(*) from workspace_roots").fetchone()[0] == 1
    con.close()
    blob.write_bytes(original)


def test_encryption_failure_leaves_no_plaintext_or_partial(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)

    def boom(*_a, **_k):
        raise RuntimeError("crypto backend exploded")

    monkeypatch.setattr(backup_service, "_fernet", boom)
    with pytest.raises(RuntimeError):
        backup_service.create_backup(str(db_file), include_reports=True, passphrase="x")
    bdir = backup_service.backups_dir()
    leftovers = [p.name for p in bdir.iterdir()]
    assert leftovers == [], leftovers


def test_portable_backup_redacts_secret_text_in_all_tables(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), portable=True)
    assert meta["stripped"]["text_values_redacted"] >= 1
    con = sqlite3.connect(str(backup_service.backups_dir() / meta["file"]))
    desc = con.execute("select description from missions where id='m1'").fetchone()[0]
    con.close()
    assert SECRET_LIKE not in desc
    assert "leaked" in desc  # non-secret context preserved


def test_portable_restore_disables_active_state(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), portable=True)
    res = backup_service.restore_apply(meta["id"])
    assert res["applied"] is True
    assert res["post_restore"]["schedules_disabled"] == 1
    con = sqlite3.connect(str(db_file))
    assert con.execute("select paused, enabled from schedules").fetchone() == (1, 0)
    assert con.execute("select status from action_authorizations").fetchone()[0] == "revoked"
    assert con.execute("select status from budget_reservations").fetchone()[0] == "released"
    assert con.execute("select status from execution_intents").fetchone()[0] == "cancelled"
    con.close()


def test_cli_reads_passphrase_from_stdin_not_argv(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    import cli as cli_module

    monkeypatch.setattr(cli_module, "_read_secret", cli_module._read_secret)
    res = runner.invoke(app, ["backup", "create", "--encrypt", "--passphrase-stdin", "--json"], input="argvless-pass\n")
    assert res.exit_code == 0, res.stdout + (res.stderr or "")
    meta = json.loads(res.stdout)
    assert meta["encrypted"] is True
    assert backup_service.verify_backup(meta["id"], passphrase="argvless-pass")["ok"] is True
    # deprecated argv flag must not exist anymore
    bad = runner.invoke(app, ["backup", "create", "--passphrase", "inline"], input="")
    assert bad.exit_code != 0


def test_home_separates_planned_completed_audits_and_deliverables(db, tmp_path, monkeypatch):
    from app.models.deliverable import Deliverable, DeliverableStatus, DeliverableType
    from app.models.mission import Mission

    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    workspace_registry.add_root(db, root)

    db.add(Mission(name="Repeated", objective="o", type="research", status="planned"))
    db.add(Mission(name="Repeated", objective="o", type="research", status="completed"))
    db.add(Mission(name="Workspace Audit 001", objective="o", type="workspace-audit", status="completed"))
    db.add(Deliverable(title="Audit report", description="d", type=DeliverableType.REPORT,
                       status=DeliverableStatus.FINAL, external_id="abcd1234"))
    db.commit()

    res = runner.invoke(app, ["home", "--json"])
    assert res.exit_code == 0, res.stdout + (res.stderr or "")
    brief = json.loads(res.stdout)
    assert brief["missions_planned"], brief
    assert brief["missions_completed"], brief
    assert brief["recent_audits"][0]["name"] == "Workspace Audit 001"
    assert brief["recent_deliverables"][0]["title"] == "Audit report"
    # duplicated names are disambiguated with their stable ref
    names = [m["name"] for m in brief["missions_planned"] + brief["missions_completed"]]
    assert sum(1 for n in names if n.startswith("Repeated")) >= 1
    assert any("[" in n and "M-" in n for n in names)


def test_workspace_audit_unique_names_evidence_and_cost(db, tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    workspace_registry.add_root(db, root)

    first = runner.invoke(app, ["workspace", "audit", "--json"])
    second = runner.invoke(app, ["workspace", "audit", "--json"])
    assert first.exit_code == 0 and second.exit_code == 0, first.stdout + second.stdout
    a, b = json.loads(first.stdout), json.loads(second.stdout)
    assert a["mission"]["name"] != b["mission"]["name"]
    assert a["mission"]["name"].endswith("001") and b["mission"]["name"].endswith("002")
    assert a["mission"]["evidence_ids"] and a["deliverable"]["report_path"]
    assert a["run"]["cost_usd"] == 0.0 and a["run"]["simulated"] is False
