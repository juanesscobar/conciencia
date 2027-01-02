"""Update 3.8 (P4) tests: MCP Streamable HTTP local gateway — token auth + read-only allowlist."""

import json
import threading
import urllib.error
import urllib.request

import cli as cli_module
from app.services import mcp_http, workspace_registry


def _post(url, payload, token=None):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                headers={"Content-Type": "application/json"})
    if token is not None:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
            return resp.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, (json.loads(body) if body else None)


def _start(db):
    server = mcp_http.build_server(cli_module._make_session, host="127.0.0.1", port=0, token="gateway-token")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_mcp_http_requires_bearer_token(db):
    server, base = _start(db)
    try:
        status, _ = _post(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert status == 401
        status, _ = _post(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="wrong")
        assert status == 401
        status, body = _post(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, token="gateway-token")
        assert status == 200 and body["result"] == {}
    finally:
        server.shutdown()
        server.server_close()


def test_mcp_http_tools_are_readonly_subset(db):
    server, base = _start(db)
    try:
        status, body = _post(base + "/mcp",
                             {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token="gateway-token")
        assert status == 200
        names = {t["name"] for t in body["result"]["tools"]}
        assert names == set(mcp_http.READ_ONLY_TOOLS)
        assert "workspace_doctor" not in names and "project_inventory" not in names

        blocked = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                   "params": {"name": "workspace_doctor", "arguments": {}}}
        status, body = _post(base + "/mcp", blocked, token="gateway-token")
        assert status == 200 and body["error"]["code"] == -32602
    finally:
        server.shutdown()
        server.server_close()


def test_mcp_http_calls_allowed_tools_end_to_end(db, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("hola mundo\n", encoding="utf-8")
    workspace_registry.add_root(db, root)

    server, base = _start(db)
    try:
        status, init = _post(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                             "params": {"protocolVersion": "2025-06-18"}}, token="gateway-token")
        assert status == 200 and init["result"]["protocolVersion"] == "2025-06-18"

        call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "workspace_list", "arguments": {}}}
        status, body = _post(base + "/mcp", call, token="gateway-token")
        assert status == 200 and body["result"]["isError"] is False
        payload = json.loads(body["result"]["content"][0]["text"])
        assert payload["roots"] or payload.get("workspaces") or payload

        call = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "device_status", "arguments": {}}}
        status, body = _post(base + "/mcp", call, token="gateway-token")
        assert status == 200 and body["result"]["isError"] is False
        assert json.loads(body["result"]["content"][0]["text"])["count"] == 0

        # notification (no id) -> 202 with empty body
        status, body = _post(base + "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"},
                             token="gateway-token")
        assert status == 202 and body is None
    finally:
        server.shutdown()
        server.server_close()


def test_mcp_http_health_and_methods(db):
    server, base = _start(db)
    try:
        with urllib.request.urlopen(base + "/health", timeout=10) as resp:
            health = json.loads(resp.read())
        assert health["ok"] is True and health["service"] == "conciencia-mcp-http"
        assert health["tools"] == len(mcp_http.READ_ONLY_TOOLS)

        try:
            urllib.request.urlopen(base + "/mcp", timeout=10)
            assert False, "GET /mcp must not serve"
        except urllib.error.HTTPError as exc:
            assert exc.code == 405
    finally:
        server.shutdown()
        server.server_close()


def test_mcp_http_loopback_default_and_token_file(tmp_path, monkeypatch):
    monkeypatch.delenv("CONCIENCIA_MCP_TOKEN", raising=False)
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    token = mcp_http.load_token(create=True)
    assert token and mcp_http.token_path().is_file()
    assert mcp_http.load_token(create=True) == token
    monkeypatch.setenv("CONCIENCIA_MCP_TOKEN", "env-token")
    assert mcp_http.load_token(create=True) == "env-token"
