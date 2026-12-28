# GOVERNANCE_CORE_G1_TEST_REPORT.md

Conciencia Governance Core — G1 isolated verification (local) · 2026-12-26
Commit under test: `4516b91` (branch `governance/g1-atomic-authorization`) · baseline: `28242dc`
No production traffic, no paid LLM calls, synthetic data only.

## 1. Environment

- Disposable PostgreSQL 17.4 cluster (`tmp/gov-harness/pgdata`, trust auth, port 55433).
  Databases: `mc_gov_harness` (dynamic harness), `mc_gov_g1test` (G1 PG pytest), `mc_gov_g1mig` (migration validation).
- Source pin for "before" harness: git worktree at `23bfbe7` (`tmp/gov-harness/src-23bfbe7`).
- "After" harness: repository branch `governance/g1-atomic-authorization` @ `4516b91`.
- Adapters mocked (synthetic `DispatchResult`, no network). Python 3.11.3 venv.

## 2. Commands executed

```powershell
# 1) G1 PostgreSQL regression tests (11 tests)
$env:GOV_TEST_DATABASE_URL = "postgresql://postgres@127.0.0.1:55433/mc_gov_g1test"
python -m pytest tests/test_governance_g1_pg.py -q
# -> 11 passed, 22 warnings in 41.56s

# 2) Complete existing application test suite — G1 branch (rerun)
python -m pytest tests -q -p no:cacheprovider
# -> 460 passed, 1 skipped, 24 warnings in 298.40s
#    (1 skipped = test_governance_g1_pg module: GOV_TEST_DATABASE_URL not set)

# 3) Complete existing application test suite — G0 baseline worktree (28242dc)
cd tmp/g1-baseline/backend ; python -m pytest tests -q -p no:cacheprovider
# -> 460 passed, 24 warnings in 330.39s

# 4) G0 harness — BEFORE (G0 code 23bfbe7, G1-aware runner)
$env:GOV_SRC = ".../tmp/gov-harness/src-23bfbe7"
$env:DATABASE_URL = "postgresql://postgres@127.0.0.1:55433/mc_gov_harness"
python -u scripts/governance_harness/run_dynamic_harness.py --out .../g1_harness_before.json

# 5) G0 harness — AFTER (G1 code @ 4516b91)
$env:GOV_SRC = ".../mission-control"
python -u scripts/governance_harness/run_dynamic_harness.py --out .../g1_harness_after.json

# 6) Migration validation (disposable mc_gov_g1mig)
python tmp/_g1_migration_check.py   # script recreates schema, stamps cp002econ01, upgrade/downgrade/upgrade
```

Raw logs: `docs/external-governance-review/evidence/g1_pg_tests.log`,
`g1_full_suite_g1.log`, `g1_full_suite_baseline.log`, `g1_harness_before.{json,log}`,
`g1_harness_after.{json,log}`.

## 3. G1 PostgreSQL regression tests (11 passed)

`backend/tests/test_governance_g1_pg.py` (skips unless `GOV_TEST_DATABASE_URL` is a disposable
`mc_gov_*` PostgreSQL DB):

| Test | Covers |
|---|---|
| `test_positive_control_valid_mission_execution` | authorized positive control: run completes, 1 run, budget committed 0.01 |
| `test_authorized_approval_and_audit_persistence` | authorized approval; `approval_granted` AuditEvent payload (actor, workflow_run, approval_ref, previous/resulting state, decision, idempotency key) + `mission_state_changed` transition to completed |
| `test_concurrent_mission_start_single_winner` | two sessions pre-read planned; barrier; exactly 1 MissionRun + 1 dispatch; one winner |
| `test_concurrent_duplicate_idempotency_key_single_run` | two concurrent `run_mission` with the same Idempotency-Key → 1 run, both receive same run id |
| `test_concurrent_approval_single_resume` | two sessions pre-read paused; barrier; exactly 1 resume |
| `test_unauthorized_approver_rejected` | role `member` → `AuthorizationError`, run stays paused |
| `test_missing_actor_identity_rejected` | actor `None` → `AuthorizationError`, run stays paused |
| `test_approval_idempotency_key_duplicate_and_consumed_rejection` | same key + same decision = idempotent (no re-dispatch); different key on consumed = ValueError |
| `test_idempotency_key_reuse_on_other_mission_rejected` | Idempotency-Key reused on another mission → ValueError |
| `test_invalid_state_transitions_and_explicit_rerun` | completed mission without rerun rejected; rerun requires approver actor; allowed rerun creates a run; running/waiting_approval/unknown states rejected |
| `test_transaction_rollback_leaves_no_audit` | audit crash before commit → rollback: run still paused, no `approval_granted` AuditEvent, step still waiting_approval, 0 dispatches |

