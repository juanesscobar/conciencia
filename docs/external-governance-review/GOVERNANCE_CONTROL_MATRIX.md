# GOVERNANCE_CONTROL_MATRIX.md

Conciencia Governance Core — **UPDATED for G4** (branch `governance/g4-reliable-execution`) · 2026-12-27
Baselines: public `383ac44` · stabilization `23bfbe7` · G0 `28242dc` · G1 `4516b91` · G2 `58c2495` · G3 `a354d63` · **G4 `a43a540` (branch `governance/g4-reliable-execution`)** · prod `1f4ebf8` (unchanged, read-only)

Legend: **ENFORCED** · **PARTIAL** · **RFC** · **NOT IMPLEMENTED** · **NOT VERIFIED**.
Evidence: static refs at G4 branch; dynamic = original harness after (`evidence/g4_full_harness_after.json`,
S9 now PASS) + G4 harness 20/20 (`evidence/g4_harness_results.json`, G4-20 audit tamper not implemented)
+ PG tests (`test_governance_g4_pg.py` 19 passed; G1–G4 total 66 passed)
+ canonical tests 24 passed + RFC 8785 interop 10/10 (`evidence/g4_rfc8785_interop.json`)
+ migration `cp002g4a` validation (`MIGRATION_OK`) + full app suite 484 passed / 0 failed.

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
| C49 | Execution state, deterministic provider idempotency key, lease/fencing columns | **ENFORCED (G4)** | `ExecutionIntent` + `execution_service` | G4 PG tests; harness G4-1..20 |

## D2. G4 reliable execution controls (new)

| ID | Control | Status | Code path | Dynamic evidence |
|---|---|---|---|---|
| C50 | Durable execution intent created atomically with authorization consumption (no consumed authz without intent) | **ENFORCED (G4)** | `consume_authorization` + `ExecutionIntent` same tx | `test_03`, G4-3; `test_01` |
| C51 | Worker claim single-winner (`SELECT … FOR UPDATE SKIP LOCKED`), lease + monotonic fencing token | **ENFORCED (G4)** | `execution_service.claim_intent` / `claim_next_intent` | `test_06`, `test_07`, G4-6, G4-7 |
| C52 | Stale workers cannot overwrite authoritative execution state | **ENFORCED (G4)** | conditional updates + `StaleFencingToken` | `test_07`, G4-7 |
| C53 | Crash after claim before dispatch safely requeued; crash during dispatch → reconciling (never auto-redispatched) | **ENFORCED (G4)** | `recover_expired_intents` | `test_02`, `test_05`, G4-2, G4-5; original harness S9 PASS |
| C54 | Provider idempotency capability matrix; same key on authorized retry; non-idempotent/unknown no auto retry | **ENFORCED (G4)** | `provider_capabilities`, `authorize_recovery_retry` | `test_08`, `test_09`, G4-8, G4-9 |
| C55 | Explicit execution states + authorized reconciliation with evidence | **ENFORCED (G4)** | `reconcile_execution`, `verification*` | `test_12`, G4-12 |
| C56 | Budget recovery linked to execution state (settle once / release confirmed failure / retain uncertain) | **ENFORCED (G4)** | `_settle_budget_for_intent`, `record_execution_outcome` | `test_10`, `test_11`, `test_12`, G4-10..12 |
| C57 | Reservation reaper only idle `reserved` past TTL with no intent/pending authz link; never `uncertain` | **ENFORCED (G4)** | `reaper_release_idle_reservations` | `test_11`, G4-11 |
| C58 | Authorization → ExecutionIntent → ExecutionAttempt → evidence linkage | **ENFORCED (G4)** | models + step results + audit refs | `test_16`, G4-16 |
| C59 | Direct WebMCP/agent execution governed (policy-authorized authz + outbox) and blockable by policy setting | **ENFORCED (G4)** | `authorize_direct_action`, `routers/webmcp.py`, `routers/agents.py`, `governance.direct_execution_policy` | `test_17`, G4-17 |
| C60 | Transactional audit for execution state changes; rollback consistency | **ENFORCED (G4)** | same-tx audit | `test_15`, G4-15 |
| C61 | Audit tamper-evident hash chain / trusted anchor | **NOT IMPLEMENTED** — documented non-claim | none | G4-20 (not implemented); `AUDIT_EVIDENCE_INTEGRITY_REPORT.md` |

## E. Guarantees still open / non-claims after G4

| Guarantee | Status |
|---|---|
| Tamper-evident audit chain (hash chain + trusted anchor) | NOT IMPLEMENTED — documented non-claim |
| Non-gated synchronous mission/workflow step crash recovery/auto-resume | NOT IMPLEMENTED — G2 budget only; idle reservation released by TTL reaper |
| Real-provider idempotency / remote status lookup | NOT verified / reserved class only; only mock provider proven |
| `assistant`/`ask` path budget/authorization | excluded from claim |
| External side effects inside agent runtimes beyond dispatch boundary | not controlled / not claimed |

## F. Coverage summary (G4)

- Original harness AFTER: S1–S8 PASS, **S9 PASS**, S10 PASS, S11 PASS, S12 negative control detected.
  Before (G3 baseline `ae5a49c`): S9 VIOLATION; rest PASS.
- G4 harness: 20/20 PASS (G4-20 audit tamper detection not implemented, documented).
  G4 PG tests 19 passed; G1+G2+G3+G4 PG regression 66 passed; full app suite 484 passed, 4 skipped, 0 failed.
- Migration `cp002g4a` upgrade/downgrade/upgrade `MIGRATION_OK`; RFC 8785 interop vs Node 10/10.
- Closed by G4: S9 (outbox-backed recovery scope), C18 reaper, direct path governance, durable outbox/leases/fencing,
  provider capability handling, reconciliation, budget recovery, evidence linkage, leadhunter flake root cause.
- Still open (documented): tamper-evident audit, non-gated mission crash auto-resume, real-provider idempotency verification,
  assistant/ask path.
- Production untouched (`1f4ebf8`); G4 local branch only. Functional freeze; G5 awaits explicit approval.
