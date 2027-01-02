"""Update 3.9 tests: P0 security closure + MCP HTTP token scopes/audit."""

import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid

import pytest

from app.services import backup_service, mcp_http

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
    con.execute("insert into missions values ('m1','Audit', ?)", ("secret " + SECRET_LIKE,))
    con.execute("insert into schedules values ('s1','nightly',0,1)")
    con.execute("insert into action_authorizations values ('a1','active')")
    con.execute("insert into budget_reservations values ('b1','reserved')")
    con.execute("insert into execution_intents values ('e1','pending')")
    con.commit()
    con.close()


def _setup(tmp_path, monkeypatch, with_report=False):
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


# ---------------------------------------------------------------------------
# P0.3 encrypted safety backup when restoring an encrypted bundle
# ---------------------------------------------------------------------------

def test_restore_encrypted_makes_encrypted_safety_backup(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), passphrase="ok-pass")
    res = backup_service.restore_apply(meta["id"], passphrase="ok-pass")
    assert res["applied"] is True
    assert res["safety_backup_encrypted"] is True
    safety = [b for b in backup_service.list_backups() if b["id"] == res["safety_backup"]][0]
    assert safety["encrypted"] is True and safety["file"].endswith(".bundle.enc")
    assert backup_service.verify_backup(safety["id"], passphrase="ok-pass")["ok"] is True


# ---------------------------------------------------------------------------
# P0.4 secure compaction of the portable SQLite
# ---------------------------------------------------------------------------

def test_portable_backup_is_compacted_and_has_no_secret_bytes(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), portable=True)
    assert meta["stripped"]["compacted"] is True
    raw = (backup_service.backups_dir() / meta["file"]).read_bytes()
    assert SECRET_LIKE.encode("utf-8") not in raw
    # non-portable copy still contains the value (sanity: the fixture is meaningful)
    plain = backup_service.create_backup(str(db_file))
    assert SECRET_LIKE.encode("utf-8") in (backup_service.backups_dir() / plain["file"]).read_bytes()


# ---------------------------------------------------------------------------
# P0.5 report hashes verified for unencrypted backup + tamper detection
# ---------------------------------------------------------------------------

def test_unencrypted_reports_hashes_verified_and_tamper_rejected(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch, with_report=True)
    meta = backup_service.create_backup(str(db_file), include_reports=True)
    assert backup_service.verify_backup(meta["id"])["ok"] is True
    rep_dir = backup_service.backups_dir() / meta["reports"]["dir"]
    original = (rep_dir / "workspace-audit-1.json").read_bytes()
    (rep_dir / "workspace-audit-1.json").write_bytes(b'{"n": 999}')
    ver = backup_service.verify_backup(meta["id"])
    assert ver["ok"] is False and ver["checks"]["reports_hashes_match"] is False
    with pytest.raises(ValueError):
        backup_service.restore_apply(meta["id"])
    (rep_dir / "workspace-audit-1.json").write_bytes(original)


# ---------------------------------------------------------------------------
# P0.6 manifest integrity (authenticated metadata)
# ---------------------------------------------------------------------------

def test_manifest_tamper_detected(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), passphrase="ok-pass")
    assert backup_service.verify_backup(meta["id"], passphrase="ok-pass")["checks"]["manifest_hmac"] is True
    meta_file = backup_service.backups_dir() / (meta["id"] + ".json")
    tampered = json.loads(meta_file.read_text(encoding="utf-8"))
    tampered["counts"]["missions"] = 99
    meta_file.write_text(json.dumps(tampered, indent=2), encoding="utf-8")
    ver = backup_service.verify_backup(meta["id"], passphrase="ok-pass")
    assert ver["ok"] is False and ver["checks"]["manifest_hmac"] is False
    with pytest.raises(ValueError):
        backup_service.restore_apply(meta["id"], passphrase="ok-pass")


def test_manifest_tamper_detected_for_plain_backup(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file))
    meta_file = backup_service.backups_dir() / (meta["id"] + ".json")
    tampered = json.loads(meta_file.read_text(encoding="utf-8"))
    tampered["portable"] = True
    meta_file.write_text(json.dumps(tampered, indent=2), encoding="utf-8")
    ver = backup_service.verify_backup(meta["id"])
    assert ver["ok"] is False and ver["checks"]["manifest_hmac"] is False


# ---------------------------------------------------------------------------
# P0.7 strict report name/path validation
# ---------------------------------------------------------------------------

def test_unsafe_report_names_rejected(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch, with_report=True)
    meta = backup_service.create_backup(str(db_file), include_reports=True)
    meta_file = backup_service.backups_dir() / (meta["id"] + ".json")
    tampered = json.loads(meta_file.read_text(encoding="utf-8"))
    tampered["reports"]["files"].append({"file": "../evil.json", "sha256": "0" * 64, "size": 2})
    meta_file.write_text(json.dumps(tampered, indent=2), encoding="utf-8")
    ver = backup_service.verify_backup(meta["id"])
    assert ver["checks"]["reports_detail"]["unsafe_names"] == 1
    assert ver["checks"]["reports_hashes_match"] is False
    assert backup_service._safe_report_name("../evil.json") is False
    assert backup_service._safe_report_name("ok-1.json") is True
    assert backup_service._safe_report_name("nested/x.json") is False


# ---------------------------------------------------------------------------
# P0.8 concurrency lock + interruption safety
# ---------------------------------------------------------------------------

def test_concurrent_restore_refused_by_lock(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file))
    lock = backup_service.backups_dir() / "restore.lock"
    lock.write_text("12345", encoding="ascii")
    with pytest.raises(ValueError):
        backup_service.restore_apply(meta["id"])
    assert lock.exists()  # someone else's lock is not stolen
    lock.unlink()
    assert backup_service.restore_apply(meta["id"])["applied"] is True
    assert not lock.exists()


