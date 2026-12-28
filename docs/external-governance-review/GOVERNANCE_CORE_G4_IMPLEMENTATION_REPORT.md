# GOVERNANCE_CORE_G4_IMPLEMENTATION_REPORT.md

Conciencia Governance Core — **G4 Reliable Execution & Recovery**
2026-12-27 · Branch `governance/g4-reliable-execution` (local only)
Implementation commit: `a43a540` · docs commit: see git log (same branch)
Predecessors: G0 `28242dc` · G1 `4516b91`/`4c98d11` · G2 `58c2495`/`d17d8c6` · G3 `a354d63`/`ae5a49c` · Production `1f4ebf8` (unchanged)

Status: **implemented and verified locally**. No remote push, deployment,
production migration, publication or external sharing was performed.
**Local G4 readiness: GO** (see §10).

## 1. Objective and scope

Establish recoverable, auditable execution across worker interruptions and
ambiguous external outcomes, preserving G1 atomic authorization, G2 transactional
budget enforcement and G3 action binding.

Delivered: P0 preflight (LeaHunter flake root cause, direct path governance,
RFC 8785 interop), P1 durable execution outbox, P2 claiming/leases/fencing,
P3 provider idempotency capability matrix, P4 explicit recovery states +
reconciliation, P5 budget recovery + reaper, P6 linkage + transactional audit
(tamper-evident chain explicitly NOT implemented and documented).

## 2. Changed files

### New

| File | Purpose |
|---|---|
| `backend/app/models/execution_intent.py` | `ExecutionIntent` (35 cols) + `ExecutionAttempt` (12 cols) models |
| `backend/alembic/versions/cp002g4a_reliable_execution.py` | Additive migration `cp002g4a` (revises `cp002g3a`) |
| `backend/app/services/provider_capabilities.py` | Provider idempotency/recovery capability classification |
| `backend/app/services/execution_service.py` | Outbox claim/lease/fencing/heartbeat/outcome/recovery/reconcile/reaper + direct execution |
| `backend/tests/test_governance_g4_pg.py` | 19 PostgreSQL tests (20 required scenarios) |
| `scripts/governance_harness/run_g4_harness.py` | G4 harness (20 scenarios) |
| `scripts/governance_harness/worker_execution.py` | Independent worker process + mocked provider ledger |
| `scripts/governance_harness/worker_g4_crash.py` | Deterministic crash worker (before dispatch / after provider effect) |
| `docs/external-governance-review/RELIABLE_EXECUTION_CONTRACT.md` | Contract |
| `docs/external-governance-review/EXECUTION_RECOVERY_STATE_MACHINE.md` | States/transitions/recovery |
| `docs/external-governance-review/PROVIDER_IDEMPOTENCY_CAPABILITY_MATRIX.md` | Capability matrix |
| `docs/external-governance-review/EXECUTION_FAILURE_AND_RECOVERY_MATRIX.md` | Failure/recovery matrix |
| `docs/external-governance-review/AUDIT_EVIDENCE_INTEGRITY_REPORT.md` | Audit integrity report (not tamper-evident) |
| `docs/external-governance-review/GOVERNANCE_CORE_G4_IMPLEMENTATION_REPORT.md` | This report |
| `docs/external-governance-review/GOVERNANCE_CORE_G4_TEST_REPORT.md` | Test report |
| `docs/external-governance-review/GOVERNANCE_G0_G1_G2_G3_G4_COMPARISON.md` | Phase comparison |
| `docs/external-governance-review/GOVERNANCE_CORE_G5_VERIFICATION_PLAN.md` | G5 plan (proposal) |

### Modified

