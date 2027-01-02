# GOVERNANCE_CORE_G4_TEST_REPORT.md

Conciencia Governance Core — G4 Reliable Execution & Recovery
Branch `governance/g4-reliable-execution` · 2026-12-27
Environment: Windows, Python 3.11.3 venv, disposable PostgreSQL 17.4
(`tmp/gov-harness/pgdata`, port 55433; DBs `mc_gov_g4test`, `mc_gov_g4mig`,
`mc_gov_harness_g4a`, `mc_gov_harness_g4b`), synthetic data, mocked providers
with a file-based provider-side effect ledger, independent worker processes,
deterministic crash injection. No paid calls, real payments, emails, production
traffic or customer operations.

## 1. Summary

| Suite | Result | Evidence |
|---|---|---|
| G4 PostgreSQL tests (`test_governance_g4_pg.py`) | **19 passed** | `evidence/g4_pg_tests.txt` |
| G1+G2+G3+G4 PG regression | **66 passed** | `evidence/g4_regression_pg.txt` |
| Canonical JSON tests (`test_canonical_json.py`) | **24 passed** | ran with G4 tests earlier / G3 evidence |
| G4 harness (`run_g4_harness.py`) | **20/20 PASS** (G4-20 audit tamper: not implemented, documented) | `evidence/g4_harness_results.json`, `g4_harness_run.log` |
| Original harness BEFORE (G3 worktree `ae5a49c`) | S9 VIOLATION; rest PASS; S12 negative control | `evidence/g4_full_harness_before.json` |
| Original harness AFTER (G4 branch) | **S9 PASS**; S1–S8, S10, S11 PASS; S12 negative control | `evidence/g4_full_harness_after.json` |
| Full application suite | **484 passed, 4 skipped, 0 failed** | `evidence/g4_full_suite.txt` |
| Migration `cp002g4a` upgrade/downgrade/upgrade | **MIGRATION_OK** (35+12 cols, 5 idx → 0 → 35+12/5) | `evidence/g4_migration_check.txt` |
| RFC 8785 interop vs Node reference | **10/10 matched** | `evidence/g4_rfc8785_interop.json` |

## 2. Required G4 scenarios → coverage

| # | Required scenario | Test / harness | Result |
|---|---|---|---|
| 1 | Valid positive execution control | `test_01`, G4-1 | PASS |
| 2 | Original S9 crash recovery | `test_02`, G4-2, original harness S9 after | PASS |
| 3 | Crash before intent commit | `test_03`, G4-3 | PASS |
| 4 | Crash after commit and before dispatch | `test_04`, G4-4 (independent worker process) | PASS |
| 5 | Crash after provider side effect and before persistence | `test_05`, G4-5 (independent crash worker + ledger) | PASS |
| 6 | Duplicate worker claims | `test_06`, G4-6 | PASS |
| 7 | Lease expiration and stale-worker fencing | `test_07`, G4-7 | PASS |
| 8 | Idempotent provider retry | `test_08`, G4-8 (same key, ledger 2 calls / 1 execution) | PASS |
| 9 | Non-idempotent provider ambiguous outcome | `test_09`, G4-9 | PASS |
| 10 | Duplicate settlement | `test_10`, G4-10 | PASS |
| 11 | Uncertain reservation retention | `test_11`, G4-11 | PASS |
| 12 | Authorized manual reconciliation | `test_12`, G4-12 | PASS |
| 13 | Concurrent recovery attempts | `test_13`, G4-13 | PASS |
| 14 | Storage failure and fail-closed behavior | `test_14` (workflow claim failure → run failed, no dispatch), `test_17`; G4-14 | PASS |
| 15 | Audit transaction rollback | `test_15`, G4-15 | PASS |
| 16 | Authorization-to-execution-to-evidence linkage | `test_16`, G4-16 | PASS |
| 17 | Protected direct WebMCP/agent execution coverage | `test_17`, G4-17 | PASS |
| 18 | Positive and negative controls | `test_18`, G4-18 | PASS |
| 19 | Complete G1/G2/G3 regression tests | 66 PG tests; G4-19 (G1/G2/G3 pytest); original harness | PASS |
| 20 | Audit tamper detection, if implemented | G4-20 → NOT implemented; explicitly documented | N/A (documented) |

## 3. Original harness before/after

Before (worktree at G3 `ae5a49c`): `S1..S8 PASS, S9 VIOLATION, S10 PASS, S11
PASS, S12 PASS_NEGATIVE_CONTROL_DETECTED`.
After (G4 branch): `S1..S9 PASS, S10 PASS, S11 PASS, S12
PASS_NEGATIVE_CONTROL_DETECTED`.

S9 adaptation (backward compatible): when `app.services.execution_service` is
importable, S9 runs the G4 outbox crash scenario with `worker_g4_crash.py`:
(a) crash after claim, before dispatch → requeued, executed once after recovery;
(b) crash after mocked external side effect, before local persistence →
reconciling, reservation `uncertain` retained, not auto-redispatched, authorized
reconciliation verified → settled. On pre-G4 code, S9 keeps the legacy crash
worker (VIOLATION).

## 4. G4 harness (20 scenarios) — 20/20 PASS

`G4-1` positive execution control · `G4-2` S9 crash recovery · `G4-3` crash
before intent commit · `G4-4` crash after commit before dispatch · `G4-5` crash
after provider effect before persistence · `G4-6` duplicate worker claims ·
`G4-7` lease expiry + stale fencing · `G4-8` idempotent provider retry ·
`G4-9` non-idempotent ambiguous outcome · `G4-10` duplicate settlement ·
`G4-11` uncertain reservation retention · `G4-12` authorized reconciliation ·
`G4-13` concurrent recovery attempts · `G4-14` storage failure fail-closed ·
`G4-15` audit transaction rollback · `G4-16` authorization→execution→evidence
linkage · `G4-17` protected direct WebMCP/agent coverage · `G4-18` positive and
negative controls · `G4-19` G1/G2/G3 regression tests · `G4-20` audit tamper
detection (not implemented; `not_implemented: true`, documented).

## 5. LeakHunter flake investigation & verification

- Failure: `tests/test_leadhunter_e2e.py::TestJobExecution::test_execute_job_sync`
  (`ObjectDeletedError` on `LeadHuntRun`, then `PendingRollbackError`).
- Root cause: `create_job` unconditionally started a daemon worker thread while
  the test also executed `_execute` synchronously; both sessions shared the
  single in-memory SQLite StaticPool connection, interleaving transactions.
- Fix: `create_job(start_thread=...)`; synchronous tests pass
  `start_thread=False`. No test suppressed or removed.
- Verification: full suite **484 passed, 4 skipped, 0 failed**; isolated e2e
  passed; the previously failing test passes in the full suite.

## 6. RFC 8785 interoperability

Independent reference: Node.js (`JSON.stringify` + UTF-16 key sort).
10 vectors compared; 10 matched (numbers including RFC vector, -0, 1e21, 1e-7,
1e16, 5e-324; strings/escapes/unicode; nested arrays/objects; UTF-16 key order).
Evidence: `evidence/g4_rfc8785_interop.json`.

## 7. Migration log (disposable `mc_gov_g4mig`)

```
alembic stamp cp002g3a rc= 0
alembic upgrade head rc= 0
after upgrade: 35 intent cols, 12 attempt cols, 5 indexes, version cp002g4a
alembic downgrade cp002g3a rc= 0
after downgrade: 0 0 0 version cp002g3a
alembic upgrade head rc= 0
after re-upgrade: 35 intent cols, 12 attempt cols, 5 indexes, version cp002g4a
MIGRATION_OK
```
