# P1 MCP Interoperability Report (v0.7.0 beta)

Branch `feat/intelligent-workspace-p0`, HEAD `9410fbd` (+ local commits of this round).
Server: `conciencia mcp serve` (STDIO, read-only, 10 tools, zero new dependencies).

## 1. CI evidence (green)

Run `53196132506` on commit `9410fbd` → **completed / success**, all 8 jobs:
`backend` ✅ · `frontend` ✅ · `docker-quickstart-smoke` ✅ · `release-artifacts` ✅ ·
`cli-clean-install (ubuntu, windows, macOS)` ✅.
Earlier run `53195967964` (10d3d9b) was green except the queue; the release-artifacts failure on `53195510141`
was a test-fixture literal in the sdist and is fixed.
https://github.com/juanesscobar/conciencia/actions/runs/53196132506

## 2. Stacked Draft PR

GitHub API returned **401 Unauthorized** for the session token when creating the PR (same token family used for
PR #4 earlier); no auth changes were made. The branch is pushed; create the stacked draft PR manually against
`release/v0.6.1-developer-experience` (not v2-refactor — that would duplicate PR #4):
`https://github.com/juanesscobar/conciencia/compare/release/v0.6.1-developer-experience...feat/intelligent-workspace-p0`

## 3. Real MCP clients on this host

Installed wheel in a clean venv outside the repo (spaces in paths everywhere):
venv `…\Temp\conciencia wheel venv 07`, home `…\Temp\mcp test home 07`, corpus `…\Temp\mcp corpus 07\demo project`,
wrapper `…\Temp\mcp wrappers 07\conciencia mcp serve.cmd`, client dir `…\Temp\mcp client claude 07`.

| Client | Version | How configured | Result |
|---|---|---|---|
| **Claude Code** | 2.1.220 | `claude mcp add -s local conciencia -- "<wrapper.cmd>"` (local scope; project `.mcp.json` required interactive approval) | `claude mcp list` → **`conciencia: … - ✔ Connected`** — real-client handshake OK with spaced paths and wheel-installed binary |
| **Codex** | 0.160.0 | `CODEX_HOME` temp dir with `[mcp_servers.conciencia] command = "<wrapper>"` | `codex mcp list` → listed, `enabled` (Auth column: Unsupported for this CLI build). Live handshake not confirmed via a model-free codex command |
| OpenCode | 1.18.30 | available (`opencode mcp` subcommand) | not exercised in this round |
| OpenClaw | present | — | not exercised in this round |

## 4. Checks required by the prompt

| Check | Status | Evidence |
|---|---|---|
| Handshake + version negotiation | ✅ | Claude Code `✔ Connected`; protocol tests (`initialize` 2025-06-18, fallback for unknown version) |
| Discovery of the 10 tools | ✅ protocol-level / ⚠ via real client | `tools/list` → 10 names (test + smoke); Claude Code health check handshakes; listing tools inside the client UI not captured non-interactively |
| Tool invocation through a real client | ⚠ **pending** | requires an LLM turn inside the client (would consume the user's model quota); covered at protocol level incl. subprocess `mcp serve` session |
| Error handling / disconnects | ✅ protocol-level | unknown tool → -32602; bad JSON → -32700; unknown method → -32601; tool error → `isError:true`; unknown notification ignored; EOF exits 0 |
| Context consistency between clients | ⚠ pending (needs 2nd client live) | same DB/roots are served to any client (single `CONCIENCIA_HOME`); Claude-connected test read via same server code |
| Windows + paths with spaces | ✅ | whole chain (venv, home, corpus, wrapper, client dir) used spaces |
| Wheel install outside the repo | ✅ | venv `conciencia wheel venv 07` installed `conciencia_platform-0.6.1-py3-none-any.whl`; `--version` and `setup --local` OK |
| Compatibility with official MCP SDKs | ⚠ **pending** | server implements JSON-RPC 2.0 + MCP tool methods; an SDK client (`pip install mcp`) was not run in this round |

## 5. Honest conclusion

One real client (Claude Code) completed the MCP handshake end-to-end on Windows with spaced paths and a
wheel-installed server. Codex registers the server but its model-free handshake could not be confirmed.
The remaining required evidence — tool invocation through two independent clients and an official SDK client —
is **pending** and is listed as a release gate for the beta, not claimed as done.
