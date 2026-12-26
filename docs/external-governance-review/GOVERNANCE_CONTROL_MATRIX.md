# GOVERNANCE_CONTROL_MATRIX.md

Conciencia Governance Core — **UPDATED for G2** (`58c2495`) · 2026-12-26
Baselines: public `383ac44` · stabilization `23bfbe7` · G0 `28242dc` · G1 `4516b91` · **G2 `58c2495`** · prod `1f4ebf8` (unchanged, read-only)

Legend: **ENFORCED** · **PARTIAL** · **RFC** · **NOT IMPLEMENTED** · **NOT VERIFIED**.
Evidence: static refs at G2 commit; dynamic = original harness after (`evidence/g2_full_harness_after.json`)
+ G2 14-scenario harness (`evidence/g2_harness_results.json`) + PG tests (`test_governance_g2_pg.py` 13 passed,
`test_governance_g1_pg.py` 11 passed).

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
| C8 | Approval bound to action payload/target | **RFC — G3** | S5 still VIOLATION |
| C9 | Approval expiry/revocation/single-use | **RFC — G3** | S6 OUT_OF_SCOPE |
| C10 | Execution-time revalidation | NOT IMPLEMENTED — G3 | unchanged |
| C11 | `Mission.approval_policy` enforced | NOT IMPLEMENTED — G3 | unchanged |
| C12 | No bypass via alternative paths | **PARTIAL → budget bypass closed (G2)**; policy/approval path gaps remain | S8 PASS; assistant/ask path excluded from claim (documented); non-mission workflow approval resume gap (P10) |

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
| C25 | Referential integrity evidence/decisions | PARTIAL | PARTIAL | evidence→approval FK still G3; budget meta attribution added |
| C26 | Durable system logs / retention | PARTIAL | PARTIAL | unchanged |
| C27 | Evidence traceability from outputs | PARTIAL | PARTIAL | unchanged |

## D. RFC-only guarantees (G3/G4)

| Guarantee | Status |
|---|---|
| `ActionAuthorization` record/lifecycle/digest/target/TTL/revoke/consume | RFC — G3 |
| Execution-time revalidation | G3 |
| Tamper-evident audit / evidence↔approval FK | G3/G4 |
| Transactional outbox / worker fencing / lease-reaper / crash recovery | G4 |

## E. Coverage summary (G2)

- Original harness: S1 PASS, S2 PASS, S3 PASS, S4 PASS, S5 VIOLATION, S6 OUT_OF_SCOPE, **S7 PASS,
  S8 PASS**, S9 VIOLATION (G4), S10 PASS, S11 PASS, S12 negative control detected.
- G2 14-scenario harness: 14/14 PASS. G2 PG tests 13 passed; G1 PG tests 11 passed; full app suite
  460 passed / 2 skipped (PG-only modules without env).
- Closed by G2: S7, S8 budget bypass; budget idempotency binding; budget audit; settlement/
  uncertainty lifecycle; multiple scopes.
- Still open (NOT claimed resolved): S5 (G3), S6 (G3), S9 (G4), C8–C11 (G3), C18 (G4), C21/C23
  (G4), C25 evidence link (G3).
- Production untouched (`1f4ebf8`); G2 local branch only.
