"""Update 4.0 tests: Workspace Hub (local dashboard + overview API with real data)."""

import json
import threading
import urllib.error
import urllib.request

import cli as cli_module
from app.services import hub_server, mcp_http, workspace_registry


def _get(url, bearer=None, headers=None):
    req = urllib.request.Request(url, method="GET", headers=headers or {})
    if bearer is not None:
        req.add_header("Authorization", "Bearer " + bearer)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def _start(db):
    server = hub_server.build_server(cli_module._make_session, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_hub_index_serves_dashboard_with_sections(db):
    server, base = _start(db)
    try:
        status, html = _get(base + "/")
        assert status == 200
        for section in ("Home", "Workspace", "Context", "Intelligence", "Mission Control", "Connect"):
            assert section in html, section
        # unified dashboard capabilities (Update 4.1)
        for feature in ("Ctrl", "data-theme", "hub_lang", "operator", "essencial", "api/hub/overview",
                        "Workspaces", "Devices", "Scheduler", "Backup", "Security"):
            assert feature in html, feature
        assert "/api/hub/overview" in html
    finally:
        server.shutdown()
        server.server_close()


def test_hub_overview_requires_token_and_returns_real_data(db, tmp_path, monkeypatch):
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CONCIENCIA_MCP_TOKEN", raising=False)
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("hola\n", encoding="utf-8")
    workspace_registry.add_root(db, root)

    row = mcp_http.create_token("hub-test", ["workspace_list"])
    raw_token = row["token"]
    server, base = _start(db)
    try:
        status, _ = _get(base + "/api/hub/overview")
        assert status == 401
        status, _ = _get(base + "/api/hub/overview", bearer="***")
        assert status == 401
        status, body = _get(base + "/api/hub/overview", bearer=raw_token)
        assert status == 200
        data = json.loads(body)
        assert data["state"]["roots"] == 1
        assert data["workspaces"][0]["label"] == "proj"
        for key in ("devices", "missions_planned", "missions_completed", "recent_deliverables",
                    "context_packs_list", "connections", "schedules", "backups", "audit", "sync"):
            assert key in data, key
        assert data["backups"]["count"] == 0  # empty state, not invented data
        assert data["sync"]["state"] in ("never", "idle", "unknown")
    finally:
        server.shutdown()
        server.server_close()


def test_hub_rejects_bad_host(db):
    server = hub_server.build_server(cli_module._make_session, host="127.0.0.1", port=0,
                                     allowed_hosts={"localhost"})
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        # real Host header is 127.0.0.1:<port>, which is NOT in allowed_hosts={"localhost"} -> 403
        status, _ = _get(base + "/")
        assert status == 403
    finally:
        server.shutdown()
        server.server_close()
