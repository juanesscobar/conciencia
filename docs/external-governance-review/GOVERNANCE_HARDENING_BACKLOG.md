# GOVERNANCE_HARDENING_BACKLOG.md

Conciencia — External Governance Review · 2026-12-26 · PROPOSAL ONLY — not implemented

Sequencing rule: **REUSE → INTEGRATE → EXTEND → BUILD**. Preserve the existing Mission Control
architecture (missions, workflows, approval gates, budget reservations, signals/evidence). Do not
build a parallel system. Nothing here is executed without explicit human approval.

## 0. Minimal hardening sequence (recommended order)

1. **REUSE** — pass the authenticated actor into approvals and write `AuditEvent` (reuse `audit()`),
   enforce existing role vocabulary on approval/mission/workflow routes.
2. **INTEGRATE** — make mission start / approval consume atomic with DB row locks (`with_for_update`)
   and idempotency keys; reuse `budget_service` in the workflow/agent dispatch paths.
3. **EXTEND** — add lease/fencing fields to `MissionRun`, expiry to `BudgetReservation`, a reaper;
   bind approval to a canonical snapshot digest (extend step/approval record).
4. **BUILD** — implement the `ActionAuthorization` RFC (canonical JSON, lifecycle, revoke/consume
   APIs, execution-time revalidation) and a transactional outbox only after 1–3 are verified.

## 1. Items

### G1 — Approver identity + RBAC on approvals (REUSE)
- **Reuse:** `services/auth.get_current_user`; existing `User.role` values; `AuditEvent` + `audit()`.
- **Evidence/gap:** `approval_service.approve_gate` takes no user (`approval_service.py:95`);
  routers `workflows.py:158` / `missions.py:172` ignore `current_user`; no role check; approvals
  not written to `audit_events`.
- **Value:** who approved what becomes attributable; blocks any-user approval.
- **Risk:** low (signature change + route wiring); legacy CLI path needs a defined actor (e.g. OS
  user or explicit `--actor`).
- **Effort:** S.
- **Acceptance:** member-role user gets 403 on approve; approver id+role stored on step decision;
  `approval_granted`/`approval_rejected` AuditEvent written in the same transaction; CLI records
  actor.
- **Dependencies:** none.
- **Rollback:** feature flag `APPROVAL_ACTOR_REQUIRED`; revert signature defaults.
- **Matrix:** C2, C7, C22, C24.

### G2 — Atomic mission start and approval consume (INTEGRATE)
- **Reuse:** `mission_service.run_mission` status guard; `workflow_engine.approve_step` paused guard.
- **Evidence/gap:** check-then-act without locks (`mission_service.py:168→192`, `workflow_engine.py:541→566`);
  no `with_for_update` in backend.
- **Value:** prevents duplicate execution / double resume under concurrency and 4 workers.
- **Risk:** medium — lock ordering and long-running workflows: hold lock only around short
  state transition (not during provider calls); add `SELECT ... FOR UPDATE` on mission/run rows and
  commit the transition.
- **Effort:** M.
- **Acceptance:** concurrent `run` requests produce exactly one MissionRun (second 409); concurrent
  approve calls resume once; Postgres concurrency tests (two sessions) pass.
- **Dependencies:** G1 for actor in audit.
- **Rollback:** remove explicit locks (`with_for_update` is additive).
- **Matrix:** C3, C5, C6.

### G3 — Budget enforcement covers all dispatch paths + DB-level concurrency (INTEGRATE)
- **Reuse:** `budget_service.authorize/commit/release`; `BudgetReservation` table.
- **Evidence/gap:** only `mission_service.run_mission` calls it (`mission_service.py:199`);
  `routers/workflows.py:111`, `routers/agents.py:208`, CLI bypass; `threading.RLock` only
  (`budget_service.py:28`) with 4 production workers.
- **Value:** real spend ceiling regardless of entry point.
- **Risk:** medium — decide policy when a mission-less workflow has no budget (default deny vs
  global budget).
- **Effort:** M.
- **Acceptance:** DB row/advisory lock around reservation check+insert; cross-worker concurrency
  test reserves exactly up to limit; workflow/agent dispatch denied without budget policy; bypass
  tests fail closed.
- **Dependencies:** G2.
- **Rollback:** per-path flag `BUDGET_ENFORCE_WORKFLOWS`.
- **Matrix:** C12, C13, C14, C15.

### G4 — Reservation expiry, crash recovery, worker lease/fencing (EXTEND)
- **Reuse:** `BudgetReservation`, `MissionRun.status`.
- **Evidence/gap:** no expiry column; no reaper; no lease/fencing (`grep lease/fencing` = 0);
  crash leaves `reserved` / `running` indefinitely.
- **Value:** bounded stale state; no duplicate work from stale workers.
- **Risk:** medium — new background job; careful not to release legitimately long runs.
- **Effort:** M.
- **Acceptance:** reservation has `expires_at`; reaper marks expired `released`; `MissionRun` has
  `worker_id`/`lease_expires_at`; writes require valid lease; startup recovery marks stale runs
  `uncertain` (new status) and creates a resolution task.
- **Dependencies:** G2.
- **Rollback:** feature flag disables reaper; columns nullable.
- **Matrix:** C18, plus H9/H10.

### G5 — Approval-to-action binding (INTEGRATE/EXTEND pending RFC) 
- **Reuse:** existing `approval: true` gate as legacy; `step_results` storage; `Signal`/`Evidence`.
- **Evidence/gap:** no digest/target/expiry/revocation/single-use; `approval_token` unused
  (`workflow_engine.py:95`); `ActionAuthorization` absent.
