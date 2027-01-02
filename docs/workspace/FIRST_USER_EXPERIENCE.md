# First User Experience — v0.7.0 beta scenarios

Executed on Windows 11, Python 3.11.3, local profile (`setup --local`), paths with spaces, no Docker, no AI keys,
no account. Timings are wall-clock CLI runs from this host (startup ≈ 2.4 s per command included).

## Scenario 1 — Developer without Docker or AI

Flow: `setup --local` → `workspace add <folder>` → `scan` → `doctor` → `search` → `summary`.

| Step | Command | Time | Result |
|---|---|---|---|
| 1 | `conciencia setup --local` (fresh home, 42 tables) | 4.0 s | `[OK] Database/Schema/Runtime/Agents/Local admin` |
| 2 | `conciencia workspace add "<folder>"` | 2.7 s | `[OK] workspace root registered` + project |
| 3 | `conciencia workspace scan` | 13.4 s / 1 000 files (6.7 s in-process) | files, bytes, stack, excluded/secrets counters |
| 4 | `conciencia workspace doctor` | 3.2 s | DEGRADED (no metadata) → READY after `init`/metadata; per-check table |
| 5 | `conciencia workspace search "needle"` | 2.7 s (≈15 ms query) | results with path, snippet, sha256 |
| 6 | `conciencia workspace summary` | 3.2 s | observed / inferred / unavailable + sources |

- Steps: 6 commands. Errors: 0 in the happy path; negative case (`doctor` on empty home) prints `NOT_INITIALIZED`
  + `conciencia setup --local` with no traceback (exit 1).
- Instructions clarity: every non-ready state ends with a `Next step:` line.
- Useful result: yes — path + snippet + hash.

## Scenario 2 — Developer receiving an unfamiliar client repository

Flow: `conciencia workspace onboard <path> --json` (or `--out report.md`).

- Time: ≈ 3 s per invocation on the synthetic client repo (package.json + pyproject + .env + src).
- Output sections: stack (node+python), dependency manifests (react, httpx, requires-python >=3.11),
  architecture (top-level dirs), configuration (config files/CI), development requirements (declared + detected
  tools), test/build commands **detected and not executed** (`executed: false`), security observations
  (`.env present` warn, content never read), context pack id, next actions, observed/inferred/unavailable.
- Errors: malformed TOML → warning, never crash; missing path → exit 1 actionable.
- Nothing executed from the client repository.

## Scenario 3 — Developer using several IDEs/agents (MCP)

- `conciencia mcp serve` exposed the same workspace to Claude Code 2.1.220 (real client, connected) and Codex
  0.160.0 (configured, listed) — see `P1_MCP_INTEROPERABILITY_REPORT.md`.
- Consistency: every client resolves the same roots through the same service and DB; revocation is global.
- Pending: tool invocation inside the client (needs an LLM turn) and a second live client.

## Scenario 4 — Recovering context of an abandoned project

Flow: `conciencia workspace summary <root>` (+ `search` / `mission_list`).

- Produces in one command: git facts (branch, head, dirty count, last commit subject), stacked markers,
  indexed artifact count, last scan time, missions pending/completed, deliverables/evidence counts,
  explicit `unavailable` list when something cannot be observed.
- Time: 3.2 s. Useful result: yes; the summary distinguishes observed facts from inferences.

## Comparison with baseline (v0.6.1)

| Before (v0.6.1) | After (v0.7.0 P0/P1) |
|---|---|
| `init` wrote metadata but `project list` stayed empty | `init` registers root + project |
| No local index; no workspace search | FTS5 index + `workspace search` |
| `ask` summary duplicated lines, marked completed missions pending | deduplicated; terminal missions excluded; `coverage_scope` stated |
| Completed mission with empty outcome | outcome with sha256 digest + FINAL deliverable |
| No MCP | `conciencia mcp serve` (10 read-only tools) |
| No onboarding report | `workspace onboard` (read-only, not executed) |

## Issues found while testing (documented, not blocking beta)

1. CLI startup (~2.4 s) dominates every command; lazy imports recommended (see PERFORMANCE_BENCHMARK.md).
2. `workspace summary` ~380 ms (git subprocess per root) — cacheable.
3. Claude Code requires local-scope or interactive approval for project-scope MCP servers (UX note for the guide).
4. Codex MCP `Auth` column shows "Unsupported" in this CLI build (does not affect stdio servers).
