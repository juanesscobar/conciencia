"""Workspace Hub — minimal read-only dashboard served inside the private staging env (Update 4.0).

- stdlib only (ThreadingHTTPServer); no build step, no external assets
- serves a single-page UI (`GET /`) + JSON API (`GET /api/hub/overview`) fed by real local services
- auth: bearer token (same store as the MCP HTTP gateway) via Authorization header
- Host/Origin validation (loopback allowlist) like the MCP gateway
- read-only: no mutations, no shell, no file access beyond the authorized DB
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from app.services import mcp_http

DEFAULT_PORT = 8791
MAX_CONCURRENCY = 6

from app.services.hub_page import PAGE  # noqa: E402  (unified dashboard, Update 4.1)


def build_overview(session_factory: Callable[[], Any]) -> dict:
    """Real staging data for the Hub (read-only, bounded)."""
    from app.services import (backup_service, connection_service, device_identity,
                              scheduler_service, workspace_intelligence, workspace_registry)

    db = session_factory()
    try:
        brief = workspace_intelligence.daily_brief(db)
        roots = workspace_registry.list_roots(db)
        devices = device_identity.list_devices(db)
        try:
            schedules = scheduler_service.list_schedules(db)
        except Exception:  # noqa: BLE001
            schedules = []
        try:
            connections = connection_service.list_connections(db)
        except Exception:  # noqa: BLE001
            connections = []
        packs = []
        try:
            from app.models.context_pack import ContextPack

            packs = [{"id": str(p.id), "title": p.title,
                      "created_at": p.created_at.strftime("%Y-%m-%dT%H:%M:%SZ") if p.created_at else None}
                     for p in db.query(ContextPack).order_by(ContextPack.created_at.desc()).limit(20).all()]
        except Exception:  # noqa: BLE001
            packs = []
        try:
            backups = backup_service.list_backups()[:20]
        except Exception:  # noqa: BLE001
            backups = []
        overview = dict(brief)
        overview.update({
            "workspaces": [{"label": r["label"], "policy": r.get("policy", "local-only"),
                            "uid": r.get("uid"), "artifacts": r.get("artifacts")} for r in roots],
            "devices": devices,
            "context_packs_list": packs,
            "connections": connections,
            "schedules": [{"kind": s.get("kind"), "ref": s.get("ref"), "next_run_at": s.get("next_run_at"),
                           "paused": s.get("paused")} for s in schedules],
            "backups": {"count": len(backups),
                        "latest": ({"id": backups[0].get("id"), "created_at": backups[0].get("created_at"),
                                    "encrypted": bool(backups[0].get("encrypted")),
                                    "portable": bool(backups[0].get("portable"))} if backups else None)},
            "audit": mcp_http.audit_log(limit=25)[::-1],
            "generated_at": brief.get("generated_at") or None,
        })
        return overview
    finally:
        db.close()


def make_handler(session_factory: Callable[[], Any], *, token_check: Optional[Callable[[str], bool]] = None,
                 port: int = DEFAULT_PORT, host: str = "127.0.0.1",
                 allowed_hosts: Optional[set[str]] = None):
    sem = threading.Semaphore(MAX_CONCURRENCY)
    hosts = {h.lower() for h in (allowed_hosts or mcp_http._default_allowed_hosts(host, port))}

    def _default_check(raw: str) -> bool:
        # Hub permissions are separate from MCP tool permissions: requires a token of kind "hub".
        ident = mcp_http.authenticate(raw, kind="hub")
        return bool(ident)

    check = token_check or _default_check

    class Handler(BaseHTTPRequestHandler):
        server_version = "conciencia-hub/4.0"
        protocol_version = "HTTP/1.1"
        timeout = 20

        def log_message(self, fmt, *args):
            return

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _host_ok(self) -> bool:
            host_header = (self.headers.get("Host") or "").strip().lower()
            return bool(host_header) and (host_header in hosts or host_header.split(":")[0] in hosts)

        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if not self._host_ok():
                return self._send(403, b'{"error":"host not allowed"}', "application/json")
            if path in ("/", "/index.html"):
                return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/health":
                return self._send(200, b'{"ok":true,"service":"conciencia-hub"}', "application/json")
            if path == "/api/hub/overview":
                header = self.headers.get("Authorization") or ""
                raw = header[7:].strip() if header.startswith("Bearer ") else ""
                if not raw or not check(raw):
                    return self._send(401, b'{"error":"unauthorized"}', "application/json")
                if not sem.acquire(blocking=False):
                    return self._send(503, b'{"error":"busy"}', "application/json")
                try:
                    payload = build_overview(session_factory)
                    return self._send(200, json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
                                      "application/json")
                except Exception as exc:  # noqa: BLE001
                    return self._send(500, json.dumps({"error": type(exc).__name__}).encode("utf-8"),
                                      "application/json")
                finally:
                    sem.release()
            return self._send(404, b'{"error":"not found"}', "application/json")

    return Handler


def build_server(session_factory: Callable[[], Any], *, host: str = "127.0.0.1",
                 port: int = DEFAULT_PORT, token_check: Optional[Callable[[str], bool]] = None,
                 allowed_hosts: Optional[set[str]] = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(session_factory, token_check=token_check,
                                                            port=port, host=host, allowed_hosts=allowed_hosts))
    server.daemon_threads = True
    return server


def serve_http(session_factory: Callable[[], Any], *, host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> int:
    server = build_server(session_factory, host=host, port=port)
    print(f"[conciencia-hub] listening on http://{host}:{server.server_address[1]}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
