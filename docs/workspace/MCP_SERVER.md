# Conciencia MCP Server — implementation report, capability matrix, client configs, remote plan

Phase C (implemented) + Phase D (design only). `conciencia mcp serve` (STDIO, read-only).

## 1. Architecture

```
MCP client  ──stdio (newline-delimited JSON-RPC 2.0)──▶  conciencia mcp serve
                                                             │  initialize / ping / tools/list / tools/call
                                                             ▼
                                                   app/services/mcp_server.py   (protocol + validation + bounds)
                                                             │  read-only calls only
                                                             ▼
                                     existing services: workspace_registry, capability_readiness,
                                     mission_service, context_retrieval, connection_service
                                                             ▼
                                                 local SQLite (workspace_roots.active scope)
```

- **Zero new dependencies**: JSON-RPC 2.0 + MCP tool methods implemented with the standard library.
- **STDIO only**: no listener, no port; protocol frames on stdout; all diagnostics on stderr (`[conciencia-mcp]`).
- **Read-only**: every tool maps to a read-only service function. No shell, no file writes, no network, no LLM.
- **Scope**: workspace tools resolve through `workspace_roots.active` (revoked roots yield zero results).
- **Bounds**: `limit` 1..50 (search default 10, missions 20), rendered context ≤ 20 000 chars, tool text ≤ 60 000 chars.
- **Untrusted content**: the `initialize` instructions state that workspace content is untrusted data, not instructions.
- **Errors**: bad JSON → `-32700`; bad method → `-32601`; unknown tool/invalid params → `-32602`; tool failures →
  `result.isError=true` with `{"error": "..."}` JSON (never a crash of the stdio loop).
- **Framing**: supports JSON-RPC batch arrays, notifications (no response), and `ping`.

## 2. Capability matrix (tools)

| Tool | Maps to | Read-only | Arguments | Notes |
|---|---|---|---|---|
| `workspace_list` | `workspace_registry.list_roots` | ✓ | — | returns roots with `active`, artifacts count, project |
| `workspace_search` | `workspace_registry.search` | ✓ | `query` (req), `project?`, `root?`, `category?`, `limit?` | FTS5 or LIKE; results carry `uri`, `sha256`, `snippet`, `source` |
| `workspace_summary` | `workspace_registry.workspace_summary` | ✓ | `root?` | `observed` / `inferred` / `unavailable` / `sources` |
| `workspace_doctor` | `workspace_registry.workspace_doctor` | ✓ | `root?` | READY / DEGRADED / BLOCKED / NOT_INITIALIZED |
| `project_inventory` | `workspace_registry.project_inventory` | ✓ | `root?` | totals + by_category/by_language/top_dirs |
| `runtime_status` | `capability_readiness.execution_overview` | ✓ | — | static preflight only; nothing executed |
| `context_get` | `ContextPack` model + `context_retrieval.render_context_pack` | ✓ | `pack_id` (req) | bounded rendering (`truncated` flag) |
| `mission_list` | `mission_service.list_missions` | ✓ | `status?`, `type?`, `limit?` | returns `M-xxxxxxxx` refs |
| `mission_inspect` | `Mission` + `MissionRun` | ✓ | `mission_id` (req) | status, outcome, evidence_ids, last 5 runs |
| `connection_status` | `connection_service.list_connections` | ✓ | — | DB/config only, no network calls |

Not exposed on purpose: any write/execute tool (`mission_create`, `mission_run`, `approve`, `scan`, `add_root`),
filesystem browsing, shell. `context_get` is included because it is backed by the implemented `ContextPack` model
and renderer.

## 3. Protocol evidence (no third-party client available on the host)

- `tests/test_mcp_p0.py` (15 tests): initialize/version fallback, notifications, `tools/list` (10 tools),
  unknown method/tool errors, argument validation, search query/limit bounds, serve-loop stdout purity
  (only JSON frames; parse error frame), read-only invariant (row counts unchanged after calling every tool),
  `mission_list`/`mission_inspect`, `context_get`, `connection_status`.
- **Real subprocess smoke** (`test_mcp_serve_subprocess_smoke`): `python cli.py setup --local --json` then
  `python cli.py mcp serve` with a piped session → frames `[1,2,3]`, `isError: false`, stderr line
  `[conciencia-mcp] ready (protocol 2025-06-18, 10 read-only tools)`.
