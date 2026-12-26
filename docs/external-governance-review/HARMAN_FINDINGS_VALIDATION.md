# HARMAN_FINDINGS_VALIDATION.md

Conciencia — External Governance Review · 2026-12-26 · READ-ONLY validation

## Source note (important)

No verbatim message from Harman Rathi (AegisCBT) is stored in the repository or the workspace. The
only recorded context is the relationship dossier, which lists the topics of the technical
conversation: **"Governance, outbox, idempotency, worker fencing, crash recovery, budget
enforcement"** (`artifacts/ai-lounge-launch/ARM_INTERACTION_QUEUE.json`,
`STRATEGIC_FOUNDER_SHORTLIST.md`, `master-prompt-ai-lounge1.2.md`). The findings below are the
substantive technical claims that correspond to those topics plus the `APPROVAL_CONTRACT_REVIEW.md`
characterization (clone under `audits/infobay-2026-12-14/raw/clones/conciencia-ai-labs/`).

Classification vocabulary (required): **CONFIRMED · PARTIALLY CONFIRMED · ALREADY RESOLVED ·
NOT REPRODUCED · NOT VERIFIED**.

Method: read-only code inspection at `23bfbe7`, `v2-refactor` and the deployed `1f4ebf8` image
(SSH read-only); no production write; no paid calls; no destructive concurrency experiment was
executed against deployed infrastructure.

## Findings

