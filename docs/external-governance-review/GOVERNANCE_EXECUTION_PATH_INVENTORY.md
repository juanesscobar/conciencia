# GOVERNANCE_EXECUTION_PATH_INVENTORY.md

Conciencia Governance Core — **UPDATED for G1** (`4516b91`) · 2026-12-26
Baselines: G0 evidence `28242dc`; G1 `4516b91`; production remains `1f4ebf8` (unchanged).

Purpose: list every path that can trigger execution (agent dispatch / LLM call / tool call) or change
approval/budget state, with the governance controls each path enforces after G1.

Legend: ✓ enforced · ~ partial/conditional · ✗ absent
Columns: auth = JWT dependency; RBAC = role check; actor = approver/actor identity stored;
approval = workflow gate applied; budget = budget_service authorize/commit; idem = idempotency.

## 0. G1 changes to entry points (summary)

- **Approval entry points use the centralized authorization service** (`approval_service`):
  `POST /missions/{id}/approve`, `POST /workflows/runs/{id}/approve`, CLI `approve|reject`.
  Actor is mandatory (`require_approver`: admin/owner/ceo); missing → fail-closed
  (API 403, CLI exit 1). Actor is stored in `step_results.approved_by` + AuditEvent.
- **Mission start** (`POST /missions/{id}/run`, CLI `mission run`): atomic CAS (single winner),
  explicit transitions, `Idempotency-Key` support, explicit authorized `rerun` (approver actor).
- **CLI has no implicit privileged bypass**: approvals require `--actor`/`CONCIENCIA_ACTOR`
  resolved against the DB (`actor_from_username`); rerun requires approver actor.
- **Still open (G2/G3, NOT resolved by G1)**: budget enforcement on workflow/agent dispatch paths,
  approval→payload binding, expiry/revocation, crash recovery/reaper, outbox/fencing, evidence→approval FK.

## 1. HTTP API paths

| # | Method & route | Handler chain | auth | RBAC | actor | approval | budget | idem |
|---|---|---|---|---|---|---|---|---|
| A1 | `POST /api/v1/missions/{id}/run` | `routers/missions.py:run_mission` → `mission_service.run_mission(..., rerun, actor=current_user, idempotency_key=Idempotency-Key)` → CAS + workflow → adapter → llm_harness → CostTracker | ✓ | ~ rerun only (`require_rerun_authority`) | ✓ stored in mission_state_changed AuditEvent | ~ step-level `approval` flags only (mission `approval_policy` still ignored) | ✓ (authorize before, commit/release after) | ✓ `Idempotency-Key` header + MissionRun.idempotency_key |
| A2 | `POST /api/v1/missions/{id}/approve` | `routers/missions.py:approve_mission` → `mission_service.approve_mission_step(..., actor=current_user, idempotency_key)` → `workflow_engine.approve_step` (locked) | ✓ | ✓ approver roles | ✓ `approved_by` + AuditEvent | ✓ gate | ✗ n/a | ✓ optional `Idempotency-Key`; duplicate decision idempotent |
| A3 | `POST /api/v1/workflows/{wf_id}/run` | `routers/workflows.py:run_wf` → `execute_workflow` | ✓ | ✗ | ✗ | ~ step-level approval flags | ✗ (S8) | ✗ |
| A4 | `POST /api/v1/workflows/runs/{run_id}/approve` | `routers/workflows.py:approve_run` → `approval_service.approve_gate(..., actor=current_user, idempotency_key)` | ✓ | ✓ approver roles | ✓ | ✓ | ✗ n/a | ✓ |
| A5 | `POST /api/v1/workflows/runs/{run_id}/pause` \| `/cancel` | `workflow_engine.pause_run/cancel_run` | ✓ | ✗ | ✗ | n/a | n/a | n/a |
| A6 | `GET /api/v1/workflows/runs/pending` | `approval_service.pending_gates` | ✓ | ✗ | n/a | read-only queue | n/a | n/a |
| A7 | `POST /api/v1/agents/{agent_id}/run` | `routers/agents.py:run_agent` → adapter / `core.agent_runtime.run_in_runtime` | ✓ | ✗ | ✗ (audit actor=agent name) | ✗ | ✗ (S8) | ✗ |
| A8 | `PUT /api/v1/agents/runtimes/config` | `routers/agents.py` | ✓ | ✓ admin/owner/ceo | n/a | n/a | n/a | n/a |
| A9 | `POST /api/v1/assistant` / ask | `routers/assistant.py`, `services/ask_service.py` — LLM path, no `budget_service` reference | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ |
| A10 | `POST /api/v1/economics/external-cost` | `economics_service.record_external_cost` | ✓ | ✗ | ✗ | n/a | n/a (cost record only) | n/a |
| A11 | `GET /api/v1/costs/*`, `/economics/*` | read-only aggregation | ✓ | ✗ | n/a | n/a | n/a | n/a |