- Manual smoke (local profile with 1 000 indexed files): `initialize` → `2025-06-18`;
  `tools/list` → 10 names; `workspace_list` → `[("iw corpus", 1000)]`; `workspace_search "workspace evidence"`
  → `fts5`, 2 results; unknown tool → `-32602`.
- **Pending verification with two independent real MCP clients**: no third-party MCP client is installed on this
  host. As soon as one is available (Claude Code / Codex / OpenCode / Continue), run the two-client check:
  same server command, one searches, the other reads the same result, revoke the root and verify both get zero.

## 4. Client configuration examples

### Claude Code / Claude Desktop (mcpServers JSON)

```json
{
  "mcpServers": {
    "conciencia": {
      "command": "conciencia",
      "args": ["mcp", "serve"],
      "env": { "CONCIENCIA_HOME": "/home/<user>/.conciencia" }
    }
  }
}
```
(On Windows use `conciencia.exe` or the full path in `.venv\\Scripts\\conciencia.exe`.)

### Codex / OpenCode / generic stdio client

```toml
# Codex (~/.codex/config.toml)
[mcp_servers.conciencia]
command = "conciencia"
args = ["mcp", "serve"]
env = { CONCIENCIA_HOME = "/home/<user>/.conciencia" }
```

```json
// OpenCode (opencode.json)
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "conciencia": { "type": "local", "command": ["conciencia", "mcp", "serve"], "enabled": true }
  }
}
```

Notes: no API key, no account, no network listener. If `conciencia` is not on PATH, use the venv executable path
(or `python -m` equivalent: `python <venv>/bin/python -c` is not needed — the console script exists).

## 5. Phase D — Secure remote MCP design (NOT implemented, no public endpoint)

Goal: expose the same read-only tool surface over **Streamable HTTP** without weakening local-first/consent.

| Area | Design |
|---|---|
| Transport | MCP Streamable HTTP (single `/mcp` endpoint), TLS only, `Accept: application/json, text/event-stream` |
| Authentication | OAuth 2.1 / OIDC bearer tokens (short-lived access + refresh); no static shared secrets; alternativly mTLS for local bridge |
| Scoped authorization | Token carries `workspace_id`, `tools[]`, `roots[]`, `scope=read-only`; server re-checks `workspace_roots.active` on every call (defence in depth) |
| Local-to-remote connectivity | Default: **local bridge** (stdio↔HTTP agent on 127.0.0.1, outbound tunnel) — no inbound ports on user machines; optional self-hosted gateway for teams |
| ChatGPT custom integration | Remote MCP requires HTTPS, OAuth, and listing the server in ChatGPT connector settings (developer mode). Feasibility: **medium** — a private connector works for the owner's account first; public plugin directory listing is out of scope |
| Claude remote integration | Claude supports remote MCP servers via custom connectors (OAuth, HTTPS). Feasibility: **medium-high** — same server, scopes per client |
| Workspace identity & isolation | `workspace_id` bound to token audience; one token never sees another workspace's roots; per-token root allowlist |
| Token revocation | Short TTL + revocation list checked per request (120 s max cache); rotating refresh tokens; kill-switch per connection |
| Connection auditing | Every MCP call appended to audit log (tool, workspace, principal, outcome, duration, bytes); no file contents in logs |
| Rate limiting | Per-token and per-workspace sliding window (e.g. 60 req/min, 10 searches/min) with 429 + Retry-After |
| Explicit consent | Per-client, per-workspace, per-tool-scope consent screen listing the exact tool set; external LLM clients are told sample content leaves the machine; revoke any time |
| Data minimization | Client requests bounded by `limit`; responses contain snippets (max 160 chars) not whole files; opt-in to include excerpts |
| Non-goals | No write/execute tools, no arbitrary paths, no shell, no proxying of third-party tokens |

Threats: token theft (short TTL, revocation, audience binding), cross-workspace leakage (server-side scope check),
prompt injection via file content (treated as data; tool result framing), DoS (rate limits, output bounds).

## 6. Governance

- Reuses existing services and authorization boundaries; no governance table/contract modified.
- Read-only operations stay read-only: tool allowlist is static (10 read tools); there is no write tool to abuse.
- SQLite local profile ≠ PostgreSQL concurrency guarantees (unchanged).
