# GOVERNANCE_EXECUTION_PATH_INVENTORY.md

Conciencia Governance Core — G0 · 2026-12-26 · READ-ONLY inventory at `23bfbe7` (+ prod `1f4ebf8` notes)

Purpose: list every path that can trigger execution (agent dispatch / LLM call / tool call) or
change approval/budget state, and which governance controls each path actually enforces.

Legend: ✓ enforced · ~ partial/conditional · ✗ absent
Columns: auth = JWT dependency; RBAC = role check; actor = approver/actor identity stored;
approval = workflow gate applied; budget = budget_service authorize/commit; idem = idempotency.

## 1. HTTP API paths

| # | Method & route | Handler chain | auth | RBAC | actor | approval | budget | idem |
|---|---|---|---|---|---|---|---|---|
| A1 | `POST /api/v1/missions/{id}/run` | `routers/missions.py:161` → `mission_service.run_mission` (`:162`) → workflow_engine → adapter → llm_harness → CostTracker | ✓ | ✗ | ✗ | ~ step-level `approval` flags only (mission `approval_policy` ignored) | ✓ (authorize before, commit/release after) | ✗ (duplicate allowed) |
| A2 | `POST /api/v1/missions/{id}/approve` | `routers/missions.py:172` → `mission_service.approve_mission_step` (`:292`) → `workflow_engine.approve_step` (`:530`) | ✓ | ✗ | ✗ | ✓ gate | ✗ n/a | ✗ |
| A3 | `POST /api/v1/workflows/{wf_id}/run` | `routers/workflows.py:111 run_wf` → `execute_workflow` (`workflow_engine.py:40`) | ✓ | ✗ | ✗ | ~ step-level approval flags | ✗ | ✗ |
| A4 | `POST /api/v1/workflows/runs/{run_id}/approve` | `routers/workflows.py:158` → `approval_service.approve_gate` (`:95`) | ✓ | ✗ | ✗ | ✓ | ✗ n/a | ✗ |
| A5 | `POST /api/v1/workflows/runs/{run_id}/pause` \| `/cancel` | `routers/workflows.py:174,185` → `workflow_engine.pause_run/cancel_run` | ✓ | ✗ | ✗ | n/a | n/a | n/a |
| A6 | `GET /api/v1/workflows/runs/pending` | `routers/workflows.py:127` → `approval_service.pending_gates` (`:19`) | ✓ | ✗ | n/a | read-only queue | n/a | n/a |
| A7 | `POST /api/v1/agents/{agent_id}/run` | `routers/agents.py:208-209 run_agent` → adapter dispatch / `core.agent_runtime.run_in_runtime` | ✓ | ✗ | ✗ (audit actor=agent name) | ✗ | ✗ | ✗ |
| A8 | `PUT /api/v1/agents/runtimes/config` | `routers/agents.py:114-119` | ✓ | ✓ `role in admin/owner/ceo` | n/a | n/a | n/a | n/a |
| A9 | `POST /api/v1/assistant` / ask (`routers/assistant.py`, `services/ask_service.py`) | LLM path; no `budget_service` reference (grep) | ✓ | ✗ | ✗ | ✗ | ✗ | ✗ |
| A10 | `POST /api/v1/economics/external-cost` (`routers/economics.py`) | `economics_service.record_external_cost` on a MissionRun | ✓ | ✗ | ✗ | n/a | n/a (cost record only) | n/a |
| A11 | `GET /api/v1/costs/*`, `GET /api/v1/economics/*` | read-only aggregation of `cost_records` / `MissionRun` | ✓ | ✗ | n/a | n/a | n/a | n/a |

Notes:
- A1 is the only path that calls `budget_service` (static grep: budget_service referenced only in
  `mission_service.py`, `budget_service.py`, tests). Dynamic S8 demonstrates A3 and A7 dispatch
  with `budget_reservations = 0`.
- A2/A4 both accept any authenticated user; neither passes `current_user` down to the service,
  so no approver identity is stored (dynamic S4: HTTP 200 by role `member`, `has_actor_field=false`).
- A1/A3 run synchronously (`run_mission`/`execute_workflow` inside the request); a long workflow
  holds the HTTP request. No queue/lease.
- A9: `ask_service`/`llm` path is not budgeted; included for completeness from static grep
  (`budget_service` has no other callers).

## 2. CLI paths (`backend/cli.py`, at `23bfbe7`)

