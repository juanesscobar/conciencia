# MCP Gateway Interoperability Report (Update 3.6, Phase F — design; STDIO preserved)

## Preserved today

- Local STDIO server `conciencia mcp serve` (read-only, 10 tools) — validated with the official `mcp` Python SDK
  (initialize / list_tools / call_tool) and Claude Code (`✔ Connected`), plus protocol tests.
- Tool allowlist unchanged; content treated as untrusted data; no shell/filesystem-exposing tool.

## Streamable HTTP gateway (design — NOT implemented, NOT deployed)

- Single `/mcp` endpoint over TLS using MCP Streamable HTTP transport; OAuth 2.1/OIDC (reuse Hub auth) with
  short-lived access tokens; audience binding per client (ChatGPT / Claude web / Claude Code / Codex / OpenClaw / SDK).
- Authorization tuple per call: `(user, device, workspace, context_pack_scope, tool)`. Revalidated on **every** call
  (revocation takes effect immediately). Read-only tools only in phase 1.
- Volume limits: max `limit` per call, response byte cap, rate limit per token/workspace (429 + Retry-After).
- Untrusted content: tool results marked as data; instructions in `initialize`; no write/execute tools; no token
  forwarding between services.
- Audit: every gateway call logged (tool, principal, workspace, outcome, bytes, duration) without content.
- Clients: ChatGPT custom connector (HTTPS+OAuth, developer mode), Claude web custom connector, Claude Code/Codex/OpenClaw
  via `--transport http`-style config, official SDK.
- Explicit consent per workspace before any content leaves the machine; gateway never bypasses `workspace_roots.active`.

Not validated: no gateway exists yet; client-specific flows documented from their current docs must be re-checked at
implementation time.