def test_interrupted_restore_leaves_live_db_intact(tmp_path, monkeypatch):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file))
    con = sqlite3.connect(str(db_file))
    con.execute("insert into workspace_roots values ('r2','live-only')")
    con.commit()
    con.close()

    def boom(_db_file):
        raise RuntimeError("interrupted mid-restore")

    monkeypatch.setattr(backup_service, "_disable_active_state", boom)
    with pytest.raises(RuntimeError):
        backup_service.restore_apply(meta["id"])

    con = sqlite3.connect(str(db_file))
    labels = {r[0] for r in con.execute("select label from workspace_roots").fetchall()}
    con.close()
    assert labels == {"proj", "live-only"}  # live DB untouched
    leftovers = [p.name for p in db_file.parent.glob("*.restore.tmp")]
    assert leftovers == []
    assert not (backup_service.backups_dir() / "restore.lock").exists()


# ---------------------------------------------------------------------------
# P0.9 historical active state never reactivates on restore (portable or not)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("portable", [True, False])
def test_restore_never_reactivates_historical_active_state(tmp_path, monkeypatch, portable):
    db_file = _setup(tmp_path, monkeypatch)
    meta = backup_service.create_backup(str(db_file), portable=portable)
    res = backup_service.restore_apply(meta["id"])
    assert res["applied"] is True
    con = sqlite3.connect(str(db_file))
    assert con.execute("select paused, enabled from schedules").fetchone() == (1, 0)
    assert con.execute("select status from action_authorizations").fetchone()[0] == "revoked"
    assert con.execute("select status from budget_reservations").fetchone()[0] == "released"
    assert con.execute("select status from execution_intents").fetchone()[0] == "cancelled"
    con.close()


# ---------------------------------------------------------------------------
# P0.1/P0.2 MCP HTTP: Host/Origin validation (DNS rebinding), concurrency limit
# ---------------------------------------------------------------------------

def _request(url, payload=None, token=None, method="POST", headers=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    if token is not None:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
            return resp.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, (json.loads(body) if body else None)


def test_mcp_http_rejects_bad_host_and_origin(db):
    import cli as cli_module

    server = mcp_http.build_server(cli_module._make_session, host="127.0.0.1", port=0, token="tok",
                                   allowed_hosts={"localhost"})
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    try:
        # Host header is 127.0.0.1:<port>, which is NOT in allowed_hosts={"localhost"} -> 403
        status, _ = _request(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="tok")
        assert status == 403
        status, _ = _request(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="tok",
                             headers={"Origin": "http://evil.example"})
        assert status == 403
    finally:
        server.shutdown()
        server.server_close()

    # valid Host + valid Origin are accepted
    server = mcp_http.build_server(cli_module._make_session, host="127.0.0.1", port=0, token="tok")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = _request(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="tok",
                                headers={"Origin": f"http://127.0.0.1:{server.server_address[1]}"})
        assert status == 200 and body["result"] == {}
    finally:
        server.shutdown()
        server.server_close()


def test_mcp_http_concurrency_limit_returns_503(db):
    import cli as cli_module

    gate = threading.Event()
    real = mcp_http.handle_restricted

    def slow(message, session_factory, tools=None):
        gate.wait(5)
        return real(message, session_factory, tools)

    server = mcp_http.build_server(cli_module._make_session, host="127.0.0.1", port=0, token="tok",
                                   max_concurrency=1, audit=False)
    original = mcp_http.handle_restricted
    mcp_http.handle_restricted = slow
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    results = {}

    def first():
        results["first"] = _request(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="tok")

    t = threading.Thread(target=first)
    try:
        t.start()
        time.sleep(0.3)
        status, _ = _request(base + "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "ping"}, token="tok")
        assert status == 503
        gate.set()
        t.join(10)
        assert results["first"][0] == 200
    finally:
        gate.set()
        mcp_http.handle_restricted = original
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# P5 token scopes, revocation and audit
# ---------------------------------------------------------------------------

def test_mcp_token_scope_revocation_and_audit(db, tmp_path, monkeypatch):
    import cli as cli_module

    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CONCIENCIA_MCP_TOKEN", raising=False)
    row = mcp_http.create_token("cli-test", ["workspace_list", "daily_brief"])
    assert row["token"] and row["tools"] == ["workspace_list", "daily_brief"]
    stored = json.loads(mcp_http.store_path().read_text(encoding="utf-8"))
    assert row["token"] not in json.dumps(stored)  # only the hash is stored

    server = mcp_http.build_server(cli_module._make_session, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "workspace_list", "arguments": {}}}
        status, body = _request(base + "/mcp", call, token=row["token"])
        assert status == 200 and body["result"]["isError"] is False

        # allowed tools visible only for the token's scope
        status, body = _request(base + "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                token=row["token"])
        names = {t["name"] for t in body["result"]["tools"]}
        assert names == {"workspace_list", "daily_brief"}

        blocked = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                   "params": {"name": "mission_list", "arguments": {}}}
        status, body = _request(base + "/mcp", blocked, token=row["token"])
        assert body["error"]["code"] == -32602

        # audit recorded per tool, never the token
        rows = mcp_http.audit_log(100)
        assert any(r.get("tool") == "workspace_list" and r.get("status") == 200 for r in rows)
        assert row["token"] not in mcp_http.audit_path().read_text(encoding="utf-8")

        mcp_http.revoke_token(row["id"])
        status, _ = _request(base + "/mcp", call, token=row["token"])
        assert status == 401
    finally:
        server.shutdown()
        server.server_close()
