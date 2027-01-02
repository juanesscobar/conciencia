"""Update 4.3 tests: backup metadata split (source vs portable backup counts), device identity, legacy compat."""

import json
import sqlite3

import pytest

from app.services import backup_service

SECRET_LIKE = "ghp" + "_" + "SYNTHETIC" + "0" * 28  # split so the release audit does not flag a fake key


def _make_db(path):
    con = sqlite3.connect(str(path))
    con.execute("create table workspace_roots (id text primary key, label text)")
    con.execute("create table settings (key text primary key, value text)")
    con.execute("create table missions (id text primary key, name text, description text)")
    con.execute("create table local_devices (id text primary key, fingerprint text)")
    con.execute("insert into workspace_roots values ('r1','proj')")
    con.execute("insert into settings values ('LLM_PROVIDER','simulated')")
    con.execute("insert into settings values ('GITHUB_TOKEN', ?)", (SECRET_LIKE,))
    con.execute("insert into local_devices values ('d1','fp')")
    con.execute("insert into missions values ('m1','Audit', 'secret ' || ?)", (SECRET_LIKE,))
    con.commit()
    con.close()


def _setup(tmp_path, monkeypatch, with_report=True):
    pytest.importorskip("cryptography")
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    db_file = tmp_path / "data.db"
    _make_db(db_file)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + db_file.as_posix())
    if with_report:
        rdir = tmp_path / "home" / "reports"
        rdir.mkdir(parents=True, exist_ok=True)
        (rdir / "workspace-audit-1.json").write_text(json.dumps({"n": 1}), encoding="utf-8")
    return db_file


def test_portable_encrypted_backup_metadata_separates_source_and_backup_counts(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), portable=True, include_reports=True, passphrase="***")

    assert meta["portable"] is True and meta["encrypted"] is True
    # source DB had a device + a secret setting; the portable backup must not
    assert meta["source_counts"]["local_devices"] == 1
    assert meta["portable_backup_counts"]["local_devices"] == 0
    assert meta["counts"]["local_devices"] == 0
    assert meta["counts"] == meta["portable_backup_counts"]
    assert meta["source_counts"]["workspace_roots"] == meta["portable_backup_counts"]["workspace_roots"] == 1

    ver = backup_service.verify_backup(meta["id"], passphrase="***")
    assert ver["ok"] is True
    assert ver["checks"]["portable_no_device_identity"] is True
    assert ver["checks"]["reports_hashes_match"] is True
    assert ver["checks"]["reports_included"] is True


def test_non_portable_backup_keeps_device_identity_and_counts_match(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file))
    assert meta["source_counts"]["local_devices"] == 1
    assert meta["counts"]["local_devices"] == 1
    assert "portable_backup_counts" not in meta
    ver = backup_service.verify_backup(meta["id"])
    assert ver["ok"] is True
    assert "portable_no_device_identity" not in ver["checks"]


def test_legacy_backup_without_manifest_hmac_still_verifies(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file))
    meta_file = backup_service.backups_dir() / (meta["id"] + ".json")
    legacy = json.loads(meta_file.read_text(encoding="utf-8"))
    legacy.pop("manifest_hmac", None)  # simulate a pre-3.9 backup metadata file
    legacy.pop("source_counts", None)
    meta_file.write_text(json.dumps(legacy, indent=2), encoding="utf-8")

    ver = backup_service.verify_backup(meta["id"])
    assert ver["ok"] is True
    assert ver["checks"]["legacy_manifest"] is True
    assert ver["checks"]["manifest_hmac"] is None

    # restoring a legacy backup still works (safety backup + disable active state)
    res = backup_service.restore_apply(meta["id"])
    assert res["applied"] is True


def test_verify_detects_device_identity_in_portable_backup(tmp_path, monkeypatch):
    """If a portable backup was tampered to keep local_devices, verify must flag it."""
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), portable=True)
    meta_file = backup_service.backups_dir() / (meta["id"] + ".json")
    m = json.loads(meta_file.read_text(encoding="utf-8"))
    # simulate a broken portable backup by flipping the flag (counts still say devices=0)
    stored = backup_service.backups_dir() / meta["file"]
    con = sqlite3.connect(str(stored))
    con.execute("insert into local_devices values ('dx','fp')")
    con.commit()
    con.close()
    m["sha256"] = backup_service._sha256(stored)
    backup_service._sign_manifest(m, None)
    meta_file.write_text(json.dumps(m, indent=2), encoding="utf-8")
    ver = backup_service.verify_backup(meta["id"])
    assert ver["checks"]["portable_no_device_identity"] is False
    assert ver["ok"] is False
