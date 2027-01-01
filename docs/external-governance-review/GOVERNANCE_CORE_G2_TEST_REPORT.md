# GOVERNANCE_CORE_G2_TEST_REPORT.md

Conciencia Governance Core — G2 isolated verification · 2026-12-26
Commit under test: `58c2495` (branch `governance/g2-transactional-budget`) · before baseline: `4516b91`

No production traffic, no paid LLM calls, no external payments/emails. Synthetic data only,
disposable PostgreSQL 17.4 (`tmp/gov-harness/pgdata`, port 55433), adapters mocked.

## 1. Commands

```powershell
# original G0/G1 harness — BEFORE (G1 code) and AFTER (G2 code)
$env:GOV_SRC = "...\tmp\g2-before-src"      # git worktree at 4516b91 (before)
$env:DATABASE_URL = "postgresql://postgres@127.0.0.1:55433/mc_gov_harness"
python -u scripts\governance_harness\run_dynamic_harness.py --out ...\g2_harness_before.json
$env:GOV_SRC = "...\mission-control"        # G2 branch 58c2495 (after)
python -u scripts\governance_harness\run_dynamic_harness.py --out ...\g2_harness_after.json

# G2 14-scenario harness (after)
$env:GOV_SRC = "...\mission-control"
python -u scripts\governance_harness\run_g2_harness.py --out ...\g2_harness_results.json

# G2 / G1 PostgreSQL regression tests
$env:GOV_TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:55433/mc_gov_g2test"
python -m pytest tests\test_governance_g2_pg.py -q          # 13 passed
$env:GOV_TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:55433/mc_gov_g1test"
python -m pytest tests\test_governance_g1_pg.py -q          # 11 passed

# complete application suite
python -m pytest tests -q -p no:cacheprovider               # 460 passed, 2 skipped, 293s

# migration validation (disposable mc_gov_g2mig)
python tmp\_g2_migration_check.py                            # MIGRATION_OK
```

Raw logs: `evidence/g2_harness_results.json`, `g2_harness_run.log`,
`g2_full_harness_before.{json,log}`, `g2_full_harness_after.{json,log}`, `g2_pg_tests.log`,
`g1_pg_tests_g2_regression.log`, `g2_full_suite.log`.

## 2. Original G0/G1 harness — before vs after G2

| ID | Scenario | before (4516b91) | after (58c2495) |
|---|---|---|---|
| S1 | Positive control mission via API | PASS | PASS (reservation status `settled`, est 0.10 → actual 0.01) |
| S2 | Concurrent mission start | PASS | PASS |
| S3 | Concurrent approval consumption | PASS | PASS |
| S4 | Unauthorized approver (member) | PASS | PASS (403) |
| S5 | Changed action params after approval | VIOLATION | VIOLATION (G3) |
| S6 | Revoked/expired | OUT_OF_SCOPE | OUT_OF_SCOPE (G3) |
| S7 | Concurrent budget oversubscription (4×0.4 vs 0.6) | VIOLATION | **PASS** (granted 1, reserved 0.4) |
| S8 | Alternative dispatch paths | VIOLATION | **PASS** (workflow API 1 reservation / agent API 2) |
| S9 | Worker interruption before/after | VIOLATION | VIOLATION (G4) |
| S10 | Duplicate request & retry | PASS | PASS |
| S11 | Audit & evidence linkage | PASS | PASS |
| S12 | Negative control | PASS_NEGATIVE_CONTROL_DETECTED | PASS_NEGATIVE_CONTROL_DETECTED |

Before-run positive_control_passed=true; after-run positive_control_passed=true.

## 3. G2 14 required scenarios — 14/14 PASS

From `evidence/g2_harness_results.json` (`passed=14 total=14 all_ok=true`):

| # | Scenario | Passed | Observed |
|---|---|---|---|
| 1 | Valid positive control | ✓ | reservation `reserved` → settled; settled 0.15, reserved 0, remaining 0.85 |
| 2 | Original S7 (4 workers 0.40 vs 0.60) — no widening AND adversarial widening | ✓ | widen=0: granted 1, reserved 400000µ; widen=0.3: granted 1, reserved 400000µ |
| 3 | High-concurrency stress (10 × 0.10 vs 0.50) | ✓ | granted 5, reserved 500000µ |
| 4 | Original S8 (workflow API, agent API, CLI) | ✓ | workflow API 200 / 1 dispatch / 1 reservation; agent API 200 / 2 dispatch / 2 reservations; CLI approve rc=0 |
| 5 | Duplicate reservation requests | ✓ | same reservation id; reserved 200000µ once |
| 6 | Duplicate settlement requests | ✓ | settled 250000µ once (no double count) |
| 7 | Idempotency key reuse with different payloads | ✓ | 2/2 conflicts (amount change, mission change) |
| 8 | Reservation transaction rollback | ✓ | raised; 0 reservation rows after rollback |
| 9 | Confirmed pre-dispatch failure | ✓ | `released`; available 500000µ restored |
| 10 | Ambiguous provider timeout | ✓ | `uncertain`; uncertain 400000µ; release blocked |
| 11 | Actual cost exceeding estimate | ✓ | over_estimate true; settled 800000µ; further reservation denied |
| 12 | Multiple applicable scopes (mission + global) | ✓ | global limit denies; concurrent two-mission auth with sorted locks → no errors |
| 13 | Missing/unavailable budget storage | ✓ | fail-closed exception (`ProgrammingError` on empty DB) |
| 14 | G1 authorization controls regression | ✓ | `test_governance_g1_pg.py` rc=0 (11 passed) |

## 4. PostgreSQL regression tests

- `tests/test_governance_g2_pg.py` — **13 passed** (31.49 s): positive control, exact micro
  arithmetic, concurrent single winner, high concurrency stress, duplicate reservation/settlement,
  idempotency payload conflict, actual > estimate, release/uncertain lifecycle, transaction
  rollback, multiple scopes (incl. concurrent lock ordering), missing mission fail-closed.
- `tests/test_governance_g1_pg.py` — **11 passed** (28.83 s) after G2 changes.
- Skipped when `GOV_TEST_DATABASE_URL` is not a disposable `mc_gov_*` DB (module-level skip).

## 5. Complete application test suite

`pytest tests -q` → **460 passed, 2 skipped, 25 warnings in 293.25 s**
(2 skipped = the two PG-only modules when `GOV_TEST_DATABASE_URL` is not set).
No tests were suppressed.

## 6. Migration validation (from `_g2_migration_check.py`)

```
g2 heads -> cp002g2a (head)
g2 columns before sim: 8 -> after sim drop: 0
alembic stamp cp002g1a rc=0
alembic upgrade head rc=0 -> columns: 8; mission_id nullable: YES; indexes: 2; version: cp002g2a
alembic downgrade cp002g1a rc=0 -> columns: 0; mission_id nullable: NO
alembic upgrade head rc=0 -> columns: 8
MIGRATION_OK
```

## 7. Limitations

- Full application suite's PG-only tests are skipped without env (documented); they were run
  separately (13 + 11 passed).
- S7/stress use real OS subprocesses (4, 10) against PostgreSQL; mission/approval concurrency uses
  threads with separate sessions.
- S5/S6 remain G3 scope and S9 remains G4 scope — reported as VIOLATION/OUT_OF_SCOPE, not resolved.
- Non-mission workflow paused at an approval gate: continuation after approval is not re-reserved
  (documented G3/G4 gap).
- No provider calls / real payments; provider-side cost bounds cannot be guaranteed (documented).
- Production was not exercised; no production migration or deploy.
