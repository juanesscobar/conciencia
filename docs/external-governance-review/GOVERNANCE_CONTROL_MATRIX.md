# GOVERNANCE_CONTROL_MATRIX.md

Conciencia Governance Core — **UPDATED for G3** (branch `governance/g3-action-authorization`) · 2026-12-27
Baselines: public `383ac44` · stabilization `23bfbe7` · G0 `28242dc` · G1 `4516b91` · G2 `58c2495` · **G3 branch `governance/g3-action-authorization`** · prod `1f4ebf8` (unchanged, read-only)

Legend: **ENFORCED** · **PARTIAL** · **RFC** · **NOT IMPLEMENTED** · **NOT VERIFIED**.
Evidence: static refs at G3 branch; dynamic = original harness after (`evidence/g3_full_harness_after.json`,
S5/S6 now PASS) + G3 harness 10/10 (`evidence/g3_harness_results.json`) + PG tests
(`test_governance_g3_pg.py` 23 passed, `test_governance_g2_pg.py` 13 passed, `test_governance_g1_pg.py` 11 passed)
+ canonical tests (`test_canonical_json.py` 24 passed) + migration validation (`MIGRATION_OK`).

## A. Mission concurrency and authorization (G1 controls; regression checked G2-14)

| ID | Control | Status | Note |
|---|---|---|---|
| C1 | Auth on routers (JWT) | ENFORCED | unchanged |
| C2 | RBAC on approval + rerun routes | ENFORCED (G1) | approver roles admin/owner/ceo; CLI `--actor`; G1 S4 PASS |
| C3 | Atomic mission start (CAS, explicit transitions) | ENFORCED (G1) | S2 PASS |
| C4 | Human approval gate pauses workflow | ENFORCED | unchanged |
| C5 | Approval only from paused run | ENFORCED | unchanged |
| C6 | Atomic approval consumption (row lock) | ENFORCED (G1) | S3 PASS |
| C7 | Approver identity/role recorded | ENFORCED (G1) | `approved_by`, audit |
| C8 | Approval bound to action payload/target | **ENFORCED (G3)** | `ActionAuthorization` canonical descriptor (RFC 8785 + SHA-256 digest, target, tool identity, parameters); S5 PASS; mutated params/target/tool rejected |
| C9 | Approval expiry/revocation/single-use | **ENFORCED (G3)** | expiry + revoke + atomic single-use consume; S6 PASS; replay rejected; concurrent consume single winner |
| C10 | Execution-time revalidation | **ENFORCED (G3)** | digest recomputed at approve + consume from actual dispatch payload; snapshot dispatched |
| C11 | `Mission.approval_policy` enforced | **ENFORCED (G3)** | explicit fail-closed validation; requires declared approval gate; policy snapshot in authorization |
| C12 | No bypass via alternative paths | **PARTIAL → budget bypass closed (G2); gate binding closed (G3)** | supported gate-bound paths covered; direct `webmcp/run`, direct agent run (budget only), assistant/ask documented as unsupported/excluded |

## B. Budget enforcement (G2)

| ID | Control | G1 status | G2 status | Code path (G2) | Dynamic evidence |
|---|---|---|---|---|---|
| C13 | Pre-dispatch budget authorization on all supported dispatch paths | PARTIAL (mission only) | **ENFORCED** | `budget_service.authorize_dispatch`; mission_service, routers workflows/agents, CLI workflow/agent run | S7/S8 PASS; G2-1/2/3/4; G2-14 |
| C14 | Concurrent spending enforcement across workers/processes | PARTIAL (process RLock) | **ENFORCED** | PG `pg_advisory_xact_lock` sorted scopes + atomic sum in transaction; no process-local lock authoritative on PG | G2-2 (no-widen + widen), G2-3 (10 workers), G2-12; PG tests |
| C15 | Actual-cost reconciliation (estimate vs actual) | PARTIAL | PARTIAL (improved: settle actual, `over_estimate`, attribution meta) | `settle()`; snapshot `settled_usd` | G2-11; contract §9 provider limits (no invoice reconciliation) |
| C16 | Idempotent reservation / retry | PARTIAL | **ENFORCED** (key + request_hash binding: operation/scope/mission/amount/actor) | `authorize_dispatch` request_hash; `BudgetConflict` | G2-5, G2-7; PG tests |
| C17 | Ambiguous provider failure handling | PARTIAL | **ENFORCED (lifecycle)** — `mark_uncertain`, never auto-released | `mark_uncertain`; `is_ambiguous_error` in workflow/agent paths | G2-10; PG test |
| C18 | Reservation expiry / crash recovery / reaper | PARTIAL | PARTIAL — no expiry/reaper (G4) | — | S9 still VIOLATION (G4) |
| C19 | Budget eligibility parsing | ENFORCED | ENFORCED | `_limit_micros_from_mission` | PG tests |
| C20 | Budget increase approver + audit | PARTIAL | PARTIAL (audit now in same transaction; approver string still self-asserted) | `request_increase` + `_audit(commit=False)` | `test_budget_service` |