## 4. Complete existing application test suite

- G0 baseline worktree (`28242dc`): **460 passed**, 24 warnings (330 s).
- G1 branch, first run: **1 failed, 1 error, 458 passed, 1 skipped** (277 s):
  `test_leadhunter_e2e.py::TestJobExecution::test_execute_job_sync` and
  `test_ranking.py::TestExplain::test_razones_query` (sqlite "no such table: lead_proposals" setup
  error / StaleDataError in the shared in-memory DB).
  Both tests **pass standalone on the G1 branch** (`2 passed in 2.12s`) and the full baseline run is
  green → order-dependent flake unrelated to G1 (no governance code involved).
- G1 branch, **rerun**: **460 passed, 1 skipped**, 24 warnings (298 s). The single skip is the
  PG-only module when `GOV_TEST_DATABASE_URL` is unset.
- No tests were suppressed; the two flaky tests remain in the suite and were not modified.

## 5. G0 dynamic harness — BEFORE vs AFTER

(Detailed comparison table in `GOVERNANCE_G0_G1_COMPARISON.md`.)

- BEFORE (`23bfbe7`): S1 PASS; VIOLATION on S2, S3, S4, S5, S7, S8, S9, S10, S11; S6 OUT_OF_SCOPE;
  S12 PASS_NEGATIVE_CONTROL_DETECTED.
- AFTER (`4516b91`): S1 PASS; **S2 PASS, S3 PASS, S4 PASS, S10 PASS, S11 PASS**; S5/S7/S8/S9 still
  VIOLATION (G2/G3 scope); S6 OUT_OF_SCOPE; S12 PASS_NEGATIVE_CONTROL_DETECTED.

Key after-observations:
- S2: one thread completed; second got `MissionConflictError` ("La misión cambió de estado…");
  `mission_runs_created=1`, `dispatch_calls=1`.
- S3: one thread resumed; second got `ValueError(... no está esperando aprobación (status=running))`;
  `dispatch_calls_after_gate=1`.
- S4: role `member` → HTTP 403; step stays `waiting_approval`.
- S10: 1st run 200; 2nd run 400 ("La misión ya está completada; se requiere un rerun explícito
  autorizado"); idempotent reservation same id; second approval rejected.
- S11: after gate approval `audit_events_with_approval` 0 → 1; signal=1 / evidence=2 linked to
  mission; `has_approval_link_column=false` remains (G2).

## 6. Migration validation output (summary)

```
alembic heads -> cp002g1a (head)
simulated pre-G1 schema: idempotency_key column present before sim: 1 -> after sim drop: 0
alembic stamp cp002econ01 rc=0
alembic upgrade head rc=0  -> column:1 unique_index:1 version:cp002g1a
alembic downgrade cp002econ01 rc=0 -> column:0
alembic upgrade head rc=0 -> column:1
MIGRATION_OK
```

## 7. Limitations

- Concurrency for mission start / approval uses threads with separate SQLAlchemy sessions against
  PostgreSQL; budget concurrency (S7) remains cross-process and still violates (not in G1 scope).
- Harness runs against `23bfbe7` (before) and branch `4516b91` (after); production `1f4ebf8` was not
  exercised (read-only).
- `GOV_TEST_DATABASE_URL` tests use a disposable DB and drop the schema per test; not for production.
- Flakiness note above: one full-suite run showed an order-dependent leadhunter/ranking issue that
  did not reproduce standalone or on rerun; documented, not hidden.
- No tamper-evidence test (audit DB immutability/hash chain not implemented — G2).
