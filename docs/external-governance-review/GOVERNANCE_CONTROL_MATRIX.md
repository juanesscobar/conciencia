# GOVERNANCE_CONTROL_MATRIX.md

Conciencia Governance Core — **UPDATED for G1** (`4516b91`) · 2026-12-26
Baselines: public `383ac44` · stabilization `23bfbe7` · G0 evidence `28242dc` · G1 `4516b91` · prod `1f4ebf8` (unchanged, read-only)

Legend: **ENFORCED** (implemented + observable/tested) · **PARTIAL** · **RFC** (specified only) · **NOT VERIFIED**.
For G1 rows: static refs at G1 commit `4516b91`; dynamic tests = G0 harness after (`evidence/g1_harness_after.json`) and G1 PG tests (`tests/test_governance_g1_pg.py`).

## A. Mission concurrency and authorization

| ID | Control | G0 status | G1 status | Code path (G1) | Tests / dynamic | Forced violation proposal | Expected fail-closed | Bypass / unverified |
|---|---|---|---|---|---|---|---|---|
| C1 | Auth on control-plane routers (JWT) | ENFORCED | ENFORCED | `app/routers/*` | `test_auth.py` | — | 401/403 | public auth endpoints by design |
| C2 | RBAC for approval + mission transition routes | PARTIAL | **ENFORCED (G1)** for approvals & rerun | `approval_service.require_approver` (`APPROVER_ROLES={admin,owner,ceo}`); `approve_gate`, `approve_mission_step`, `workflow_engine.approve_step`; routers pass `current_user`; CLI `--actor`→`actor_from_username` | S4 PASS (member → 403); `test_unauthorized_approver_rejected`, `test_missing_actor_identity_rejected` | member/viewer approve → 403; missing actor → 403/AuthorizationError | 403 / error | normal mission run (non-rerun) still allowed for any authenticated user (unchanged); RBAC still absent on other routes (G2) |
| C3 | Single active mission run / atomic start | PARTIAL | **ENFORCED (G1)** | `mission_service.run_mission`: explicit `MISSION_STARTABLE_STATUSES` + CAS `UPDATE missions ... WHERE status IN (...)` + `MissionConflictError` (409); lock only for transition commit | S2 PASS (1 run/1 dispatch); `test_concurrent_mission_start_single_winner` | two concurrent `POST /missions/{id}/run` → one 200, one 409/400 | exactly one MissionRun | — |
| C4 | Human approval gate pauses workflow | ENFORCED | ENFORCED (unchanged) | `workflow_engine.py` approval gate | `test_workflows.py:77`; S1/S2/S3 | — | pauses | gate still opt-in per workflow step |
| C5 | Approval only from paused run/waiting step | ENFORCED | ENFORCED (unchanged, now inside locked tx) | `workflow_engine.approve_step` guard | S10 re-approval rejected; `test_audit_hardening.py` | re-approve completed → 400 | reject | — |
| C6 | Atomic approval consumption (single resume) | PARTIAL | **ENFORCED (G1)** | `approve_step`: `SELECT ... FOR UPDATE` + `populate_existing`; re-check paused; decision+audit same commit; resume after commit releases lock | S3 PASS; `test_concurrent_approval_single_resume` | two concurrent approves → one resume | second gets ValueError / 400 | — |
| C7 | Approver identity + role recorded | NOT IMPLEMENTED | **ENFORCED (G1)** | actor normalized `{id,username,role}` stored in step `approved_by` + AuditEvent.actor + payload.actor | S4 PASS; `test_authorized_approval_and_audit_persistence` | member approve → 403 and no step change | reject | — |
| C8 | Approval bound to canonical action payload/target (digest) | RFC | RFC — unchanged (G2) | `ActionAuthorization` not implemented (grep 0) | S5 still VIOLATION | mutate task after pause → executed | should reject | entire binding unimplemented |
| C9 | Approval expiry / revocation / single-use consume | RFC | RFC — unchanged (G2) | no fields/endpoints | S6 OUT_OF_SCOPE | approve after expiry/revoke → should reject | reject | unimplemented |
| C10 | Execution-time revalidation | NOT IMPLEMENTED | NOT IMPLEMENTED (G2) | `_run_step` dispatch has no revalidation | — | change target/spec after approval | reject | unimplemented |
| C11 | Mission `approval_policy` enforced | NOT IMPLEMENTED | NOT IMPLEMENTED (G2) | no reader in engine (`docs/SECURITY.md:54-55`) | S12 negative control | mission approval_policy with no gate → executes | should require gate | unchanged |
| C12 | No bypass via alternative execution paths | PARTIAL | PARTIAL (approval identity unified; budget/other paths still open) | API mission approve/workflow approve + CLI approve now centralized via `approval_service` (G1); mission run (non-rerun) still allowed; `run_wf`/`run_agent` still bypass budget/approval gates | S8 still VIOLATION (budget bypass) | call `run_wf`/agent run without budget | budget/policy enforce | budget bypass (`run_wf`, `run_agent`, CLI workflow/agent) — G2 |

## B. Budget enforcement (unchanged by G1 — assigned to G2/G3)