| # | Command | Handler | auth | RBAC | actor | approval | budget |
|---|---|---|---|---|---|---|---|
| C1 | `conciencia mission run <ref>` | `mission_app.command("run")` ~L1926 → `mission_service.run_mission` | ✗ direct DB session | ✗ | ✗ | ~ gates | ✓ (same service) |
| C2 | `conciencia approve <ref> [step]` / `conciencia reject` | `approve` ~L2388 → `approval_service.approve_gate` (`:2457`) | ✗ direct DB | ✗ | ✗ | ✓ | n/a |
| C3 | `conciencia mission plan/ create/ list/ inspect` | `mission_app.*` | ✗ direct DB | ✗ | ✗ | n/a | n/a |
| C4 | `conciencia workflow run <ref>` | `workflow_app.command("run")` ~L3191 → workflow_engine | ✗ direct DB | ✗ | ✗ | ~ | ✗ |
| C5 | `conciencia agent run` | `agent_app.command("run")` ~L3009 | ✗ direct DB | ✗ | ✗ | ✗ | ✗ |
| C6 | `conciencia economics summary / record-external` | `economics_app` ~L3940/3993 | ✗ direct DB | ✗ | ✗ | n/a | n/a |
| C7 | `conciencia status/approvals/crews/...` | read-only | ✗ direct DB | ✗ | n/a | n/a | n/a |

Notes: CLI uses `_make_session()` → `SessionLocal()` directly (no HTTP/JWT). `CONCIENCIA_LOCAL_MODE=1`
switches it to SQLite for local use (commit `23bfbe7`). Dynamic S8 exercised C2: CLI approve returned
0 and the gate became `approved` with no actor field.

## 3. Runtime / adapter paths

| # | Path | Entry | Budget | Approval | Cost / telemetry |
|---|---|---|---|---|---|
| R1 | Generic adapter (`GenericAgentAdapter`, `adapters/generic.py`) → `llm_harness.run_with_harness` → `CostTracker` → `CostRecord` | selected by `runtime=generic` (default) | only via A1 | only via A1 gate | best-effort `_persist` (swallows errors, `cost_tracker.py:113`); cost recorded only on success (`harness.py:107`) |
| R2 | OpenClaw adapter (`adapters/openclaw.py`) → subprocess `openclaw run --agent <role> <prompt>` | `runtime=openclaw` in agent | only via A1 | only via A1 gate | no token/cost mapping (returns output only; `simulated=True` if CLI missing) |
| R3 | External CLI runtime override (`core/agent_runtime.run_in_runtime`, used by A7 with `runtime` override) | `routers/agents.py` runtime override path | ✗ | ✗ | subprocess; AuditEvents at agent run level (task_started/completed/failed) |
| R4 | WebMCP tool step (`workflow_engine._run_webmcp_step`) | workflow step `webmcp` | ~ only if inside A1 mission run | ~ only if inside A1 gate | `webmcp_evidence` in step meta; harness tool allow/deny (`_tool_policy_error`) applies |
| R5 | Parallel block children (`workflow_engine._run_parallel_block`) | step `parallel: true` | ~ if inside A1 | ~ if inside A1 gate | each child has its own session; SQLite serialised; Postgres true parallelism |

Notes: When reached via A3/A7, R1–R5 have no budget reservation (dynamic S8 for R1 via A3/A7).
R2/R3/R4 were not dynamically exercised (no external CLI/network in the harness).

## 4. State-change endpoints (approval/budget/audit related)

| # | What | Where | Transactional? | Notes |
|---|---|---|---|---|
| T1 | Mission status → running / waiting_approval / completed / failed | `mission_service.py` `_sync_mission_run` etc. | separate commits per step | overlaps with run creation/authorize; non-atomic (S2) |
| T2 | BudgetReservation reserved → committed/released | `budget_service.py:139,177` | yes per update (single commit) | no expiry/reaper (S9) |
| T3 | Approval step status change | `workflow_engine.py:541-566` | single commit (decision) but `_log_event` commits separately (`:568`) | no AuditEvent; no actor |
| T4 | WorkflowRun events append | `workflow_engine.py:507` (`_log_event`) | commits per event | JSON field mutated in place |
| T5 | Allowed AuditEvent writes | `models/audit.py:50` callers: tasks, agents, budget increase, assistant | per-call commit | no constraint/trigger/hash |

## 5. Summary of control coverage by path

- **Budget**: only A1 / C1 (mission run path). All other dispatch entry points (A3, A7, C4, C5,
  and non-workflow LLM callers like A9) have **zero** budget enforcement.
- **Approval gate**: only where a workflow step declares `approval: true`; no gate is created from
  `Mission.approval_policy`; A7 has no gate.
- **RBAC**: only `PUT /agents/runtimes/config` (admin/owner/ceo), `settings` (admin/owner/ceo) and
  LeadHunter search; absent on mission run/approve, workflow run/approve/pause/cancel, agent run.
- **Actor identity**: nothing stores the authenticated user for approvals; CLI has no user context.
- **Idempotency**: only `BudgetReservation.idempotency_key`; no request-level keys for
  mission run/approve (S10).
- **Audit**: AgentExecution/AuditEvent for agent runs; workflow timeline in JSON; approvals absent
  from AuditEvent (S11).
