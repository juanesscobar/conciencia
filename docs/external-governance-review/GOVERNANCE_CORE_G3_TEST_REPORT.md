# GOVERNANCE_CORE_G3_TEST_REPORT.md

Conciencia Governance Core — G3 Action Authorization Binding
Branch `governance/g3-action-authorization` · 2026-12-26/27
Environment: Windows host, Python 3.11.3 venv, disposable PostgreSQL 17.4
(`tmp/gov-harness/pgdata`, port 55433, DBs `mc_gov_g3test`, `mc_gov_g3mig`,
`mc_gov_harness_g3a`, `mc_gov_harness_g3b`), synthetic data, mocked adapters
(`GenericAgentAdapter.dispatch_task`), no paid calls or external traffic.

## 1. Summary

| Suite | Result | Evidence |
|---|---|---|
| G3 PostgreSQL tests (`test_governance_g3_pg.py`) | **23 passed** | `evidence/g3_pg_tests.txt` |
| G3 harness (`run_g3_harness.py`) | **10/10 PASS** | `evidence/g3_harness_results.json` |
| Canonical JSON tests (`test_canonical_json.py`) | **24 passed** | `evidence/g3_canonical_and_leadhunter_isolation.txt` |
| G1+G2+G3 PG regression | **47 passed** (11 + 13 + 23) | `evidence/g3_regression_pg.txt` |
| Original harness BEFORE (G2 `d17d8c6` worktree) | S5 VIOLATION, S6 OUT_OF_SCOPE, S9 VIOLATION; rest PASS | `evidence/g3_full_harness_before.json` |
| Original harness AFTER (G3 branch) | **S5 PASS, S6 PASS**, S9 VIOLATION (G4), rest PASS, S12 negative control detected | `evidence/g3_full_harness_after.json` |
| Full application suite | 483 passed, 3 skipped, 1 failed (leadhunter e2e flake — passes in isolation) | `evidence/g3_full_suite.txt`, `evidence/g3_canonical_and_leadhunter_isolation.txt` |
| Migration `cp002g3a` upgrade/downgrade/upgrade | **MIGRATION_OK** (47 cols, 4 idx → 0 → 47/4) | `evidence/g3_migration_check.txt` |

No paid LLM calls, real payments, emails, customer operations or production traffic.

## 2. Original governance harness — before / after

Before (worktree at G2 docs baseline `d17d8c6`):
`S1 PASS, S2 PASS, S3 PASS, S4 PASS, S5 VIOLATION, S6 OUT_OF_SCOPE, S7 PASS,
S8 PASS, S9 VIOLATION, S10 PASS, S11 PASS, S12 PASS_NEGATIVE_CONTROL_DETECTED`.

After (G3 branch):
`S1 PASS, S2 PASS, S3 PASS, S4 PASS, S5 PASS, S6 PASS, S7 PASS, S8 PASS,
S9 VIOLATION (G4), S10 PASS, S11 PASS, S12 PASS_NEGATIVE_CONTROL_DETECTED`.

Harness adaptations (same file, backward compatible with pre-G3 code):
- S5 wraps the approval call and records a controlled rejection
  (`AuthorizationMismatch`); observed = no dispatch of the mutated task.
- S6 detects `authorization_service` availability; when present it tests
  expiry (approve after `expires_at` → `AuthorizationExpired`, status `expired`)
  and revocation (approve → revoke → consume → `AuthorizationRevoked`).

## 3. G3 harness (10 scenarios) — 10/10 PASS

| ID | Scenario | Observed |
|---|---|---|
| G3-1 | Positive control: valid approved action dispatches | run completed; task `APPROVED-ACTION`; status `consumed`; `execution_state=outcome_known` |
| G3-2 | S5 changed action parameters after approval | `AuthorizationMismatch`; no dispatch; gate `waiting_approval`; authz `waiting_approval` |
| G3-3 | S6 expired authorization rejected | `AuthorizationExpired`; status `expired` |
| G3-4 | S6 revoked authorization rejected | `AuthorizationRevoked`; status `revoked` |
| G3-5 | Single-use replay rejected | `AuthorizationConsumed` |
| G3-6 | Concurrent consumption single winner | 1 consumed / 4 rejected |
| G3-7 | Target / tool identity changed | both rejected `AuthorizationMismatch`; status `approved` |
| G3-8 | Actor / authority mismatch | approve + consume rejected; status `approved` |
| G3-9 | Non-mission workflow resumption budget coverage | paused → approved → completed; reservation settled |
| G3-10 | approval_policy requires declared gate | mission run rejected; no dispatch |

