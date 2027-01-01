# MCP Interoperability — Final status (v0.7.0 beta)

Server: `conciencia mcp serve` (STDIO, read-only, 10 tools, zero new dependencies). See `MCP_SERVER.md` for the
capability matrix and client config examples.

## Validated

| Check | Evidence |
|---|---|
| Handshake + version negotiation (protocol level) | 15 tests (`tests/test_mcp_p0.py`): initialize 2025-06-18, fallback for unknown versions, notifications, ping |
| 10 tools discovered | `tools/list` → exact 10 names; read-only invariant test (row counts unchanged after calling all tools) |
| Tool errors / limits / disconnects | unknown tool → -32602; invalid params → -32602; bad JSON → -32700; unknown method → -32601; tool failure → `isError: true`; EOF exits 0; stdout only JSON frames |
| Windows paths with spaces | wheel installed in spaced venv; home, corpus, wrapper and client dir with spaces |
| Install from wheel outside repo | Claude Code connected to a wheel-installed `conciencia.exe` from `…\conciencia wheel venv 07` |
| Real client #1 | **Claude Code 2.1.220** → `claude mcp list`: `conciencia: … - ✔ Connected` (local scope with wrapper `.cmd`) |
| Revocation + permission re-validation | `revoke_root` purges artifacts + FTS + derived ContextPacks; `workspace_search` → 0; `context_get` → error |
| ContextPack shared | `context_get` returns the stored onboarding pack (bounded); available to any client sharing the same `CONCIENCIA_HOME` |
| Project/context isolation | every workspace tool filters by active `workspace_roots`; root filter in `workspace_search`; revoked roots invisible |

## Not validated (honest pending list)

1. **Second live external client** — Codex 0.160.0: server registered (`codex mcp list` → enabled) but its model-free
   handshake could not be confirmed; OpenCode 1.18.30 and OpenClaw were not exercised.
2. **Tool invocation inside a client** (both clients) — requires an LLM turn / interactive session; only
   protocol-level invocation (subprocess session) and health check were exercised.
3. **Official MCP SDK client** (`pip install mcp`) — not run in this round.
4. **End-to-end prompt injection through a client LLM** — server-side controls verified (read-only allowlist,
   content treated as data, no shell tool), but the client-LLM behaviour is out of our control.

No public endpoint, no real credentials, no auth changes were made.