### New G1/G2 controls

| ID | Control | Status | Code path | Dynamic evidence |
|---|---|---|---|---|
| C28 | Request-level idempotency for mission start (G1) | ENFORCED | `MissionRun.idempotency_key` + header/CLI | S10; G2-14 |
| C29 | Explicit authorized rerun of completed mission (G1) | ENFORCED | `require_rerun_authority`; API `rerun`; CLI `--rerun` | S10; G1 PG tests |
| C30 | Transactional mission transition audit (G1) | ENFORCED | `mission_state_changed` AuditEvent same tx | G1 PG tests |
| C31 | Atomic DB-backed reservation locking / deterministic scope order (G2) | **ENFORCED** | `_lock_scopes` sorted advisory xact locks; `_scope_used_micros` in-tx | G2-2/3/12 |
| C32 | Exact monetary arithmetic in integer micro-USD (G2) | **ENFORCED** | `usd_to_micros`/`micros_to_usd`, `estimated_micros`/`actual_micros` | PG `test_exact_micro_arithmetic` |
| C33 | Unified governed dispatch boundary (G2) | **ENFORCED** (supported paths) | shared `authorize_dispatch`/`settle`/`release`/`mark_uncertain` | S8; G2-4 |
| C34 | Settlement lifecycle reserved/settled/released/uncertain (G2) | **ENFORCED** | `settle`/`commit`, `release` (blocks uncertain), `mark_uncertain` | G2-6/9/10; PG tests |
| C35 | Budget audit records transactionally consistent (G2) | **ENFORCED** | AuditEvent created/settled/released/uncertain in same tx; denied after rollback | G2-8; PG tests; schema |
| C36 | Request/idempotency binding incl. actor & operation (G2) | **ENFORCED** (budget; approval actor-bound) | request_hash; approval idem checks actor id | G2-7; G1 tests updated |
| C37 | Settlement idempotency / duplicate safety (G2) | **ENFORCED** | duplicate settle → no double count | G2-6; PG test |

## C. Audit and evidence

| ID | Control | G1 | G2 | Notes |
|---|---|---|---|---|
| C21 | Append-only audit events | PARTIAL | PARTIAL | no DB trigger/hash chain (G4) |
| C22 | Approval decisions in audit trail | ENFORCED | ENFORCED | unchanged |
| C23 | Event/log immutability + tamper detection | NOT IMPLEMENTED | NOT IMPLEMENTED — G4 | unchanged |
| C24 | Transactional consistency decision + audit | ENFORCED | ENFORCED (also budget transitions G2) | same-tx commits |
| C25 | Referential integrity evidence/decisions | PARTIAL | **ENFORCED (G3)** | step results carry `authorization_id`/`authorization_digest`/`evidence_ref`; authorization row has `evidence_ref`, `provider_idempotency_key`, `dispatch_outcome`; audit events reference authorization_id |
| C26 | Durable system logs / retention | PARTIAL | PARTIAL | unchanged |
| C27 | Evidence traceability from outputs | PARTIAL | PARTIAL | unchanged |

## D. G3 action authorization controls (new)

