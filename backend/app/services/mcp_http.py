"""MCP Streamable HTTP gateway (read-only, token-protected) — Update 3.9 (P0 + P5).

Security properties:
* read-only: only allowed MCP tools are exposed over HTTP (per-token scope subsets)
* no shell, no arbitrary file reads, no external commands
* loopback by default; non-loopback bind must be requested explicitly
* bearer tokens: env `CONCIENCIA_MCP_TOKEN` (legacy single token) or per-token store
  (`$CONCIENCIA_HOME/mcp_tokens.json`, only SHA-256 hashes stored); individual scope + revocation
* per-tool audit trail in `$CONCIENCIA_HOME/mcp_audit.jsonl` (never logs token material)
* Host header allowlist + Origin validation (DNS rebinding / cross-origin protection)
* request size limit, socket timeout and bounded concurrency (503 when saturated)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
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
MAX_CONCURRENCY = 8
REQUEST_TIMEOUT_SECONDS = 20
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
LOOPBACK_ORIGIN_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$")


def token_path() -> Path:
    home = conciencia_home()
    home.mkdir(parents=True, exist_ok=True)
    return home / "mcp_gateway_token"


def store_path() -> Path:
    return conciencia_home() / "mcp_tokens.json"


def audit_path() -> Path:
    return conciencia_home() / "mcp_audit.jsonl"


def load_token(*, create: bool = True) -> Optional[str]:
    """Legacy single gateway token (env or 0600 file). Still supported."""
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


# ---------------------------------------------------------------------------
# per-token store (hashed, scoped, revocable) + audit log
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _read_store() -> list[dict]:
    path = store_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def _write_store(rows: list[dict]) -> None:
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


TOKEN_KINDS = ("mcp", "hub")


def create_token(label: str, tools: Optional[list[str]] = None, kind: str = "mcp") -> dict:
    """Create an individual token. kind='mcp' carries a tool scope; kind='hub' only opens the Hub."""
    kind = (kind or "mcp").strip().lower()
    if kind not in TOKEN_KINDS:
        raise ValueError(f"kind invalido: {kind} (validos: {', '.join(TOKEN_KINDS)})")
    if kind == "hub":
        scope: list[str] = []
    else:
        scope = [t for t in (tools or list(READ_ONLY_TOOLS)) if t in READ_ONLY_TOOLS]
        if not scope:
            raise ValueError("scope vacio: ninguna herramienta valida")
    raw = secrets.token_urlsafe(32)
    row = {"id": "mt-" + secrets.token_hex(4), "label": (label or "token")[:60],
           "token_sha256": _hash_token(raw), "tools": scope, "kind": kind,
           "created_at": _now(), "revoked_at": None}
    rows = _read_store()
    rows.append(row)
    _write_store(rows)
    return {"id": row["id"], "label": row["label"], "tools": scope, "kind": kind,
            "token": raw, "created_at": row["created_at"]}


def list_tokens() -> list[dict]:
    return [{k: v for k, v in row.items() if k != "token_sha256"} for row in _read_store()]


def revoke_token(ref: str) -> dict:
    rows = _read_store()
    hit = None
    for row in rows:
        if row.get("id") == ref or str(row.get("label") or "") == ref:
            hit = row
            break
    if hit is None:
        raise ValueError(f"token not found: {ref}")
    if not hit.get("revoked_at"):
        hit["revoked_at"] = _now()
    _write_store(rows)
    return {k: v for k, v in hit.items() if k != "token_sha256"}


def authenticate(raw: str, kind: Optional[str] = None) -> Optional[dict]:
    """Resolve a bearer value to {'label', 'tools', 'kind'}. Legacy gateway token is MCP-only.

    When `kind` is given, only tokens of that kind are accepted (Hub and MCP permissions are separate).
    """
    if not raw:
        return None
    legacy = load_token(create=False)
    if legacy and hmac.compare_digest(raw, legacy):
        if kind not in (None, "mcp"):
            return None
        env = os.getenv(TOKEN_ENV)
        label = "env" if (env and hmac.compare_digest(raw, env.strip())) else "gateway-file"
        return {"id": "legacy", "label": label, "tools": list(READ_ONLY_TOOLS), "kind": "mcp"}
    digest = _hash_token(raw)
    for row in _read_store():
        if row.get("revoked_at"):
            continue
        if hmac.compare_digest(str(row.get("token_sha256") or ""), digest):
            row_kind = str(row.get("kind") or "mcp")
            if kind is not None and row_kind != kind:
                return None
            scope = [t for t in (row.get("tools") or []) if t in READ_ONLY_TOOLS]
            return {"id": row.get("id"), "label": row.get("label"), "tools": scope, "kind": row_kind}
    return None


def _audit(entry: dict) -> None:
    try:
        path = audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False, default=str)[:2000] + "\n")
    except Exception:  # noqa: BLE001
        pass


def audit_log(limit: int = 100) -> list[dict]:
    path = audit_path()
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


# ---------------------------------------------------------------------------
# JSON-RPC surface restricted to a tool scope
# ---------------------------------------------------------------------------

def handle_restricted(message: Any, session_factory: Callable[[], Any],
                      tools: Optional[list[str]] = None) -> Optional[dict]:
    """Same JSON-RPC surface as STDIO, restricted to `tools` (defaults to READ_ONLY_TOOLS)."""
    allowed = set(tools if tools is not None else READ_ONLY_TOOLS)
    if isinstance(message, list):
        responses = [r for r in (handle_restricted(m, session_factory, list(allowed)) for m in message) if r is not None]
        return responses or None
    if isinstance(message, dict) and message.get("method") == "tools/list":
        res = mcp_server.handle_message(message, session_factory)
        if res and isinstance(res.get("result"), dict):
            res["result"]["tools"] = [t for t in res["result"]["tools"] if t.get("name") in allowed]
        return res
    if isinstance(message, dict) and message.get("method") == "tools/call":
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if params.get("name") not in allowed:
            return mcp_server._error(message.get("id"), -32602,
                                     f"Tool not allowed for this token: {params.get('name')}")
    return mcp_server.handle_message(message, session_factory)


def _default_allowed_hosts(host: str, port: int) -> set[str]:
    hosts = set(LOOPBACK_HOSTS)
    hosts.add(host)
    out = set()
    for h in hosts:
        out.add(h.lower())
        out.add(f"{h}:{port}".lower())
    return out


def make_handler(session_factory: Callable[[], Any], token: Optional[str] = None,
                 *, port: int = DEFAULT_PORT, host: str = "127.0.0.1",
                 allowed_hosts: Optional[set[str]] = None,
                 allowed_origins: Optional[set[str]] = None,
                 max_concurrency: int = MAX_CONCURRENCY,
                 audit: bool = True):
    sem = threading.Semaphore(max_concurrency)
    hosts = {h.lower() for h in (allowed_hosts or _default_allowed_hosts(host, port))}
    origins = allowed_origins if allowed_origins is not None else {
        f"http://{h}" for h in LOOPBACK_HOSTS
    } | {f"http://{h}:{port}" for h in LOOPBACK_HOSTS}
    origins = {o.rstrip("/").lower() for o in origins}

    class Handler(BaseHTTPRequestHandler):
        server_version = "conciencia-mcp-http/0.7"
        protocol_version = "HTTP/1.1"
        timeout = REQUEST_TIMEOUT_SECONDS

        def log_message(self, fmt, *args):  # no request lines in logs (tokens/paths never logged)
            return

        def _send(self, code: int, payload: Optional[dict] = None, extra: Optional[dict] = None) -> None:
            body = b"" if payload is None else json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            if payload is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("MCP-Protocol-Version", mcp_server.PROTOCOL_VERSION)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)

        # --- Host / Origin validation (DNS rebinding + cross-origin protection) ---
        def _host_ok(self) -> bool:
            host_header = (self.headers.get("Host") or "").strip().lower()
            if not host_header:
                return False
            if host_header in hosts:
                return True
            # accept bare hostname without port only if listed
            return host_header.split(":")[0] in hosts

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is None:
                return True  # non-browser client
            value = origin.strip().rstrip("/").lower()
            return value in origins or bool(LOOPBACK_ORIGIN_RE.match(value))

        def _gate(self) -> bool:
            if not self._host_ok():
                self._send(403, {"error": "host not allowed"})
                return False
            if not self._origin_ok():
                self._send(403, {"error": "origin not allowed"})
                return False
            return True

        def _auth(self) -> Optional[dict]:
            header = self.headers.get("Authorization") or ""
            if not header.startswith("Bearer "):
                return None
            raw = header[7:].strip()
            if token and hmac.compare_digest(raw, token):
                return {"id": "inline", "label": "inline", "tools": list(READ_ONLY_TOOLS)}
            # MCP permissions are separate from Hub permissions: only kind="mcp" tokens are accepted here.
            return authenticate(raw, kind="mcp")

        def do_POST(self):  # noqa: N802
            started = time.monotonic()
            if urlparse(self.path).path not in ("/", "/mcp"):
                return self._send(404, {"error": "not found"})
            if not self._gate():
                return
            ident = self._auth()
            if ident is None:
                return self._send(401, {"error": "unauthorized"},
                                  {"WWW-Authenticate": 'Bearer realm="conciencia-mcp"'})
            if not sem.acquire(blocking=False):
                return self._send(503, {"error": "too many concurrent requests"})
            tool_name = None
            status_code = 200
            try:
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = 0
                if length > MAX_BODY_BYTES:
                    status_code = 413
                    return self._send(413, {"error": "payload too large"})
                raw = self.rfile.read(length) if length else b""
                try:
                    message = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    status_code = 400
                    return self._send(400, mcp_server._error(None, -32700, "Parse error"))
                if isinstance(message, dict) and message.get("method") == "tools/call":
                    params = message.get("params") if isinstance(message.get("params"), dict) else {}
                    tool_name = params.get("name")
                if time.monotonic() - started > REQUEST_TIMEOUT_SECONDS:
                    status_code = 504
                    return self._send(504, {"error": "request timeout"})
                response = handle_restricted(message, session_factory, ident.get("tools"))
                if response is None:
                    return self._send(202)
                return self._send(200, response)
            finally:
                sem.release()
                if audit:
                    _audit({"ts": _now(), "token": ident.get("label"), "token_id": ident.get("id"),
                            "tool": tool_name, "status": status_code,
                            "duration_ms": int((time.monotonic() - started) * 1000)})

        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if not self._gate():
                return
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
            if not self._gate():
                return
            if self._auth() is None:
                return self._send(401, {"error": "unauthorized"})
            # Stateless server: session termination is a no-op acknowledgement.
            return self._send(204)

    return Handler


def build_server(session_factory: Callable[[], Any], *, host: str = "127.0.0.1",
                 port: int = DEFAULT_PORT, token: Optional[str] = None,
                 allowed_hosts: Optional[set[str]] = None,
                 allowed_origins: Optional[set[str]] = None,
                 max_concurrency: int = MAX_CONCURRENCY,
                 audit: bool = True) -> ThreadingHTTPServer:
    secret = token or load_token(create=True)
    server = ThreadingHTTPServer((host, port), make_handler(
        session_factory, secret, port=port, host=host, allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins, max_concurrency=max_concurrency, audit=audit))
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
