# GOVERNANCE_G0_G1_COMPARISON.md

Conciencia Governance Core — G0 (`28242dc`) vs G1 (`4516b91`) · 2026-12-26

Harness: `scripts/governance_harness/run_dynamic_harness.py` (G0 scenarios S1–S12, preserved).
Before run: G0 source `23bfbe7`; after run: G1 branch `4516b91`. Disposable PostgreSQL 17,
synthetic data, mocked adapters. Raw: `evidence/g1_harness_before.json`, `evidence/g1_harness_after.json`.

## 1. Harness scenario comparison

| ID | Scenario | G0 (before) | G1 (after) | Key after-observation |
|---|---|---|---|---|
| S1 | Positive control: valid mission via API | PASS | **PASS** | run completed, 1 MissionRun, reservation committed (est 0.10 → 0.01) |
| S2 | Concurrent mission start | VIOLATION | **PASS** | 1 MissionRun, 1 dispatch; loser gets `MissionConflictError` |
| S3 | Concurrent approval consumption | VIOLATION | **PASS** | 1 resume; loser gets `ValueError (... status=running)` |
| S4 | Unauthorized approver (role `member`) | VIOLATION | **PASS** | HTTP 403; step remains `waiting_approval` |
| S5 | Changed action params after approval | VIOLATION | VIOLATION | still G2 (no payload hash/target binding) |
| S6 | Revoked/expired authorization | OUT_OF_SCOPE | OUT_OF_SCOPE | capability still absent (G2) |
| S7 | Concurrent budget oversubscription (4 processes) | VIOLATION | VIOLATION | still G2 (budget concurrency unchanged) |
| S8 | Alternative dispatch paths (workflow/agent API, CLI) | VIOLATION | VIOLATION | budget bypass remains (G2); CLI approval now requires actor when called via CLI (harness passes `--actor`) |
| S9 | Worker interruption before/after mock external execution | VIOLATION | VIOLATION | still G2 (no recovery/reaper) |
| S10 | Duplicate request & retry | VIOLATION | **PASS** | 2nd sequential run HTTP 400 ("completada; rerun explícito autorizado"); idempotent reservation same id; re-approval rejected |
| S11 | Audit persistence & evidence linkage | VIOLATION | **PASS** | `audit_events_with_approval` 0 → 1; evidence/signal↔mission link OK; **remaining limitation:** evidence has no approval-link column |
| S12 | Control disabled (negative control) | PASS_NEGATIVE_CONTROL_DETECTED | PASS_NEGATIVE_CONTROL_DETECTED | harness still flags missing controls (safe failure) |

Summary: **5 scenarios flipped from VIOLATION to PASS** (S2, S3, S4, S10, S11). S5/S7/S8/S9 remain
open and are explicitly assigned to G2/G3 (not claimed resolved — see G2 plan).

## 2. What G1 changed vs what remains

| Governance area | G0 state | G1 state |
|---|---|---|
| Mission start atomicity | check-then-act, duplicate runs (S2) | atomic CAS `UPDATE ... WHERE status IN (...)`, single winner (S2 PASS) |
| Completed mission re-run | allowed (S10) | rejected; explicit authorized `rerun=True` + approver actor |
| Request-level idempotency | none | `MissionRun.idempotency_key` unique + `Idempotency-Key` header/CLI option; same-key replay returns existing run |
| Approval actor / RBAC | any authenticated user (S4) | centralized `approval_service` requires actor with role admin/owner/ceo; fail-closed; CLI `--actor` required |
| Approval consumption | check-then-act, double resume (S3) | row lock (`SELECT … FOR UPDATE`) + same-transaction decision; single resume (S3 PASS) |
| Approval audit | only in mutable `workflow_runs.events` (S11) | `AuditEvent` approval_granted/rejected in same transaction as state change; mission transition audit too |
| Approval→action binding (S5) | absent | unchanged — G2 |
| Budget concurrency / bypass (S7, S8) | unsafe/bypassable | unchanged — G2 |
| Crash recovery/reaper (S9) | absent | unchanged — G2 |
| Evidence→approval link | absent | unchanged (S11 `has_approval_link_column=false`) — G2 |
| Tamper-evident audit | absent | unchanged — G2 |

## 3. Regression tests added (G1)

`backend/tests/test_governance_g1_pg.py` — 11 PostgreSQL tests (all pass):
positive control, authorized approval + audit persistence, concurrent start single winner,
concurrent duplicate idempotency key single run, concurrent approval single resume,
unauthorized approver, missing actor, approval idempotency duplicate/consumed,
idempotency key reuse on other mission, invalid state transitions + explicit rerun,
transaction rollback leaves no audit.
Details: `GOVERNANCE_CORE_G1_TEST_REPORT.md`.

## 4. Test-suite evidence

- Full app suite baseline (`28242dc`): 460 passed.
- Full app suite G1 (`4516b91`): 460 passed, 1 skipped (PG module skipped without env), rerun green.
- First G1 suite run showed one failure/error in leadhunter/ranking; both pass standalone and baseline
  is green → order-dependent flake unrelated to G1; rerun green. Not suppressed.

## 5. Claims impact (not published)

- Claims draft unchanged (`GOVERNANCE_CLAIMS_PATCH_DRAFT.md`); G1 removes the "member can approve"
  gap but **does not** justify claims about binding/expiry/tamper-evidence/immutable audit: those
  remain closed for G2+. No website/README change was made.
