# Beta Readiness Report — Conciencia Intelligent Workspace v0.7.0 (beta candidate)

Branch `feat/intelligent-workspace-p0` (HEAD `9410fbd` + local commits of this round) ·
Base `release/v0.6.1-developer-experience` (PR #4, unmerged, draft) · No merge, no release, no deploy.

## 1. Gate status

| Area | Status | Evidence |
|---|---|---|
| Repo/branch | ✅ | HEAD verified; feature branch pushed; v0.6.1 remains draft PR #4 (stacked — do not target v2-refactor directly) |
| CI (push `9410fbd`) | ✅ | run `53196132506` completed/success — 8/8 jobs (backend, frontend, docker-quickstart-smoke, release-artifacts, cli-clean-install ubuntu/windows/macOS) |
| PG governance G1–G4 | ✅ | 66 passed on embedded PostgreSQL 16.2 (isolated `mc_gov_test`) |
| Wheel/sdist | ✅ | 441 097 B / 445 809 B; audit clean after PEM fixture fix; wheel-from-sdist + clean venv install in CI `release-artifacts` |
| MCP protocol (unit + subprocess) | ✅ | 15 tests: initialize/tools/list/call, errors, bounds, stdout purity, read-only invariant |
| MCP real client (1 of 2) | ✅ partial | Claude Code 2.1.220: `✔ Connected` (local scope, wrapper .cmd, spaced paths, wheel-installed server) |
| MCP real client (2 of 2) / tool calls via client | ⚠ **pending** | Codex 0.160.0 config listed + enabled (live handshake not confirmed model-free); OpenCode/OpenClaw not exercised; in-client tool invocation needs an LLM turn |
| MCP official SDK client | ⚠ **pending** | JSON-RPC 2.0 + MCP methods implemented; `mcp` Python SDK client not run this round |
| Security acceptance | ✅ | secret redaction in excerpts (`redact_secrets`), synthetic secret test (index/responses), revocation purges ContextPacks + artifacts + FTS, injection-as-data test, tool audit table (10 tools, all read-only) |
| Performance 1k | ✅ measured | startup 2.37 s; scan 6.72 s; search p50 14 ms / p95 22 ms; summary p50 381 ms; peak 4.6 MB |
| Performance 10k | ✅ measured / ❌ targets missed | scan 194 s (target ≤60 s), search p95 364 ms (target ≤300 ms), rescan 16 s (no incremental), memory 47 MB ✅ |
| First-user scenarios | ✅ | 4 scenarios documented in FIRST_USER_EXPERIENCE.md (times, steps, gaps) |
| Stacked Draft PR (API) | ⚠ blocked | GitHub API 401 with session token (no auth changes made); manual compare URL provided |
| Docs | ✅ | 6 beta files + earlier evidence pack in `docs/workspace/` |

## 2. What is ready for beta testers

- Local-first install: Python 3.11+, no Docker, no account, no API keys, no telemetry (`setup --local`).
- `workspace add/list/remove/scan/search/doctor/summary/onboard` with honest `observed / inferred / unavailable`.
- `conciencia mcp serve` read-only stdio server (10 tools), no listener.
- Secret redaction + revocation of derived data.
- Bilingual beta guide: `BETA_TESTER_GUIDE.md`.

## 3. Risks / open items

1. **MCP interoperability evidence incomplete** (second live client + in-client tool calls + official SDK).
   Required before calling P1 accepted; not blocking a *local* beta with Claude Code-only guidance.
2. **Performance targets missed at 10k** (scan, search p95, incremental). Acceptable for beta corpora ≤ ~2k files;
   fixes specified (incremental rescan, batch inserts, join fix, lazy imports) — each needs before/after bench.
3. **Draft PR blocked by API 401** → create manually:
   `https://github.com/juanesscobar/conciencia/compare/release/v0.6.1-developer-experience...feat/intelligent-workspace-p0`.
4. **Privacy residual**: pattern-based secret redaction; local DB unencrypted; excerpts may be stale until re-scan.
5. **Alembic**: PostgreSQL deployments still need an additive migration for `workspace_*` tables (documented ADR-0005).
6. **Version**: repo still reports 0.6.1 (CLI/pyproject); v0.7.0 bump proposed but **not applied** pending versioning review
   (tests in the branch assert 0.6.1).

## 4. Recommendation

**GO for a limited local beta (developers, Claude Code MCP, ≤ ~2 000 files)** with the honest limitations above.
**NO-GO for a wider beta / public release** until: (a) MCP validated with two live clients + official SDK,
(b) 10k performance fixes landed with comparative benchmarks, (c) stacked Draft PR opened and reviewed,
(d) owner approval for merge/release. No unauthorized actions taken (no merge, publish, deploy or public endpoint).