- **Value:** approval cannot drift from the action it authorized.
- **Risk:** medium-high — design change; must keep legacy workflows working.
- **Effort:** M–L.
- **Acceptance (minimal binding):** at gate time store canonical snapshot + sha256 + target +
  expiry + approver; at resume re-check digest/expiry/consumed; second consume rejected; mismatch
  fails closed; tests for changed payload, expired, revoked, replay.
- **Dependencies:** G1, G2.
- **Rollback:** legacy `approval:true` path remains; typed binding behind feature flag.
- **Matrix:** C7–C10.

### G6 — Full `ActionAuthorization` RFC + provider revalidation (BUILD)
- **Reuse:** RFC `APPROVAL_CONTRACT_REVIEW.md`; existing mission/workflow links; signals/evidence.
- **Evidence/gap:** RFC only (zero code).
- **Value:** authorization record with lifecycle and verification for infrastructure actions.
- **Risk:** high scope; only after G1–G5 and provider CAS support.
- **Effort:** L.
- **Acceptance:** additive migration (record + attempt/idempotency unique + expiry indexes); APIs
  approve/revoke/consume/read with role `approve_infrastructure_action`; executor submits digest/
  target/idempotency before mutation; verification evidence linked by correlation id.
- **Dependencies:** G1, G2, G5; Lab adapter changes separately.
- **Rollback:** feature flag; no backfill of legacy decisions.
- **Matrix:** RFC table D.

### G7 — Tamper-evident audit & transactional decision logging (EXTEND)
- **Reuse:** `AuditEvent`, `audit()`, `WorkflowRun.events`.
- **Evidence/gap:** JSON events mutable in place; no hash chain/constraint; approvals not audit
  events; `approve_step` commits decision before event (two transactions); system logs volatile.
- **Value:** evidence suitable for external review.
- **Risk:** low-medium — append-only constraints/triggers and hash chain; storage growth/retention.
- **Effort:** M.
- **Acceptance:** AuditEvent insert-only at DB level (trigger/revoke UPDATE/DELETE), `prev_hash`/
  `hash` chain verifiable; approval decision + audit appended atomically; retention policy defined;
  durable log sink for system_logger.
- **Dependencies:** G1.
- **Rollback:** constraints droppable; hash column nullable.
- **Matrix:** C21, C23, C24, C26.

### G8 — Transactional outbox for side effects (EXTEND/BUILD)
- **Reuse:** workflow/step execution loop; existing DB.
- **Evidence/gap:** no outbox; multiple independent commits around dispatch (`workflow_engine.py`,
  `mission_service.py`).
- **Value:** no lost side effects/events on crash between commit and dispatch.
- **Risk:** medium — outbox worker and idempotent consumers required.
- **Effort:** M–L.
- **Acceptance:** side-effect intent written in same tx as state change; dispatcher consumes with
  idempotency key; crash between commit and dispatch is recoverable; duplicate dispatch deduped.
- **Dependencies:** G4 (leases).
- **Rollback:** feature flag per step type.
- **Matrix:** H8.

### G9 — Cost attribution + provider failure accounting (EXTEND)
- **Reuse:** `CostRecord`, `CostTracker`, `llm_harness` retry/fallback; P0-A nullable columns
  already in production schema (`cp002econ01`).
- **Evidence/gap:** best-effort persist (`cost_tracker.py:113`); failed attempts lose cost;
  CostRecord lacks mission/project at `23bfbe7` (schema columns exist, app not deployed).
- **Value:** "sin sorpresas": complete, attributable cost.
- **Risk:** low-medium — requires app deployment to use new columns; must not invent history.
- **Effort:** M.
- **Acceptance:** cost writes transactional/best-effort logged; mission_id populated on new rows;
  failed/ambiguous attempts recorded or flagged uncertain; reconciliation query per mission vs
  budget.
- **Dependencies:** P0-A schema (done); app release approval.
- **Rollback:** nullable columns; tracker flag.
- **Matrix:** C15, C17.

### G10 — Mission `approval_policy` enforcement (EXTEND)
- **Reuse:** `Mission.approval_policy` JSON; approval gate mechanism.
- **Evidence/gap:** persisted but ignored (`docs/SECURITY.md:54-55`).
- **Value:** declared policy actually applies; avoids silent bypass.
- **Risk:** low — may block existing missions without gates; default policy change.
- **Effort:** S–M.
- **Acceptance:** mission with policy requiring approval cannot execute side-effect steps without
  a gate; explicit error otherwise; migration guidance for existing missions.
- **Dependencies:** G5.
- **Rollback:** policy flag per mission preserved; legacy default unchanged until owner approves.
- **Matrix:** C11, H16.

### G11 — Claims alignment (docs only, wait for approval)
- Reuse `GOVERNANCE_CLAIMS_ALIGNMENT.md`; qualify public copy per its suggestions.
- **Effort:** S. **No publication in this phase.**

## 2. Test matrix to add (proposals, not executed)

- Postgres (not SQLite) tests with two independent connections: concurrent budget authorize,
  concurrent mission run, concurrent approve consume.
- RBAC tests: member vs approver role on all approval/mission/workflow routes.
- Binding tests: mutate step/workflow after pause → approve must fail; expired/revoked/replayed.
- Bypass tests: `run_wf`, `run_agent`, CLI paths must enforce policy/budget.
- Crash/recovery: kill between authorize and commit; reaper/lease recovery; uncertain state.
- Audit: DB-level UPDATE/DELETE rejection; hash chain verification; atomic decision+audit.