| ID | Control | Status | Code path | Dynamic evidence |
|---|---|---|---|---|
| C38 | ActionAuthorization record bound to unique id, mission/workflow context, actors, tool identity, target, canonical params, budget reservation/ceiling, policy snapshot | **ENFORCED (G3)** | `action_authorizations` model + `authorization_service.propose_authorization` | `test_01`, `test_19`; harness G3-1 |
| C39 | RFC 8785 canonical JSON + SHA-256 digest with strict invalid-input rejection | **ENFORCED (G3)** | `canonical_json.py` | `test_canonical_json.py` 24 passed; harness G3-2/7 |
| C40 | Explicit lifecycle transitions; invalid transitions fail closed | **ENFORCED (G3)** | `_TRANSITIONS`, `_check_transition` | PG tests 03–07, 09, 10 |
| C41 | Atomic single-use consumption (row lock, single winner) | **ENFORCED (G3)** | `consume_authorization` `SELECT … FOR UPDATE` | `test_08`, `test_09`, harness G3-5/G3-6 |
| C42 | Execution-boundary verification + snapshot dispatch | **ENFORCED (G3)** | `workflow_engine._consume_bound_authorization`, `_attach_authorization_refs` | `test_01`, `test_13`; harness G3-1/G3-2 |
| C43 | Authorization expiry (materialized, fail closed) | **ENFORCED (G3)** | `expires_at` checks in approve/consume/revoke | `test_06`, harness G3-3; S6 PASS |
| C44 | Explicit revocation terminal before consumption | **ENFORCED (G3)** | `revoke_authorization`, `approval_service.revoke_gate`, `POST /runs/{id}/revoke`, `POST /authorizations/{id}/revoke` | `test_07`, `test_07b`, harness G3-4 |
| C45 | Approval idempotency bound to actor + operation + payload digest | **ENFORCED (G3)** | `_approval_hash`, unique key check | PG tests; contract |
| C46 | Authorization audit events transactionally consistent | **ENFORCED (G3)** | audit `commit=False` + single commit; rollback test | `test_18` |
| C47 | Non-mission workflow continuation budget reservation | **ENFORCED (G3)** | hold kept while paused; reuse or `workflow_resume` reservation; settle/release/uncertain | `test_15`, `test_15b`, `test_15c`, harness G3-9 |
| C48 | Unknown dispatch outcome preserved; uncertain budget retained | **ENFORCED (G3)** | `record_dispatch_outcome(known=False)`, `mark_uncertain`, no auto-retry | code path; G2 uncertainty lifecycle |
| C49 | G4 preparation: execution state, deterministic provider idempotency key, lease/fencing columns | **PREPARED (not enforced)** | `execution_state`, `provider_idempotency_key`, `lease_owner`, `fencing_token` | G4 scope |

## E. Guarantees still RFC / G4 (not claimed by G3)

| Guarantee | Status |
|---|---|
| Tamper-evident audit chain (hash chain + verification) | NOT IMPLEMENTED — G4; explicitly not claimed |
| Transactional outbox / worker leases+fencing enforcement / reservation reaper / crash recovery (S9) | G4 |
| Direct `POST /api/v1/webmcp/run` budget + authorization boundary | NOT IMPLEMENTED — documented |
| Direct agent run approval-gate authorization | NOT IMPLEMENTED — budget only (G2) |
| Assistant/ask path budget/authorization | excluded from claim |

## F. Coverage summary (G3)

- Original harness AFTER: S1 PASS, S2 PASS, S3 PASS, S4 PASS, **S5 PASS, S6 PASS**, S7 PASS,
  S8 PASS, S9 VIOLATION (G4), S10 PASS, S11 PASS, S12 negative control detected.
  Before (G2 baseline): S5 VIOLATION, S6 OUT_OF_SCOPE; same other results.
- G3 harness: 10/10 PASS. G3 PG tests 23 passed; G1+G2+G3 PG regression 47 passed;
  canonical tests 24 passed; migration `cp002g3a` upgrade/downgrade/upgrade `MIGRATION_OK`.
- Full app suite: 483 passed, 3 skipped, 1 leadhunter e2e flake (passes in isolation;
  unrelated to G3).
- Closed by G3: S5, S6, C8–C11, C25 evidence link, P10 non-mission workflow resume budget gap.
- Still open: S9 (G4), C18/C21/C23 (G4), unsupported paths (documented).
- Production untouched (`1f4ebf8`); G3 local branch only. G4 awaits explicit approval.