## 2. CLI paths (`backend/cli.py`, G1 @ `4516b91`)

| # | Command | Handler | auth | RBAC | actor | approval | budget | idem |
|---|---|---|---|---|---|---|---|---|
| C1 | `conciencia mission run <ref>` | `mission_run` → `mission_service.run_mission` | ✗ direct DB | ~ rerun requires approver actor | ✓ (actor from `--actor`/env when given; stored in audit) | ~ gates | ✓ (mission path) | ✓ `--idempotency-key` |
| C2 | `conciencia approve <ref> [step]` / `reject` | `approve`/`reject` → `actor_from_username` → `approval_service.approve_gate` | ✗ direct DB | ✓ approver roles (DB user lookup) | ✓ stored | ✓ | n/a | ✓ `--idempotency-key` |
| C3 | `conciencia mission plan/create/list/inspect` | `mission_app.*` | ✗ direct DB | ✗ | ✗ | n/a | n/a | n/a |
| C4 | `conciencia workflow run <ref>` | `workflow_app.command("run")` → workflow_engine | ✗ direct DB | ✗ | ✗ | ~ | ✗ (S8) | ✗ |
| C5 | `conciencia agent run` | `agent_app.command("run")` | ✗ direct DB | ✗ | ✗ | ✗ | ✗ | ✗ |
| C6 | `conciencia economics summary / record-external` | `economics_app` | ✗ direct DB | ✗ | ✗ | n/a | n/a | n/a |
| C7 | `conciencia status/approvals/...` | read-only | ✗ direct DB | ✗ | n/a | n/a | n/a | n/a |

Note: CLI command `approve`/`reject` require `--actor <username>` (or `CONCIENCIA_ACTOR`); the user
must exist, be active, and have an approver role. No implicit privileged CLI bypass.

## 3. Runtime / adapter paths

| # | Path | Entry | Budget | Approval | Cost / telemetry |
|---|---|---|---|---|---|
| R1 | Generic adapter → `llm_harness` → `CostTracker` → `CostRecord` | `runtime=generic` | only via A1/C1 | only via A1 gate | best-effort `_persist`; cost recorded on success only |
| R2 | OpenClaw adapter → subprocess `openclaw run` | `runtime=openclaw` | only via A1/C1 | only via A1 gate | no token/cost mapping |
| R3 | External CLI runtime override (`core.agent_runtime.run_in_runtime`) | A7 with runtime override | ✗ | ✗ | `AuditEvent` at agent run level |
| R4 | WebMCP tool step (`_run_webmcp_step`) | workflow step `webmcp` | ~ if inside A1 | ~ if inside A1 gate | `webmcp_evidence` in step meta; harness allow/deny |
| R5 | Parallel block children (`_run_parallel_block`) | step `parallel: true` | ~ if inside A1 | ~ if inside A1 gate | own sessions; SQLite serialised, Postgres parallel |

## 4. State-change endpoints (approval/budget/audit related)

| # | What | Where (G1) | Transactional? | Notes |
|---|---|---|---|---|
| T1 | Mission status transitions | `mission_service.run_mission` CAS; `_sync_mission_run`; `approve_mission_step` | ✓ atomic (CAS in one tx; `_sync_mission_run` single commit) + `mission_state_changed` audit in same tx | explicit allowed sets; duplicate start → MissionConflictError |
| T2 | BudgetReservation | `budget_service.py` | per-update commit (unchanged) | still no expiry/reaper (S9) |
| T3 | Approval step status + run status | `workflow_engine.approve_step` | ✓ locked row + decision + AuditEvent same commit | `approved_by` stored; idempotency key stored |
| T4 | WorkflowRun events append | `_log_event` | commits per event (after decision commit) | JSON mutable (G2) |
| T5 | AuditEvent writes | `models/audit.py:audit` (+G1 approval/transition callers) | `commit=False` for G1 callers → one commit; others per-call | no DB immutability (G2) |

## 5. Control coverage by path after G1

- **Approvals**: A2, A4, C2 all enforce centralized actor+RBAC, atomic consumption, audit, idempotency.
- **Mission run**: A1/C1 atomic start, explicit transitions, idempotency, rerun authorization; budget on A1/C1.
- **Budget**: still only A1/C1; A3/A7/C4/C5/A9 unbudgeted (S8).
- **Approval gate**: still opt-in per workflow step; `Mission.approval_policy` ignored (G2).
- **Remaining bypasses** (explicitly not resolved): budget via `run_wf`/agent run/CLI workflow+agent;
  action-binding gap (S5); expiry/revocation (S6); crash recovery (S9); evidence→approval FK (S11).
