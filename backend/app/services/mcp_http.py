"""MCP Streamable HTTP gateway (read-only, bearer-token protected) — Update 3.8 (P4).

Design rules:
* read-only: only the explicitly allowed MCP tools are exposed over HTTP
* no shell, no arbitrary file reads, no external commands
* loopback by default; a non-loopback bind must be requested explicitly
* bearer token from CONCIENCIA_MCP_TOKEN or a 0600 file under CONCIENCIA_HOME (never logged)
* no secrets in access logs (logging disabled for request lines)
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from app.paths import conciencia_home
from app.services import mcp_server

TOKEN_ENV = "CONCIENCIA_MCP_TOKEN"
READ_ONLY_TOOLS = (
    "workspace_list", "workspace_summary", "workspace_search", "daily_brief",
    "context_get", "mission_list", "mission_inspect", "device_status",
)
MAX_BODY_BYTES = 200_000
DEFAULT_PORT = 8765


def token_path() -> Path:
    home = conciencia_home()
    home.mkdir(parents=True, exist_ok=True)
    return home / "mcp_gateway_token"


def load_token(*, create: bool = True) -> Optional[str]:
    env = os.getenv(TOKEN_ENV)
    if env and env.strip():
        return env.strip()
    path = token_path()
    if path.is_file():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    if not create:
        return None
    value = secrets.token_urlsafe(32)
    path.write_text(value, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return value


def handle_restricted(message: Any, session_factory: Callable[[], Any]) -> Optional[dict]:
    """Same JSON-RPC surface as STDIO, restricted to READ_ONLY_TOOLS."""
    if isinstance(message, list):
        responses = [r for r in (handle_restricted(m, session_factory) for m in message) if r is not None]
        return responses or None
    if isinstance(message, dict) and message.get("method") == "tools/list":
        res = mcp_server.handle_message(message, session_factory)
        if res and isinstance(res.get("result"), dict):
            res["result"]["tools"] = [t for t in res["result"]["tools"] if t.get("name") in READ_ONLY_TOOLS]
        return res
    if isinstance(message, dict) and message.get("method") == "tools/call":
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if params.get("name") not in READ_ONLY_TOOLS:
            return mcp_server._error(message.get("id"), -32602,
                                     f"Tool not allowed over HTTP: {params.get('name')}")
    return mcp_server.handle_message(message, session_factory)


def make_handler(session_factory: Callable[[], Any], token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "conciencia-mcp-http/0.7"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # no request lines in logs (tokens/paths never logged)
            return

        def _send(self, code: int, payload: Optional[dict] = None, extra: Optional[dict] = None) -> None:
            body = b"" if payload is None else json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            if payload is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("MCP-Protocol-Version", mcp_server.PROTOCOL_VERSION)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _authorized(self) -> bool:
            header = self.headers.get("Authorization") or ""
            if not header.startswith("Bearer "):
                return False
            return hmac.compare_digest(header[7:].strip(), token)

        def do_POST(self):  # noqa: N802
            if urlparse(self.path).path not in ("/", "/mcp"):
                return self._send(404, {"error": "not found"})
            if not self._authorized():
                return self._send(401, {"error": "unauthorized"},
                                  {"WWW-Authenticate": 'Bearer realm="conciencia-mcp"'})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_BODY_BYTES:
                return self._send(413, {"error": "payload too large"})
            raw = self.rfile.read(length) if length else b""
            try:
                message = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self._send(400, mcp_server._error(None, -32700, "Parse error"))
            response = handle_restricted(message, session_factory)
            if response is None:
                return self._send(202)
            return self._send(200, response)

        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if path == "/health":
                return self._send(200, {"ok": True, "service": "conciencia-mcp-http",
                                        "protocol": mcp_server.PROTOCOL_VERSION,
                                        "tools": len(READ_ONLY_TOOLS)})
            if path in ("/", "/mcp"):
                # No server-initiated SSE stream: clients use POST request/response only.
                return self._send(405, {"error": "method not allowed"}, {"Allow": "POST, DELETE"})
            return self._send(404, {"error": "not found"})

        def do_DELETE(self):  # noqa: N802
            if urlparse(self.path).path not in ("/", "/mcp"):
                return self._send(404, {"error": "not found"})
            if not self._authorized():
                return self._send(401, {"error": "unauthorized"})
            # Stateless server: session termination is a no-op acknowledgement.
            return self._send(204)

    return Handler


def build_server(session_factory: Callable[[], Any], *, host: str = "127.0.0.1",
                 port: int = DEFAULT_PORT, token: Optional[str] = None) -> ThreadingHTTPServer:
    secret = token or load_token(create=True)
    if not secret:
        raise ValueError("no gateway token available")
    server = ThreadingHTTPServer((host, port), make_handler(session_factory, secret))
    server.daemon_threads = True
    return server


def serve_http(session_factory: Callable[[], Any], *, host: str = "127.0.0.1",
               port: int = DEFAULT_PORT, token: Optional[str] = None) -> int:
    server = build_server(session_factory, host=host, port=port, token=token)
    print(f"[conciencia-mcp-http] listening on http://{host}:{server.server_address[1]}/mcp "
          f"(read-only tools: {len(READ_ONLY_TOOLS)})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
