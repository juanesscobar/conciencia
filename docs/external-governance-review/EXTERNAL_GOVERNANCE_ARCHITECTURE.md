# EXTERNAL_GOVERNANCE_ARCHITECTURE.md

Conciencia — External Governance Review & Architecture Evidence Pack · 2026-12-26
Phase: READ-ONLY (no fixes applied, nothing deployed or published)

## 1. Purpose

Describe the governance architecture actually present in the repository so an independent external
reviewer (Daniel Fairbanks) can assess it without relying on public marketing claims. This
document separates **implemented** behavior from **proposed RFCs** and states the baseline
(public branch, stabilization, or production) for each statement.

## 2. Baselines compared

| Baseline | Ref | Governance-relevant state |
|---|---|---|
| Public branch | `v2-refactor` @ `383ac44` | Workflow approval gate + paused-run guard exist. **No** `approval_service.py`, **no** `budget_service.py` (neither file exists on this branch). |
| Stabilization branch | `stabilization/ai-lounge-v1.1` | After `23bfbe7`, plus local-only CP-002 documentation/schema commits (`8b235c8`, `b0c42b2`, `f0d636f`). Governance code files in scope are identical to `23bfbe7`. |
| Stabilization commit | `23bfbe7` | Adds `approval_service.py` (canonical pending-gate source for API and CLI), mission UUID coercion, CLI packaging/local mode, runtime adapter reporting, SQLite-safe fan-out. Builds on earlier CP-001 commits present in `1f4ebf8` (budget wiring in `run_mission`, release on interruption, UUID serialization fix). |
| Production deployment | repo `1f4ebf8` (v81), backend image `sha256:29913824…` | Read-only inspection: `budget_service.py` present and referenced 9× in `mission_service.py`; `approval_service.py` **absent**; pending-approvals endpoint uses the older inline implementation; API runs 4 gunicorn workers. DB schema migrated to `cp002econ01` on 2026-12-25 (additive nullable cost columns only; application image unchanged). |

Machine-readable evidence is referenced inline (`path:line` relative to the repo root). Line
numbers refer to the stabilization commit `23bfbe7`; they are unchanged by the additive CP-002
commits.

## 3. Governance components (as implemented)

```
HTTP API (FastAPI, JWT bearer)          CLI (conciencia, direct DB session)
   │  routers/missions.py                    │  cli.py approve → approval_service.approve_gate
   │  routers/workflows.py  ────────────────┤
   │  routers/agents.py                      │
   ▼                                         ▼
mission_service.run_mission ──► workflow_engine.execute_workflow
   │  (status check, budget authorize)        │  step loop
   │                                         ├─ approval gate: pause + step_results.waiting_approval
   │                                         └─ adapter.dispatch_task (generic | openclaw)
   │                                              └─ llm_harness (retry/fallback) → CostTracker → CostRecord
   ▼
MissionRun / WorkflowRun / BudgetReservation / AuditEvent / Signal+Evidence
```

### 3.1 Mission lifecycle

- `mission_service.run_mission` — `backend/app/services/mission_service.py:162`.
  - Guard: `if mission.status in ("running", "waiting_approval"): raise` — `mission_service.py:168`.
  - Creates `MissionRun(status="running")` and commits — `mission_service.py:192`.
  - Calls `budget_service.authorize(...)` — `mission_service.py:199` — **before** workflow execution.
  - Sets `mission.status = "running"` afterwards — `mission_service.py:215`-ish.
  - Commits actual cost (`budget_service.commit`) or releases on failure/interruption — `mission_service.py:261-283`.
  - No row-level lock (`with_for_update`) exists anywhere in the backend (grep count 0); the
    check-then-act sequence is not atomic across concurrent requests or workers.
- `Mission.status` values: `draft|planned|ready|running|paused|waiting_approval|completed|failed|cancelled`
  (`backend/app/models/mission.py:30-33`).
- `Mission.approval_policy` is persisted as JSON but **does not create approval gates**
  (documented residual risk: `docs/SECURITY.md:54-55`).

### 3.2 Approval gates (implemented behavior)

- Workflow step `approval: true` → `workflow_engine.execute_workflow` appends
  `{status: "waiting_approval", approval_token: <random>}` to `step_results`, sets run + workflow
  to `paused` and returns — `backend/app/services/workflow_engine.py:87-105`.
- Pending gates are read from paused runs through the canonical service
  `approval_service.pending_gates` — `backend/app/services/approval_service.py:19`.
  API (`routers/workflows.py:127`) and CLI (`cli.py` approvals) share this function after `23bfbe7`
  (public `v2-refactor` had two different implementations).
- Approval consumption: `approval_service.approve_gate` (`approval_service.py:95`) resolves mission
  vs workflow path and calls `mission_service.approve_mission_step` (`:129`) or
  `workflow_engine.approve_step` (`:131`).
- `workflow_engine.approve_step` — `workflow_engine.py:530`:
  - Guard `if run.status != "paused": raise` — `workflow_engine.py:541` (prevents re-approving
    completed/failed runs; covered by `tests/test_audit_hardening.py:109-136`).
  - Flips the waiting step to `approved`/`rejected` in `step_results`, sets run status
    running/cancelled, advances `current_step`, commits, then resumes `execute_workflow`
    (`workflow_engine.py:552-575`).
  - Approval does **not** validate `approval_token` (generated at `workflow_engine.py:95` and never
    read back — grep finds no consumer).
- The approval records live only inside the mutable `workflow_runs.step_results` JSON; there is no
  approver identity, expiry, revocation, single-use counter, payload digest, target, or
  execution-time revalidation. `approve_gate`/`approve_step` receive no user object.
