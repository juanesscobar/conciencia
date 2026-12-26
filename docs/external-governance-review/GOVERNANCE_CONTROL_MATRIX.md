# GOVERNANCE_CONTROL_MATRIX.md

Conciencia — External Governance Review · 2026-12-26 · READ-ONLY

Status legend: **ENFORCED** (implemented and observable), **PARTIAL** (implemented with known gaps),
**RFC** (specified only, not implemented), **NOT VERIFIED** (no evidence collected).

All references are relative to the repo root at commit `23bfbe7` unless stated. "Tests" = existing
automated tests (positive controls); forced-violation proposals are **not executed** in this phase.

## A. Mission concurrency and authorization

| ID | Control | Status | Code path (commit `23bfbe7`) | Existing tests | Positive control | Forced violation test proposal | Expected fail-closed | Bypass / unverified paths |
|---|---|---|---|---|---|---|---|---|
| C1 | Authenticated access to control-plane routers (JWT bearer) | ENFORCED | `app/routers/*` `dependencies=[Depends(get_current_user)]`; `docs/SECURITY.md` | `tests/test_auth.py`, router tests | Anonymous call gets 401/403 | — | Reject with 401 | Public `/auth/register|login`, LeadHunter intake webhook by design |
| C2 | Role/RBAC enforcement for mission run + approvals | PARTIAL (absent for these routes) | Role checks only in `routers/agents.py:118`, `routers/settings.py:69`, `leadhunter/endpoints/search_endpoints.py:164`; `routers/missions.py:161,172` and `routers/workflows.py:158` only require auth | none for approval roles | Any authenticated user currently approves | Create user role `member`; call approve as member; expect 403 | Reject non-approver role | CLI operates on direct DB session (`cli.py _make_session`) — no role context |
| C3 | Single active mission run (status guard) | PARTIAL (non-atomic) | `mission_service.py:168` check; `:192` run insert; status set after `:215` | none for concurrency | Sequential second run rejected | Two concurrent `POST /missions/{id}/run`; expect exactly one MissionRun | One request must get 409/denied | Check-then-act window; two workers (prod=4) |
| C4 | Human approval gate pauses workflow | ENFORCED | `workflow_engine.py:87-105` (`approval: true` → paused, `waiting_approval`) | `tests/test_workflows.py:77`, `test_workflows_parallel.py:141`, `test_audit_hardening.py` | Workflow with approval step stops before following step | Remove/alter `approval` flag → runs without pause (note: gate is opt-in per workflow definition) | Gate is opt-in; un-flagged steps execute without human approval | `approval_policy` ignored (C11) |
| C5 | Approval only from a paused run/waiting step | ENFORCED | `workflow_engine.py:541` guard + `:545` step status check | `tests/test_audit_hardening.py:109-136` | Re-approve completed → 400 | Race: two concurrent approves | One 400 or no-op on second | Concurrent consumption C6 |
| C6 | Atomic approval consumption (single resume) | PARTIAL (not atomic) | `workflow_engine.py:541→566` (no row lock/version) | none concurrent | Sequential second approve rejected after first completes | Two concurrent `POST /runs/{id}/approve`; expect one resume | Second consumer fails closed | No `with_for_update` in backend (grep 0) |
| C7 | Approver identity and role recorded | NOT IMPLEMENTED (RFC) | `approval_service.approve_gate(db, id, idx, approved)` — no user param; `routers/*` never pass `current_user`; only `approved_at` timestamp in JSON | none | — | Approve as non-authorized user with spoofed identity → must fail | Should store actor + enforce role | API/CLI both actor-less |
| C8 | Approval bound to canonical action payload/target (digest) | RFC only | `APPROVAL_CONTRACT_REVIEW.md`; `ActionAuthorization` grep = 0 in backend; approval_token never read | none | — | Mutate `workflow_runs.step_results` while paused then approve → still succeeds (matches RFC characterization) | Reject on digest/version mismatch | Entire binding unimplemented |
| C9 | Approval expiry, revocation, single-use consume | RFC only | No fields/endpoints (grep `revoke|expires_at` in approval paths = 0) | none | — | Approve after simulated expiry / after revoke / second consume | Reject | Unimplemented |
| C10 | Execution-time revalidation against provider/target state | NOT IMPLEMENTED | `workflow_engine._run_step:223+` dispatches without re-checking approval state | none | — | Change target/spec after approval, then resume | Reject / re-prompt | Unimplemented |
| C11 | Mission `approval_policy` enforced (inserts gates) | NOT IMPLEMENTED | `docs/SECURITY.md:54-55` (documented risk); no reader in `mission_service`/`workflow_engine` | none | — | Mission with `approval_policy` and no `approval` step → executes without pause | Fail-closed (deny or require gate) | Documented residual risk |
| C12 | No bypass via alternative execution paths | PARTIAL | `routers/workflows.py:111 run_wf` and `routers/agents.py:208 run_agent` execute without approval gate/budget; CLI `workflow run` / agent commands | tests cover normal paths only | — | Call `run_wf` on workflow containing side effects without approval step | Require policy/gate at dispatch boundary | Direct service calls, CLI local mode |

