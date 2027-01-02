# v0.7.0 Acceptance Update (update3.2)

## CI (final)

- `c93bd79` → run `53203478119` success 8/8; `7d12e0d` → `53203411500` success 8/8.
- release-artifacts green again (wheel+sdist audit, wheel-from-sdist, clean-venv install, setup/doctor/demo).

## MCP — official SDK validated (was pending)

Official `mcp` Python SDK client (`pip install mcp` in an isolated venv) against `cli.py mcp serve`:
- `initialize` OK → server_info `conciencia`, protocolVersion `2025-06-18`
- `list_tools` → **10 tools**
- `call_tool workspace_list` → `is_error: false`
- `call_tool workspace_search {query:"needle", limit:2}` → `is_error: false`, content returned
- `call_tool nope_tool` → `MCPError: Unknown tool: nope_tool` (JSON-RPC -32602, as designed)

Still pending: second live external client (Codex config listed but handshake unconfirmed; OpenCode/OpenClaw not run),
and in-client tool invocation (requires an LLM turn).

## Intelligent Shell — per-intent dispatch honesty

| Intent | Dispatch | Delivers result? |
|---|---|---|
| projects.list | `project_list` (with git metadata) | ✅ direct |
| files.recent | **`workspace recent`** (new: workspaces_registry.recent_artifacts, mtime desc, active roots) | ✅ direct (verified on real corpus: returns files + mtime) |
| search.files | `nav_cmd` | ✅ direct |
| workspace.summary | `workspace summary` | ✅ direct |
| projects.diagnose | `workspace doctor` | ✅ direct |
| agents.status | `runtime list` | ✅ direct |
| missions.pending | `mission list` | ✅ direct |
| attention.list | `approvals` | ✅ direct |
| help | `actions` | ✅ direct |
| changes.recent | prints `Next: conciencia work timeline` (declares limitation) | ⚠ declared limitation, no direct dispatch yet |
| costs.summary | prints `Next: conciencia economics summary` (declares limitation) | ⚠ declared limitation, no direct dispatch yet |
| ask.mission | `ask_cmd` proposal | ✅ direct (no execution) |
| runtime.route | proposal payload only | ✅ (never executes) |
| ambiguous / unsupported / requires_ai / requires_authorization | message + suggestions | ✅ declares limitation |

## files.recent real check

Ran `conciencia workspace recent --json --limit 3` against the test home with the demo corpus → returns items ordered by
mtime with `rel_path`, `uri`, `category`, `mtime`, `sha256` (count 2 for the demo corpus).

## Benchmarks (unchanged this round)

1k/10k numbers from the previous sprint stand (rescan 3.41 s, search p95 252.6 ms, mem 44.8 MB at 10k; scan initial
167.8 s; startup 3.77 s under load). Re-running benchmarks under quiet conditions + lazy imports remain on the backlog.