| File | Change |
|---|---|
| `backend/app/models/__init__.py` | register `ExecutionIntent`, `ExecutionAttempt` |
| `backend/app/services/authorization_service.py` | `consume_authorization` creates the durable `ExecutionIntent` in the same transaction (+ `evidence_ref` param); added `authorize_direct_action` (policy-authorized direct actions, audited as non-human) |
| `backend/app/services/workflow_engine.py` | bound-step dispatch claims + fences the intent (`claim_intent` → `mark_dispatching`), dispatches the snapshot, records outcome via `execution_service` (executed / failed_confirmed / uncertain); refs include `execution_intent_id` |
| `backend/app/routers/agents.py` | direct agent run governed via `execution_service.begin_direct_action` / `finish_direct_action` (policy-authorized ActionAuthorization + outbox + atomic consume/claim/fencing/outcome; budget outcome via intent) |
| `backend/app/routers/webmcp.py` | direct WebMCP run governed via `execution_service.run_direct_action`; setting `governance.direct_execution_policy=blocked` → 403 |
| `backend/app/modules/leadhunter/jobs.py` | `create_job(..., start_thread=True)` — allows synchronous execution without a daemon thread |
| `backend/tests/test_leadhunter_e2e.py` | synchronous `_execute` tests pass `start_thread=False` (root-cause isolation fix) |
| `scripts/governance_harness/run_dynamic_harness.py` | S9 G4-aware: crash before dispatch / after external side effect on outbox intent when `execution_service` exists; pre-G4 fallback preserved |

### Evidence files (new, under `docs/external-governance-review/evidence/`)

`g4_harness_results.json` (20/20), `g4_harness_run.log`,
`g4_full_harness_before.json` (G3 worktree `ae5a49c`), `g4_full_harness_after.json`,
`g4_pg_tests.txt` (19 passed), `g4_regression_pg.txt` (G1–G4: 66 passed),
`g4_full_suite.txt` (484 passed / 4 skipped / 0 failed),
`g4_migration_check.txt` (`MIGRATION_OK`), `g4_rfc8785_interop.json` (10/10).

## 3. P0 preflight findings

### 3.1 LeadHunter execution/ranking test flake — root cause and fix

Recurring failure: `tests/test_leadhunter_e2e.py::TestJobExecution::test_execute_job_sync`
(`sqlalchemy.orm.exc.ObjectDeletedError: Instance '<LeadHuntRun>' has been deleted...`
then `PendingRollbackError` in `discovery.run_discovery`).

Root cause (session isolation + worker lifecycle):
- The test calls `create_job(...)` and then `_execute(db, job_id)` synchronously
  using the `db` fixture session.
- `create_job` unconditionally called `start_job(job_id)`, spawning a daemon
  thread (`run_job`) that opened its own `SessionLocal` and ran `_execute` on the
  same job concurrently.
- In tests, all sessions share ONE in-memory SQLite connection (`StaticPool`).
  Two sessions on one DBAPI connection interleave transactions: the main thread's
  uncommitted `LeadHuntRun` insert was rolled back/committed by the other thread,
  so its later UPDATE found no row (`ObjectDeletedError`) and the exception
  handler's commit raised `PendingRollbackError`.
- Timing-dependent: passed in isolation, failed under full-suite timing.

Fix (not a test suppression):
- `leadhunter/jobs.py`: `create_job(..., start_thread: bool = True)`; the daemon
  thread is started only when True.
- `test_leadhunter_e2e.py`: synchronous `_execute` tests use
  `start_thread=False`; tests still execute `_execute` and assert the real job
  outcome. Worker lifecycle no longer races the test session.
- Verification: full suite now **484 passed, 4 skipped, 0 failed** (was 483
  passed / 3 skipped / 1 failed). No test removed or skipped.

### 3.2 Direct WebMCP and agent paths

- Both direct endpoints now go through the authorization + durable outbox
  boundary: policy-authorized `ActionAuthorization` (explicit `mode:
  policy_authorized`, `human_approval: false` in audit), atomic consume + intent,
  claim/fencing, dispatch, outcome, budget settlement/release via the intent.