| # | Claim (as reconstructed from the recorded topics) | Classification | Baselines | Evidence |
|---|---|---|---|---|
| H1 | **Approval gates are workflow continuation, not an authorization bound to a canonical action payload/target** — no digest, no snapshot, no target binding. | **CONFIRMED** | v2-refactor, 23bfbe7, prod 1f4ebf8 | `workflow_engine.py:87-105` (gate only writes status + random `approval_token`), `:530-575` (`approve_step` takes only step index/boolean); `approval_service.py:95-131`; no `ActionAuthorization` in `backend/` (grep 0); RFC is a separate document only (`APPROVAL_CONTRACT_REVIEW.md`). |
| H2 | **Approval consumption is not atomic** — concurrent approve calls can both observe the paused run and resume it. | **CONFIRMED** (by inspection) | all | `workflow_engine.py:541` check → mutation → `db.commit()` at `:566` with no `SELECT … FOR UPDATE`/row version (grep `with_for_update` = 0 across backend). No concurrency test exists for approvals. |
| H3 | **Mission start is not atomic; concurrent starts can duplicate execution.** | **CONFIRMED** (by inspection) | 23bfbe7, prod | `mission_service.py:168` guard on `mission.status`, then `MissionRun` insert + commit at `:192` before `mission.status="running"` is committed after `:215`. No lock/version. |
| H4 | **No idempotency for mission start or approval consumption.** | **CONFIRMED** | all | `routers/missions.py:161` run endpoint always creates a run; the only idempotency key is per-reservation `mission-run:{mission.id}:{run.id}` (`mission_service.py:202`), i.e. unique per new run; no request-level idempotency key for run/approve. |
| H5 | **Budget enforcement is process-local and not concurrency-safe across workers.** | **CONFIRMED** | 23bfbe7, prod (4 workers) | `budget_service.py:28` `threading.RLock`; module docstring explicitly says not a distributed lock and multi-worker needs DB advisory/row lock; prod `entrypoint.sh:14` `--workers 4`. Tests (`tests/test_budget_service.py:104-118`, `test_budget_resilience.py:44-60`) use in-memory SQLite `StaticPool` (single connection) — they do not prove Postgres multi-worker behaviour. |
| H6 | **Budget guard is bypassable through alternate execution paths.** | **CONFIRMED** | 23bfbe7, prod | `budget_service` is referenced only from `mission_service.py` (grep 67 hits, all in budget_service/tests/mission_service). `routers/workflows.py:111 run_wf` → `execute_workflow` and `routers/agents.py:208 run_agent` → adapter dispatch without `budget_service`; CLI `workflow run`/`agent` paths likewise. |
| H7 | **Cost accounting is post-execution and best-effort; ambiguous provider failures can lose cost; costs are not linked to mission/budget.** | **CONFIRMED** | 23bfbe7, prod | `cost_tracker.py:93-116` `_persist` swallows exceptions (`:113`); `harness.py:96-107` records cost only on success, so tokens consumed before a retryable failure/timeout are never recorded; `CostRecord` has no mission/project columns at `23bfbe7` (schema columns added by P0-A on 2026-12-25 are not populated by the deployed app). `mission_service.py:249-264` commits the run's step-sum cost to the reservation (estimate/actual visibility = partial mitigation). |
| H8 | **No transactional outbox** — events/side effects can be lost between DB commit and dispatch. | **CONFIRMED** | all | No outbox table/model/code in `backend/` (grep `outbox` = 0); workflow/dispatch/state writes are separate `db.commit()` calls (e.g. `workflow_engine.py:64,77`, `mission_service.py:192,215`). |
| H9 | **No worker fencing / lease** — a stale worker can resume and act after another worker took over. | **CONFIRMED** | all | No `worker_id`, `lease_expires_at`, fencing token in models (`grep fencing|lease` 0); execution is synchronous in-process (`workflow_engine.py:40`). |
| H10 | **No crash recovery / reaper** — interrupted runs and reservations stay `running`/`reserved` forever. | **CONFIRMED** | all | No recovery/reaper code found; reservation lifecycle only has explicit `commit`/`release` in `mission_service.run_mission` try/except + `KeyboardInterrupt` (`mission_service.py:258-283`). A process kill after `authorize` leaves status `reserved`; no expiry column on `BudgetReservation` (`models/budget.py:16-26`). |
| H11 | **Audit/evidence are mutable and not tamper-evident; approvals are not written to `audit_events`.** | **CONFIRMED** (partially mitigated) | all | `WorkflowRun.events`/`step_results` are in-place JSON columns (`models/workflow.py:53-54`) appended by `_log_event` (`workflow_engine.py:507`); `AuditEvent` (`models/audit.py:18`) has no immutability constraint/hash chain; `approve_step`/`approve_gate` never call `audit(...)`; `Signal`/`Evidence` (`models/signal.py:33,73`) have no FK to approval/decision; `system_logger.py:14` is a 200-entry in-memory deque. Some actions do write `AuditEvent` (tasks, agents, budget increase `budget_service.py:228`). |
| H12 | **Approval identity/RBAC is not enforced** — any authenticated user can approve; the approver is not stored. | **CONFIRMED** | all | `routers/workflows.py:158` and `routers/missions.py:172` depend only on `get_current_user`; the user object is never passed to `approval_service.approve_gate` (`:95`) or `workflow_engine.approve_step`; role checks exist only in `routers/agents.py:118`, `routers/settings.py:69`, leadhunter search endpoint. CLI (`cli.py:2457`) approves with no actor. |
| H13 | **Approval "source of truth" split between web and CLI** (public branch). | **ALREADY RESOLVED** in stabilization (`23bfbe7`); **still open in production** (`1f4ebf8` lacks `approval_service.py`, container grep = 0) | v2-refactor: split; 23bfbe7: shared `approval_service.pending_gates`; prod: old path | `approval_service.py:19`; `routers/workflows.py:127`; `cli.py:2457`; prod check: `approval_service.py` absent, `grep -c approval_service routers/workflows.py` = 0. |
| H14 | **Re-approving a completed run re-executes steps.** | **ALREADY RESOLVED** (and **NOT REPRODUCED**) | v2-refactor, 23bfbe7 | Guard `if run.status != "paused"` at `workflow_engine.py:541` exists in both branches; regression test `tests/test_audit_hardening.py:109-136` (400 on re-approve). |
| H15 | **Public branch has no budget guard at all** (budget JSON persisted only). | **CONFIRMED** for `v2-refactor`; **ALREADY RESOLVED** in `23bfbe7` and production (`1f4ebf8`) | see columns | `git ls-tree v2-refactor` → no `budget_service.py`; `budget_service.py:94+`; `mission_service.py:199`; prod container has `budget_service.py` and 9 references. |
| H16 | **`approval_policy` on a mission is not enforced** (persisted, no gate inserted). | **CONFIRMED** | all | Documented residual risk `docs/SECURITY.md:54-55`; no reader of `approval_policy` in `mission_service.py`/`workflow_engine.py`. |
| H17 | **Single-tenant data access (no per-tenant isolation).** | **CONFIRMED** | all | `docs/SECURITY.md` residual risk 1; no `tenant_id` on missions/evidence/cost/signals models. |

### Findings that could not be checked

| Item | Classification | Reason |
|---|---|---|
| Exact wording and count of Harman Rathi's findings | **NOT VERIFIED** | No verbatim message/artifact stored in the workspace or repo; topics reconstructed from the relationship dossier. |
| Real multi-worker overspend / double-approval reproduction on production | **NOT VERIFIED** (proposed) | Read-only phase; no destructive concurrency test against production. Forced-violation test proposals are in `GOVERNANCE_CONTROL_MATRIX.md`. |
| Runtime behavior of the external `ActionAuthorization` design | **NOT VERIFIED** | RFC only; zero code in `backend/`; not deployed. |

## Note on baseline applicability

- Findings H1–H12, H16, H17 apply to the **stabilization branch** and, where the code exists, to
  **production** (`1f4ebf8`); production additionally lacks the `approval_service` unification
  (H13).
- The public branch `v2-refactor` is **strictly weaker**: it additionally lacks `budget_service`
  (H15) and the shared approvals source of truth (H13); it already has the paused-run guard (H14).