- **Proposed only:** `ActionAuthorization` RFC (external to this repo, review doc
  `APPROVAL_CONTRACT_REVIEW.md`, clone under `audits/infobay-2026-12-14/raw/clones/conciencia-ai-labs/`).
  Grep for `ActionAuthorization` in `backend/` returns zero hits — no model, migration, API or table
  exists.

### 3.3 Budget / economics

- `budget_service.py`: reservation lifecycle `authorize` (`:94`), `commit` (`:139`), `release`
  (`:177`), `request_increase` (`:197`), `snapshot` (`:76`), `list_reservations`.
  - Persisted `BudgetReservation` rows (`models/budget.py:16`) with unique `idempotency_key`
    (`:21`), `estimated_usd`, `actual_usd`, `status` (`:24`).
  - Concurrency control is a **process-local** `threading.RLock` (`budget_service.py:28`) plus
    SQLAlchemy transaction; the module docstring states explicitly it is not a distributed lock and
    a multi-worker deployment needs a DB advisory/row lock. Production runs 4 workers
    (`backend/entrypoint.sh:14`).
  - `authorize` is only called from `mission_service.run_mission`; `routers/workflows.run_wf`
    (`routers/workflows.py:111`) and `routers/agents.run_agent` (`routers/agents.py:208`) do not
    call budget_service.
  - No expiry/lease, no background reaper; reservations left `reserved` on process crash.
- Cost records: `CostTracker.record` → `_persist` (`llm_harness/cost_tracker.py:59,93`) writes a
  `CostRecord` in a best-effort `try/except` (`:113`). `run_with_harness` retries/falls back
  (`llm_harness/harness.py:41,96`) and records usage only on a successful provider response
  (`:107`); costs consumed by failed attempts are not recorded.
- At `23bfbe7` `CostRecord` has no mission/project link; the 2026-12-25 production migration
  (`cp002econ01`) added nullable attribution columns to the schema, but the running application
  image remains `1f4ebf8` and does not populate them.
- `economics_service.py` aggregates `MissionRun`/`CostRecord` for inspection only
  (`routers/economics.py`, no billing).

### 3.4 Audit, logs, evidence

- `AuditEvent` (`models/audit.py:18`, JSON `payload` `:33`, helper `audit()` `:50`) is append-only by
  convention only: no DB constraint, trigger, or hash chain prevents UPDATE/DELETE by a DB actor.
  Writes exist for some task/agent actions and budget increase (`budget_service.py:228`); approval
  decisions do not write `AuditEvent`, and the helper takes arbitrary string `actor`.
- `WorkflowRun.events` and `step_results` are JSON columns on the `workflow_runs` row
  (`models/workflow.py:53-54`), appended by `_log_event` (`workflow_engine.py:507`) which commits on
  every event. They are mutable in place; there is no immutability or hash chaining. `MissionRun.logs`
  is a copy of events produced by `_sync_mission_run` (`mission_service.py:374`).
- `system_logger.py` keeps the last 200 log entries in an in-process `deque` (`:14`) — volatile.
- `Signal`/`Evidence` (`models/signal.py:33,73`) reference `mission_id` (`:37`) and `signal_id`, but
  have no FK to approvals/decisions/targets.
- No outbox table, no worker lease/fencing columns, no heartbeat/reaper found in `backend/`
  (`outbox|fencing|lease_expires` grep → only an unrelated `expires_at` in the JobScout module).

### 3.5 Authorization model

- Every control-plane router depends on `get_current_user` (JWT bearer); public endpoints are
  `/api/v1/auth/register|login` and the LeadHunter intake webhook by design (`docs/SECURITY.md`).
- Role checks exist only in a few places: `routers/agents.py:118`, `routers/settings.py:69`,
  `modules/leadhunter/endpoints/search_endpoints.py:164` (`role in ("admin","owner","ceo")`).
- Mission run/approve, workflow run/approve/pause/cancel and agent run endpoints do not check roles
  and do not pass the authenticated user to service functions (approval actor is not recorded).
- CLI operates on a direct DB session (`cli.py` `_make_session`), so its actions have no JWT actor
  context either; `cli.py:2457` calls `approval_service.approve_gate(db, ...)` without an actor.

## 4. Trust boundaries and invariants (actual)

| Boundary | What is enforced | What is not |
|---|---|---|
| API → service | JWT required; some endpoints admin-only | RBAC for approvals/missions/workflows; tenant isolation (single-tenant by design, `docs/SECURITY.md` risk 1) |
| Approval → execution | pause/resume; guard against re-approval of a finished run | binding of the approval to the exact action/target; approver identity; expiry/revocation; single-use consumption; revalidation at execution time |
| Budget → providers | authorization before mission workflow; estimate/actual commit; release on handled failure/interrupt | DB-level concurrency control across workers; coverage of non-mission dispatch paths; crash recovery; reservation expiry |
| Cost accounting | per-call `CostRecord` on success | durability on failures (best-effort), mission/project attribution (schema only, app not deployed), invoice reconciliation |
| Audit/evidence | structured events persisted on the run row; AuditEvent table | tamper evidence, immutability, transactional consistency with the decision, retention policy |

## 5. Summary

The Control Plane has a real workflow engine with human pause points, a persistent budget reservation
model and an audit/evidence surface. The guarantees are **execution-flow and visibility controls**,
not authorizations bound to a canonical action, and they are not yet concurrency-safe across
workers, crash-recoverable, or tamper-evident. Several controls exist only in the external
`ActionAuthorization` RFC. The production deployment lags the stabilization commit for approval
source-of-truth and adapter reporting.
