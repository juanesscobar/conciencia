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

PAGE = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Conciencia Workspace Hub</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{margin:0;font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#0b0f14;color:#e6edf3}
 header{padding:16px 24px;border-bottom:1px solid #1f2937;display:flex;gap:16px;align-items:center}
 header h1{font-size:16px;margin:0;letter-spacing:.04em;text-transform:uppercase;color:#7dd3fc}
 nav{display:flex;flex-wrap:wrap;gap:8px;padding:12px 24px;border-bottom:1px solid #1f2937}
 nav button{background:#111827;border:1px solid #1f2937;color:#cbd5e1;border-radius:6px;padding:6px 10px;cursor:pointer;font-size:13px}
 nav button.active{border-color:#38bdf8;color:#7dd3fc}
 main{padding:20px 24px;max-width:1100px}
 section{display:none} section.active{display:block}
 .card{background:#0f172a;border:1px solid #1f2937;border-radius:8px;padding:14px;margin:10px 0}
 .muted{color:#94a3b8;font-size:13px} code{color:#a5b4fc}
 input{padding:8px;border-radius:6px;border:1px solid #334155;background:#0b1220;color:#e6edf3;width:340px}
 button.primary{background:#0ea5e9;border:none;color:#04121b;padding:8px 14px;border-radius:6px;cursor:pointer;font-weight:600}
 .empty{color:#64748b;font-style:italic}
</style></head><body>
<header><h1>Conciencia · Workspace Hub</h1><span class="muted" id="status"></span></header>
<div style="padding:12px 24px" id="authbox">
 <input id="token" type="password" placeholder="token de staging (bearer)">
 <button class="primary" onclick="saveToken()">Conectar</button>
 <span class="muted" id="autherr"></span>
</div>
<nav id="nav">
 <button data-tab="overview" class="active">Overview</button>
 <button data-tab="workspaces">Workspaces</button>
 <button data-tab="devices">Devices</button>
 <button data-tab="vault">Context Vault</button>
 <button data-tab="missions">Missions</button>
 <button data-tab="deliverables">Deliverables</button>
 <button data-tab="connections">Connections</button>
 <button data-tab="scheduler">Scheduler</button>
 <button data-tab="backup">Backup &amp; Recovery</button>
 <button data-tab="security">Security &amp; Activity</button>
</nav>
<main>
 <section id="overview" class="active"><h2>Overview</h2><div id="ov" class="card"></div></section>
 <section id="workspaces"><h2>Workspaces</h2><div id="ws" class="card"></div></section>
 <section id="devices"><h2>Devices</h2><div id="dev" class="card"></div></section>
 <section id="vault"><h2>Context Vault</h2><div id="vault" class="card"></div></section>
 <section id="missions"><h2>Missions</h2><div id="mis" class="card"></div></section>
 <section id="deliverables"><h2>Deliverables</h2><div id="del" class="card"></div></section>
 <section id="connections"><h2>Connections</h2><div id="conn" class="card"></div></section>
 <section id="scheduler"><h2>Scheduler</h2><div id="sch" class="card"></div></section>
 <section id="backup"><h2>Backup &amp; Recovery</h2><div id="bk" class="card"></div></section>
 <section id="security"><h2>Security &amp; Activity</h2><div id="sec" class="card"></div></section>
</main>
<script>
const $ = (id) => document.getElementById(id);
const fmt = (v) => (v === null || v === undefined || v === '') ? '<span class="empty">—</span>' : String(v);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function rows(list, cols){ if(!list || !list.length) return '<div class="empty">sin datos todavía</div>';
  return '<table style="width:100%;border-collapse:collapse;font-size:13px">' +
    '<tr>' + cols.map(c=>'<th style="text-align:left;padding:6px;border-bottom:1px solid #1f2937;color:#7dd3fc">'+c+'</th>').join('') + '</tr>' +
    list.map(r=>'<tr>' + cols.map(c=>'<td style="padding:6px;border-bottom:1px solid #111827">'+fmt(esc(r[c]))+'</td>').join('') + '</tr>').join('') + '</table>'; }
$('nav').addEventListener('click', e => { const b=e.target.closest('button'); if(!b) return;
  document.querySelectorAll('nav button').forEach(x=>x.classList.remove('active')); b.classList.add('active');
  document.querySelectorAll('section').forEach(s=>s.classList.remove('active'));
  $(b.dataset.tab).classList.add('active'); });
function saveToken(){ localStorage.setItem('hub_token', $('token').value.trim()); load(); }
async function api(path){ const r = await fetch(path, {headers: {'Authorization': 'Bearer ' + (localStorage.getItem('hub_token') || '')}});
  if(r.status === 401){ $('autherr').textContent=' token inválido (401)'; return null; }
  if(!r.ok){ $('autherr').textContent=' error '+r.status; return null; }
  $('autherr').textContent=''; return r.json(); }
async function load(){ const d = await api('/api/hub/overview'); if(!d) return;
  $('status').textContent = '· staging · ' + (d.generated_at || '');
  const st = d.state || {}; $('ov').innerHTML = '<div>roots=' + fmt(st.roots) + ' · artifacts=' + fmt(st.artifacts) +
    ' · packs=' + fmt(d.context_packs) + ' · devices=' + fmt(d.devices_count) + '</div><div class="muted">backup: ' +
    fmt((d.backups||{}).count) + ' · sync: ' + fmt((d.sync||{}).state) + ' · remote: ' + fmt((d.connect||{}).remote) + '</div>';
  $('ws').innerHTML = rows(d.workspaces, ['label','policy','uid','artifacts']);
  $('dev').innerHTML = rows(d.devices, ['name','fingerprint','created_at','revoked_at']);
  $('vault').innerHTML = rows(d.context_packs_list, ['id','title','created_at']);
  $('mis').innerHTML = '<h3>Planned</h3>' + rows(d.missions_planned, ['ref','name','status','type']) +
    '<h3>Completed</h3>' + rows(d.missions_completed, ['ref','name','status','type']);
  $('del').innerHTML = rows(d.recent_deliverables, ['title','type','status','external_id']);
  $('conn').innerHTML = rows(d.connections, ['name','type','status']);
  $('sch').innerHTML = rows(d.schedules, ['kind','ref','next_run_at','paused']);
  $('bk').innerHTML = '<div>count=' + fmt((d.backups||{}).count) + ' latest=' + fmt(((d.backups||{}).latest||{}).id) + '</div>';
  $('sec').innerHTML = rows(d.audit, ['ts','token','tool','status','duration_ms']);
}
document.addEventListener('DOMContentLoaded', () => { if(localStorage.getItem('hub_token')) { $('authbox').style.display='none'; load(); } });
</script></body></html>
"""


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
        ident = mcp_http.authenticate(raw)
        return bool(ident and ident.get("tools"))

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