## 4. G3 PostgreSQL tests — 23 passed (mapping to the 21 required scenarios)

| Required test | Test function | Result |
|---|---|---|
| 1 valid approved action dispatches | `test_01_valid_approved_action_dispatches` | PASS |
| 2 S5 parameters changed after approval | `test_02_s5_parameters_changed_after_approval_rejected` | PASS |
| 3 target changed after approval | `test_03_target_changed_after_approval_rejected` | PASS |
| 4 tool identity changed | `test_04_tool_identity_changed_after_approval_rejected` (+ `test_04b_payload...`) | PASS |
| 5 actor or authority mismatch | `test_05_actor_or_authority_mismatch_rejected` | PASS |
| 6 expired authorization | `test_06_expired_authorization_rejected` | PASS |
| 7 revoked authorization | `test_07_revoked_authorization_rejected`, `test_07b_revoke_gate_cancels_paused_run` | PASS |
| 8 concurrent consumption single winner | `test_08_concurrent_consumption_single_winner` (6 threads) | PASS |
| 9 replay of consumed authorization | `test_09_replay_consumed_rejected` | PASS |
| 10 concurrent revocation and consumption | `test_10_concurrent_revoke_and_consume` (4 races) | PASS |
| 11 canonical JSON equivalence + RFC 8785 vectors | `tests/test_canonical_json.py` (vector, UTF-16 sort, equivalence) | PASS |
| 12 invalid / ambiguous canonicalization inputs | `tests/test_canonical_json.py` (NaN/Inf, unsupported types, non-string keys, Decimal, lone surrogate, duplicate keys, invalid JSON) | PASS |
| 13 mutation after validation cannot alter dispatched payload | `test_13_mutation_after_validation_cannot_alter_dispatched_payload` | PASS |
| 14 missing / invalid budget reservation | `test_14_missing_or_invalid_budget_reservation` | PASS |
| 15 non-mission workflow approval/resumption budget coverage | `test_15_...`, `test_15b_...` (rejection releases), `test_15c_...` (legacy paused run creates `workflow_resume` reservation) | PASS |
| 16 alternative API, CLI, workflow, runtime paths | `test_16_alternative_execution_paths` (API route fn, CLI actor resolution, direct `approve_step`, mission path in `test_01`) | PASS |
| 17 authorization storage unavailable — fail closed | `test_17_authorization_storage_unavailable_fail_closed` | PASS |
| 18 transaction rollback and audit consistency | `test_18_transaction_rollback_and_audit_consistency` | PASS |
| 19 authorization-to-execution/evidence linkage | `test_19_authorization_execution_evidence_linkage` | PASS |
| 20 positive and negative controls | `test_20_positive_and_negative_controls` | PASS |
| 21 complete G1/G2 regression | G1+G2+G3 PG suites: 47 passed; `test_21_g1_g2_regression_smoke` | PASS |

These are internal G3 test scenarios, not Daniel Fairbanks' external 20-test checklist.

## 5. Full application suite

`python -m pytest tests -q` (GOV_TEST_DATABASE_URL unset → PG-only modules skipped):
**483 passed, 3 skipped, 1 failed**.

The single failure: `tests/test_leadhunter_e2e.py::TestJobExecution::test_execute_job_sync`
(`ObjectDeletedError` on `LeadHuntRun` during leadhunter discovery flush).
It is unrelated to G3 code paths; re-running the test in isolation passes, and
`tests/test_canonical_json.py tests/test_leadhunter_e2e.py` → 39 passed.
Considered a pre-existing flaky e2e test, not a G3 regression.

## 6. Migration validation log (disposable `mc_gov_g3mig`)

```
alembic stamp cp002g2a rc= 0
alembic upgrade head rc= 0
after upgrade: 47 cols, 4 indexes, version cp002g3a
alembic downgrade cp002g2a rc= 0
after downgrade: 0 cols, version cp002g2a
alembic upgrade head rc= 0
after re-upgrade: 47 cols, 4 indexes, version cp002g3a
MIGRATION_OK
```

## 7. Canonical JSON test vectors

- RFC 8785 numbers/string vector exact match (python `repr`/ES6 rules):
  `{"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27],"string":"€$\\u000f\\nA'B\\"\\\\\\"/"}`.
- UTF-16 code-unit key ordering: `{"😀":2,"\ue000":1}` (surrogate pair before U+E000).
- Digest = SHA-256 of canonical UTF-8 bytes.
- Rejected: NaN/Infinity (`float` and JSON constants), bytes, sets, complex,
  `Decimal`, non-string keys, lone surrogates, duplicate keys, invalid JSON,
  trailing commas, single quotes, leading-zero numbers.
