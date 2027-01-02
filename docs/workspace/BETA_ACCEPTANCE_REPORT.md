# Beta Acceptance Report — Intelligent Workspace v0.7.0 (sprint close)

Branch `feat/intelligent-workspace-p0` based at `fd5e8c3` + sprint commits (this round).
Base relation: `release/v0.6.1-developer-experience` (PR #4, draft). No merge, publish or deploy.

## Gate status

| Gate | Status | Evidence |
|---|---|---|
| Real user feedback (Windows original, Py 3.11.9) | ✅ recorded | REAL_USER_FEEDBACK.md (install ok, 42 tables, 11 agents, 606 files in 6.21 s, onboarding ContextPack) |
| IW-001..IW-006 fixes + reproduction tests | ✅ | tests/test_shell_router.py; 93 passed across shell/P0/MCP/security/DX suites |
| Intelligent shell (deterministic router ES/EN/PT) | ✅ | shell_router.py + INTELLIGENT_SHELL_SPEC.md |
| Performance engine | 🟡 partial | incremental scan + batch + N+1 + fallback AND; 1k measured; 10k measured in this sprint run; targets not all met (see PERFORMANCE_OPTIMIZATION_REPORT.md) |
| Adaptive diagnostics | 🟡 partial | monorepo nested detection (IW-004) + project git meta (IW-005) + version 0.7.0 (IW-006); env-var names / tool versions / 3-dimension matrix pending (ADAPTIVE_DIAGNOSTICS_REPORT.md) |
| MCP interoperability | 🟡 partial | Claude Code connected ✔; 2nd live client, in-client invocation, official SDK pending (MCP_INTEROPERABILITY_FINAL.md) |
| Security regression | ✅ | SECURITY_REGRESSION_REPORT.md (secret redaction, revocation purge, injection-as-data, shell never executes) |
| PG G1–G4 | ✅ unchanged | 66 passed (embedded PostgreSQL 16.2) prior run; governance code untouched this sprint |
| CI of base 9410fbd → green | ✅ | run `53196132506` success 8/8 jobs |
| CI of sprint commit | ⏳ | triggered by push of feat/** (see run list) |
| Wheel/sdist audit | ⏳/✅ | audit script + release-artifacts job in CI on push; PEM fixture fix already in branch |
| Bilingual docs (EN/ES) | ✅ | BETA_TESTER_GUIDE.md (EN+ES) |

## Deliverables (docs/workspace/)

REAL_USER_FEEDBACK.md · PERFORMANCE_OPTIMIZATION_REPORT.md · INTELLIGENT_SHELL_SPEC.md ·
ADAPTIVE_DIAGNOSTICS_REPORT.md · MCP_INTEROPERABILITY_FINAL.md · SECURITY_REGRESSION_REPORT.md ·
BETA_ACCEPTANCE_REPORT.md (+ previous evidence pack files).

## Version

Coherent **0.7.0** across pyproject, `CLI_VERSION`, API fallback, frontend package.json, README badge
(test `test_iw006_version_is_coherent_070`).

## Recommendation

**GO for a limited local beta** (developer testers, local CLI + onboarding + search + Claude Code MCP,
corpora ≤ ~2 000 files).
**NO-GO for wider beta / public release** until: (a) MCP validated with two live clients + in-client invocation +
official SDK, (b) performance targets for 10k met with comparative benchmarks, (c) stacked Draft PR opened
(GitHub API still returns 401 with the session token — no auth changes were made) and reviewed, (d) owner approval.