| ID | Control | Status (G1) | Code path | Tests / dynamic | Notes |
|---|---|---|---|---|---|
| C13 | Pre-dispatch budget authorization | PARTIAL | `mission_service.py` `budget_service.authorize` only on mission-run path | S1 PASS; S8 VIOLATION | unchanged by G1 |
| C14 | Concurrent spending enforcement | PARTIAL | `budget_service.py` process-local `RLock`; no DB lock | S7 VIOLATION (4×0.4 vs 0.6) | G2 |
| C15 | Actual-cost reconciliation | PARTIAL | `budget_service.commit` over_estimate; no invoice reconciliation | `test_budget_resilience.py` | G2 |
| C16 | Idempotent reservation/retry | PARTIAL | unique `idempotency_key` | S10 idempotent same id PASS | unchanged |
| C17 | Ambiguous provider failure cost | PARTIAL | `llm_harness` cost recorded on success only; best-effort persist | `test_llm_harness.py` | G2 |
| C18 | Reservation expiry / crash recovery | PARTIAL | no expiry/reaper | S9 VIOLATION (stuck reserved) | G2 |
| C19 | Budget eligibility parsing | ENFORCED (basic) | `_limit_from_mission` | `test_budget_service.py` | unchanged |
| C20 | Budget increase approver | PARTIAL | `request_increase` requires string `approved_by` + AuditEvent | `test_budget_service.py` | unchanged |

## C. Audit and evidence

| ID | Control | G0 status | G1 status | Code path (G1) | Tests / dynamic | Notes |
|---|---|---|---|---|---|---|
| C21 | Append-only audit events | PARTIAL (convention only) | PARTIAL (unchanged immutability) | `models/audit.py` | `test_audit.py` | no DB constraint/hash chain — G2 |
| C22 | Approval decisions recorded in audit trail | NOT IMPLEMENTED | **ENFORCED (G1)** | `workflow_engine.approve_step` writes `approval_granted`/`approval_rejected` AuditEvent (`commit=False` before the single commit) | S11 PASS (0→1 approval audit); `test_authorized_approval_and_audit_persistence` | payload: actor, workflow_run_id, step, approval_ref, decision, previous/resulting state, decided_at, idempotency_key, correlation |
| C23 | Event/log immutability + tamper detection | NOT IMPLEMENTED | NOT IMPLEMENTED (G2) | JSON columns mutable; no hash chain | — | unchanged |
| C24 | Transactional consistency of decision + audit | PARTIAL | **ENFORCED (G1)** for approvals/mission transitions | audit added commit=False in same session before `db.commit()`; rollback on failure | `test_transaction_rollback_leaves_no_audit` | separate `_log_event` still commits after; acceptable |
| C25 | Referential integrity evidence/decisions | PARTIAL | PARTIAL (mission/signal FKs kept; **no evidence→approval FK**) | `models/signal.py` | S11 `has_approval_link_column=false` | G2 |
| C26 | Durable system logs / retention | PARTIAL | PARTIAL (unchanged) | `system_logger.py` deque(200) | — | G2 |
| C27 | Evidence traceability from outputs | PARTIAL | PARTIAL (unchanged) | `signal_service.extract_from_mission` | S11 signal=1/evidence=2 linked to mission | content is model output (untrusted) |

### New G1 controls

| ID | Control | Status | Code path | Tests |
|---|---|---|---|---|
| C28 | Request-level idempotency for mission start | **ENFORCED (G1)** | `MissionRun.idempotency_key` unique + `mission_service.run_mission` lookup/conflict + `Idempotency-Key` header / CLI option | `test_concurrent_duplicate_idempotency_key_single_run`, `test_idempotency_key_reuse_on_other_mission_rejected`, S10 |
| C29 | Explicit authorized rerun of completed mission | **ENFORCED (G1)** | `MISSION_RERUNNABLE_STATUSES` + `require_rerun_authority`; API `rerun=true`; CLI `--rerun` | S10 PASS; `test_invalid_state_transitions_and_explicit_rerun` |
| C30 | Transactional mission state transition audit | **ENFORCED (G1)** | `mission_state_changed` AuditEvent with `previous_state`/`resulting_state`/reason in same tx as CAS or `_sync_mission_run` | `test_authorized_approval_and_audit_persistence` |

## D. RFC-only guarantees (unchanged — G2)

| Guarantee (`APPROVAL_CONTRACT_REVIEW.md`) | Status |
|---|---|
| `ActionAuthorization` record + migration + indexes | RFC — absent |
| RFC 8785 canonical JSON + SHA-256 digest binding | RFC — absent |
| approve/revoke/consume/read APIs with `approve_infrastructure_action` | RFC — absent |
| `pending → approved → consuming → consumed → executing → verified` states | RFC — absent |
| pre-execution authorization submit + provider revision/CAS check | RFC — absent |
| Signals/Evidence correlated to request/decision/attempt/verification | RFC — absent (S11) |

## E. Coverage summary (G1)

- New tests: 11 PG-only regression tests (`test_governance_g1_pg.py`), all passing; existing tests
  updated to use `approver_headers` (admin) for approvals; full app suite 460 passed / 1 skipped.
- Closed in G1: S2, S3, S4, S10, S11 (harness after).
- Still open (explicitly NOT resolved): S5 (binding), S6 (expiry/revocation), S7 (budget concurrency),
  S8 (budget bypass paths), S9 (crash recovery), plus C8–C12, C14–C18, C21, C23, C25–C27.
- Production (`1f4ebf8`) was NOT changed; G1 is local branch `governance/g1-atomic-authorization`.