- `governance.direct_execution_policy=blocked` rejects both paths with 403.
- Remaining excluded: `assistant`/`ask` LLM path; external side effects inside
  runtimes beyond the dispatch boundary (precise inventory maintained in
  `GOVERNANCE_EXECUTION_PATH_INVENTORY.md`).

### 3.3 RFC 8785 interoperability

Cross-checked `canonical_json.py` against an independent Node.js reference
(ECMAScript `JSON.stringify` values + UTF-16 code-unit key sort) on 10 vectors
(RFC 8785 numbers/string vector, UTF-16 key order, escapes, unicode, nested,
-0/1e21/1e-7/1e16/5e-324): **10/10 matched**
(`evidence/g4_rfc8785_interop.json`).

### 3.4 Existing infrastructure reviewed

`ExecutionIntent`/`ExecutionAttempt` reuse the existing authz/budget/audit
models; claiming follows the PG locking approach of G2 (`FOR UPDATE SKIP LOCKED`);
job/worker pattern reviewed (leadhunter threading/scheduler). No new scheduler
or parallel architecture introduced.

## 4. Implementation summary by prompt phase

- **P1 outbox**: `execution_intents` + `execution_attempts`; intent created
  atomically with authorization consumption (same DB transaction; rollback test
  `test_03`); immutable canonical snapshot + digest + budget reservation +
  deterministic provider key + lifecycle + attempts + timestamps + lease/fencing
  + correlation/evidence refs. No external call inside the transaction.
- **P2 claiming/leases/fencing**: `claim_intent` (row lock), `claim_next_intent`
  (`SELECT ... FOR UPDATE SKIP LOCKED`), monotonic `fencing_token`, lease
  owner/expiry, conditional heartbeat/state updates, stale workers rejected
  (`StaleFencingToken`), no DB locks during external calls, expired in-flight
  executions NOT auto-redispatched.
- **P3 capability matrix**: `provider_capabilities.py`; same provider
  idempotency key preserved across authorized recovery attempts; non-idempotent/
  unknown ambiguous operations never auto-repeated; `authorize_recovery_retry`
  refuses non-idempotent providers.
- **P4 recovery states**: `queued, claimed, dispatching, executed,
  failed_confirmed, uncertain, reconciling, verified`; distinctions between
  authorization / dispatch / execution / generated output / verified evidence;
  crash/failure scenarios 1–8 covered (see failure matrix); `reconcile_execution`
  (approver authority, evidence, audit); uncertain is never presented as verified.
- **P5 budget recovery**: confirmed pre-dispatch failure → release; unknown →
  `uncertain` retained; executed/verified → settle actual once; duplicate
  settlement no double accounting; reservation linked to intent; reaper releases
  only idle `reserved` reservations past TTL without intent/pending authorization
  link; manual reconciliation requires approver authority + audit; G2 multi-scope
  invariants preserved (G2 tests regression).
- **P6 audit/evidence**: referential linkage `ActionAuthorization →
  ExecutionIntent → ExecutionAttempt → evidence`; state+audit transactional
  (rollback test); tamper-evident hash chain NOT implemented — documented threat
  model/trust anchors/limitations in `AUDIT_EVIDENCE_INTEGRITY_REPORT.md`;
  no tamper-proof claim.

## 5. Migration

`cp002g4a_reliable_execution.py` (revises `cp002g3a`): creates `execution_intents`
(35 columns, 4 indexes, FK authorization_id → action_authorizations.id, FK
mission_id → missions.id) and `execution_attempts` (12 columns, FK intent_id,
1 index). Purely additive. Validated on disposable PostgreSQL 17.4 (`mc_gov_g4mig`):

```
stamp cp002g3a → upgrade head: 35 intent cols, 12 attempt cols, 5 indexes, cp002g4a
downgrade cp002g3a: 0 / 0 / 0, version cp002g3a
upgrade head: 35 intent cols, 12 attempt cols, 5 indexes, cp002g4a
MIGRATION_OK
```

## 6. Commands (reproducible)