## B. Budget enforcement

| ID | Control | Status | Code path | Tests | Positive control | Forced violation proposal | Expected fail-closed | Bypass / unverified paths |
|---|---|---|---|---|---|---|---|---|
| C13 | Pre-dispatch budget authorization (estimate hold) | PARTIAL | `mission_service.py:199` → `budget_service.authorize` (`budget_service.py:94`); only mission run path | `tests/test_mission_budget_wiring.py`, `test_budget_service.py` | Budget below estimate → BudgetDenied before workflow | Set `cost_limit` < estimate, run mission | Stop before provider call | `routers/workflows.py:111`, `routers/agents.py:208`, CLI paths skip budget_service (grep usage limited to mission_service/tests) |
| C14 | Concurrent spending enforcement | PARTIAL (process-local only) | `budget_service.py:28` `threading.RLock`; docstring states not distributed; no DB row/advisory lock (grep 0) | `test_budget_service.py:104-118`, `test_budget_resilience.py:44-60` (in-memory SQLite StaticPool, one connection) | Sequential overspend denied | N parallel `authorize` calls against Postgres from separate workers; assert reserved ≤ limit | One or more denied; invariant holds | Production has 4 workers (`entrypoint.sh:14`) → race window between `_sum` snapshot and insert |
| C15 | Actual-cost reconciliation (estimate vs actual) | PARTIAL | `budget_service.commit` (`:139`) sets `actual_usd`, returns `over_estimate`; `mission_service.py:249-264` commits `run.cost_usd.total` | `test_budget_resilience.py:72-86` | Commit actual > estimate → flagged `over_estimate` | Corrupt/omit step cost → commit 0 and compare | Over-estimate visible; no silent write-off | No invoice/provider reconciliation; cost only from adapter usage |
| C16 | Idempotent reservation/retry | PARTIAL | `idempotency_key` unique (`models/budget.py:21`), lookup `budget_service.py:109`; mission keys per-run | `test_budget_resilience.py:33-40`, `test_budget_service.py:88-96` | Same key returns same reservation | Same idempotency key with different amount | Return existing record | No request-level idempotency for mission run/approve (C4/H4) |
| C17 | Resource consumption on ambiguous provider failures | PARTIAL | `llm_harness/harness.py:96-127` retry/fallback; cost recorded only when `result.usage` present (`:107`); `cost_tracker._persist` best-effort (`:113`) | `tests/test_llm_harness.py` (tracker unit tests) | Successful call records cost | Simulate provider timeout after usage; inspect records | Ideally record or mark uncertain | Failed/ambiguous attempts can lose cost silently |
| C18 | Reservation lifecycle on failure/interrupt | PARTIAL | `mission_service.py:258-283` release on exception + KeyboardInterrupt; `budget_service.release:177` | `test_budget_resilience.py:63-73` | Failed run releases hold | Kill process after authorize before completion | Recovery/reaper should release or expire | No `SIGKILL`/crash recovery; no expiry column (`models/budget.py`) — reservation stays `reserved` forever |
| C19 | Eligibility of `budget` values (limit parsing) | ENFORCED (basic) | `budget_service._limit_from_mission` accepts `cost_limit`/`max_cost_usd`/`usd_limit`; `mission_service.py:180-190` estimate keys | `test_budget_service.py` | Missing limit → not enforced (`enforced: false`) | Mission with no budget → allowed by design | Depends on policy: absent limit = unlimited (current default) | Unlimited default may be policy decision |
| C20 | Budget increase requires approver | PARTIAL | `budget_service.request_increase` requires non-empty `approved_by` string, writes AuditEvent (`:228`) | `test_budget_service.py:80-86` | Empty approver rejected | Call API/CLI path with arbitrary string as approved_by | Should enforce user identity/role + approval workflow | No route/CLI wiring found; string is self-asserted |

