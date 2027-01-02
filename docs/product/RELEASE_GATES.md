# Release Gates — v0.6.1 (RC) and v0.7.0 (beta candidate)

## v0.6.1 — Developer Experience (release branch `release/v0.6.1-developer-experience`, PR #4 draft)

| Gate | Status | Evidence |
|---|---|---|
| A baseline | ✅ | BASELINE.md (484 passed / 4 skipped baseline) |
| B core DX | ✅ | paths, bootstrap, doctor/health/status, simulated provider; 24 tests |
| C first mission | ✅ | `conciencia demo` local + CI + docker smoke |
| D distribution | ✅ | CI matrix 3 OS; docker-quickstart-smoke; wheel+sdist audit; wheel from sdist; publish dry-run (release-artifacts) |
| E RC | ✅ | backend + frontend CI PASS; PG G1–G4 66 passed; clean install benchmark (T0→T4 141.98 s cold / 137.79 s cached) |
| Owner gates | ⏳ | merge PR #4 → tag v0.6.1 → PyPI trusted publishing (guide provided) |

## v0.7.0 — Intelligent Workspace beta candidate (branch `feat/intelligent-workspace-p0`)

| Gate | Status | Evidence |
|---|---|---|
| P0 validation | ✅ | P0_VALIDATION_REPORT.md; PG G1–G4 66 passed; revocation/injection/redaction tests |
| P1 MCP | 🟡 | 10 read-only tools + protocol tests + Claude Code connected; **pending**: 2nd live client, in-client invocation, official SDK |
| Performance | 🟡 | 10k: rescan 3.41 s ✅, search p95 252.6 ms ✅, mem 44.8 MB ✅; scan 167.8 s ❌ (target ≤60 s); startup ≤1 s ❌ |
| Shell | ✅ | deterministic router ES/EN/PT; IW-001..006 fixed with reproduction tests; files.recent returns files |
| Docs EN/ES | ✅ | BETA_TESTER_GUIDE (EN+ES) + docs/workspace pack |
| CI | 🔄 | run 53200934411: 7/8 jobs green; `release-artifacts` failed on synthetic ghp_ fixture → fixed in 7d12e0d (audit strict, fixture literal split); re-run pending |
| Wheel/sdist audit | ✅ (local) | v0.7.0 wheel 447 416 B / sdist 455 810 B — clean after fixture fix |
| Owner gates | ⏳ | stacked Draft PR (blocked by API 401 → manual), merge, release tag, publication |

## Acceptance checklist (beta)

- [x] Local-first install without account/telemetry/API keys (Windows verified; 3-OS CI matrix)
- [x] Authorized roots only; revocation purges index + FTS + derived context packs
- [x] Search offline with source references; summaries separate observed/inferred/unavailable
- [ ] Two live MCP clients + in-client invocation + official SDK
- [ ] 10k initial scan ≤ 60 s; CLI startup ≤ 1 s
- [ ] Stacked Draft PR opened & reviewed; owner approval for merge/release

## Recommendation

v0.6.1: **GO for merge/PyPI on owner approval.** v0.7.0: **GO for limited local beta** (Claude Code MCP, ≤ ~2k files);
**NO-GO for broader release** until the three unchecked items above are closed.