```powershell
# disposable PG 17 (tmp/gov-harness/pgdata, port 55433)
$env:DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_harness_g4a"
$env:GOV_TEST_DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_g4test"
# G4 harness 20 scenarios
$env:GOV_SRC="...\mission-control"
python -u scripts\governance_harness\run_g4_harness.py --out docs\external-governance-review\evidence\g4_harness_results.json
# original harness (before: GOV_SRC worktree at ae5a49c, db mc_gov_harness_g4b; after: repo, db mc_gov_harness_g4a)
python -u scripts\governance_harness\run_dynamic_harness.py --out ...\g4_full_harness_after.json
# PG suites
python -m pytest tests\test_governance_g1_pg.py tests\test_governance_g2_pg.py tests\test_governance_g3_pg.py tests\test_governance_g4_pg.py -q
# full suite
python -m pytest tests -q
# migration validation
$env:DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_g4mig"
python tmp\_g4_migration_check.py   # MIGRATION_OK
# RFC 8785 interop
python tmp\_g4_rfc8785_interop.py
```

## 7. S9 result (original harness)

Before (G3 worktree `ae5a49c`): S9 VIOLATION; S1–S8, S10, S11 PASS; S12 negative
control detected.
After (G4 branch): **S9 PASS** (crash before dispatch → requeued/recovered and
executed once; crash after mocked external side effect → reconciling, reservation
`uncertain` retained, not auto-redispatched, authorized reconciliation verifies and
settles); S1–S8, S10, S11 PASS; S12 negative control detected.

Scope of S9 PASS: outbox-backed authorized executions (gate-bound workflow steps
and governed direct paths) — explicitly documented.

## 8. Known limitations / unresolved findings

- **S9 scope**: non-gated synchronous mission/workflow steps have G2 budget but
  no durable intent; a worker crash there leaves the mission run
  `running`/reservation `reserved` until the TTL reaper releases the idle
  reservation. Mission auto-resume is not implemented (documented; not claimed).
- **Tamper-evident audit**: NOT implemented (explicit non-claim; see report).
- **Provider guarantees**: no real adapter is verified for idempotency/status
  lookup; only the mock provider is proven. `remote_status_lookup` is a reserved
  capability class with no client.
- Local fencing cannot prevent external side effects; only local state authority.
- `assistant`/`ask` path remains excluded.
- Capability-matched agent resolution at dispatch time is not part of the digest (G3).
- No lease/fencing enforcement by providers; non-idempotent unknown outcomes
  require reconciliation (by design).
- Single-tenant; G4 not deployed (production `1f4ebf8`).

## 9. Rollback considerations

- Code: revert `a43a540` (+ docs commit); G1–G3 behavior remains unaffected.
- Migration: `alembic downgrade cp002g3a` drops both G4 tables. Do not downgrade
  while executions are un-reconciled: in-flight intents/attempts (and recovery
  state) are lost; consumed authorizations remain (`consumed`) without an intent
  ledger — document/avoid.
- No production schema change applied.

## 10. Readiness

**GO for G4 local readiness.** Acceptance criteria verified:
- S9 PASS within explicitly tested recovery capabilities.
- No consumed authorization without a durable execution intent (`test_03`).
- No duplicate external side effects in tested idempotent-provider scenarios
  (`test_08`, provider-side ledger: 2 calls / 1 execution).
- Non-idempotent ambiguous operations remain uncertain (`test_09`).
- Stale workers cannot overwrite authoritative state (`test_07`).
- Uncertain financial commitments remain reserved (`test_11`).
- G1/G2/G3 controls remain PASS (66 PG tests; original harness S1–S8, S10–S12).
- Protected direct paths enforced; policy can explicitly block them (`test_17`).
- Full application suite stable: 484 passed, 4 skipped, 0 failed.
- Additive migration validated upgrade/downgrade/upgrade.

After G4: **functional freeze**. No additional products/architectural subsystems
or unrelated features. Waiting for explicit human approval before G5 external
assessment, external sharing, remote push or deployment.