## C. Audit and evidence

| ID | Control | Status | Code path | Tests | Positive control | Forced violation proposal | Expected fail-closed | Bypass / unverified paths |
|---|---|---|---|---|---|---|---|---|
| C21 | Append-only audit events | PARTIAL (convention only) | `models/audit.py:18,50` (`audit()` inserts + commits; helpers used in tasks/agents/budget) | `tests/test_audit.py` | Task creation writes AuditEvent | UPDATE/DELETE an audit row directly in DB | No DB-level enforcement today | Any DB actor/ORM code can mutate; no hash chain/trigger |
| C22 | Approval decisions recorded in audit trail | NOT IMPLEMENTED | `workflow_engine._log_event` writes `workflow_runs.events` only (`:507`); `approval_service` has no `audit()` call | none | — | Approve gate; query `audit_events` | Should have approval_granted/denied event with actor | Run JSON events are the only record |
| C23 | Event/log immutability and tamper detection | NOT IMPLEMENTED | `WorkflowRun.events`/`step_results` JSON columns (`models/workflow.py:53-54`) mutated in place; `_log_event` commits each event (`:517-523`) | none | — | Edit `workflow_runs.events` row JSON; verify no detection | Should detect tamper (hash/append-only log) | All events mutable in same row |
| C24 | Transactional consistency of decision + audit | PARTIAL | `approve_step` commits decision before `_log_event` (`workflow_engine.py:566` then `:568-569`) — two transactions; `audit()` commits by default (`models/audit.py:72-74`) | none | — | Induce failure between commit and event write | Decision without audit event possible | No single-transaction guarantee |
| C25 | Referential integrity of evidence/decisions | PARTIAL | `Signal`→`Mission` FK (`models/signal.py:37`), `Evidence`→`Signal` FK (`:76`); no FK to approval/decision/target/step record | `tests/test_economics.py`, signal tests | Signal linked to mission | Delete mission with signals (cascade exists) / orphan evidence attempt | DB FK rejects orphan evidence | Evidence not linked to approval record; approval lives in JSON not table |
| C26 | Durable system logs / retention | PARTIAL | `system_logger.py:14` `deque(maxlen=200)` in-process | none | Logs visible via endpoint in-process | Worker restart loses logs; 4 workers have separate buffers | Should persist structured logs | Volatile; per-worker buffers |
| C27 | Evidence traceability from outputs | PARTIAL | `signal_service.extract_from_mission` from `SIGNAL:`/`EVIDENCE:` markers; `webmcp` step evidence in `meta` (`workflow_engine.py:_run_webmcp_step`) | signal/webmcp tests | Markers create Signal+Evidence | Prompt injection to forge markers → trust boundary? | Marker output is untrusted; no verification | Content of evidence is model output, not independently verified |

## D. RFC-only guarantees (not implemented)

| Guarantee (from `APPROVAL_CONTRACT_REVIEW.md`) | Status |
|---|---|
| `ActionAuthorization` record + additive migration + indexes | RFC — no model/migration/table in `backend/` |
| RFC 8785 canonical JSON + SHA-256 digest binding | RFC — absent |
| Approve/revoke/consume/read APIs with role `approve_infrastructure_action` | RFC — absent |
| `pending → approved → consuming → consumed → executing → verified` state machine | RFC — absent |
| Executor submits authorization id/digest/target/idempotency key pre-execution | RFC — absent |
| Provider revision/CAS re-check, fail-closed | RFC — absent |
| Signals/Evidence correlated to request/decision/attempt/verification | RFC — absent |

## E. Coverage summary

- Existing tests cover: approval gate pause/resume, guard against re-approval (400), budget
  reservation/commit/release, budget idempotency (one key), an in-memory threaded budget
  authorization test (SQLite), interruption release, over-estimate visibility.
- Missing tests (proposed, not executed): Postgres multi-connection concurrency for budget and
  approvals, RBAC on approvals (no role exists), rejected/expired approval, changed payload after
  pause, bypass via `run_wf`/`run_agent`/CLI, crash recovery, audit tamper detection.
