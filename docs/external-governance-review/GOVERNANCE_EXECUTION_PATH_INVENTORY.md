# GOVERNANCE_EXECUTION_PATH_INVENTORY.md

Conciencia Governance Core — **UPDATED for G2** (`58c2495`) · 2026-12-26
Baselines: G1 `4516b91`; G2 `58c2495`; production remains `1f4ebf8` (unchanged).

Purpose: list every path that can trigger execution (agent dispatch / LLM call / tool call) or
change approval/budget state, with the governance controls each path enforces after G2.

Legend: ✓ enforced · ~ partial/conditional · ✗ absent
Columns: auth; RBAC; actor; approval; **budget**; idem.

## 0. G2 changes to entry points (summary)

- **Unified budget enforcement** via `budget_service.authorize_dispatch` + settle/release/mark_uncertain:
  mission run (existing path, now actor/attribution + hold across approval), workflow run API + CLI,
  agent run API + CLI. HTTP 402 `budget_denied` when an applicable scope limit is exceeded.
- **Reservation lifecycle** reserved → settled / released / uncertain; transactional audit events;
  exact micro-USD arithmetic; PostgreSQL advisory locks in sorted scope order; idempotency binding
  (`idempotency_key` + `request_hash`).
- **Still open**: approval binding/expiry (G3), crash recovery/fencing/outbox (G4), assistant/ask
  LLM path budget (excluded from claim), non-mission workflow approval-resume continuation gap.

## 1. HTTP API paths

| # | Method & route | Handler chain | auth | RBAC | actor | approval | budget | idem |
|---|---|---|---|---|---|---|---|---|
| A1 | `POST /api/v1/missions/{id}/run` | `routers/missions.py` → `mission_service.run_mission` → CAS → workflow → adapter → llm_harness → CostTracker | ✓ | ~ rerun only | ✓ (audit/authorize) | ~ step flags (`approval_policy` ignored) | ✓ authorize_dispatch mission scope; held during waiting_approval; settle/release | ✓ `Idempotency-Key` + MissionRun key |
| A2 | `POST /api/v1/missions/{id}/approve` | `mission_service.approve_mission_step` → `workflow_engine.approve_step` (locked) | ✓ | ✓ approver roles | ✓ | ✓ gate | ✓ settles held reservation on completion; releases on reject/failure | ✓ optional header; actor-bound |
| A3 | `POST /api/v1/workflows/{wf_id}/run` | `routers/workflows.py:run_wf` → `authorize_dispatch` → `execute_workflow` → settle | ✓ | ✗ | ✓ actor id in reservation | ~ step flags | ✓ `workflow:<id>`; 402 deny | ✓ optional `Idempotency-Key` |
| A4 | `POST /api/v1/workflows/runs/{run_id}/approve` | `approval_service.approve_gate` (locked) | ✓ | ✓ approver roles | ✓ | ✓ | ~ mission-linked: settles via mission path; non-mission workflow resume not re-reserved (documented gap) | ✓ actor-bound |
| A5 | `POST /api/v1/workflows/runs/{run_id}/pause` \| `/cancel` | `workflow_engine.pause_run/cancel_run` | ✓ | ✗ | ✗ | n/a | n/a | n/a |
| A6 | `GET /api/v1/workflows/runs/pending` | `approval_service.pending_gates` | ✓ | ✗ | n/a | read-only | n/a | n/a |
| A7 | `POST /api/v1/agents/{agent_id}/run` | `routers/agents.py:run_agent` → `authorize_dispatch` (agent scope) → adapter / run_in_runtime → settle | ✓ | ✗ | ✓ actor id in reservation | ✗ | ✓ `agent:<id>` (estimate `cost_per_execution`); 402 deny | ✓ optional `Idempotency-Key` |
| A8 | `PUT /api/v1/agents/runtimes/config` | `routers/agents.py` | ✓ | ✓ admin/owner/ceo | n/a | n/a | n/a | n/a |
| A9 | `POST /api/v1/assistant` / ask | `routers/assistant.py`, `services/ask_service.py` — LLM path, **no budget_service** | ✓ | ✗ | ✗ | ✗ | ✗ **excluded from G2 claim** | ✗ |
| A10 | `POST /api/v1/economics/external-cost` | `economics_service.record_external_cost` | ✓ | ✗ | ✗ | n/a | n/a (cost record only, not a dispatch) | n/a |
| A11 | `GET /api/v1/costs/*`, `/economics/*` | read-only aggregation; economics now includes `budget` snapshot (reserved/settled/uncertain/available) | ✓ | ✗ | n/a | n/a | n/a | n/a |

## 2. CLI paths (`backend/cli.py`, G2 @ `58c2495`)

| # | Command | Handler | auth | RBAC | actor | approval | budget | idem |
|---|---|---|---|---|---|---|---|---|
| C1 | `conciencia mission run <ref>` | `mission_service.run_mission` | ✗ direct DB | ~ rerun approver actor | ✓ | ~ gates | ✓ mission scope | ✓ `--idempotency-key` |
| C2 | `conciencia approve <ref> [step]` / `reject` | `approval_service.approve_gate` | ✗ direct DB | ✓ approver roles (DB lookup) | ✓ | ✓ | ~ settles mission reservation on completion | ✓ `--idempotency-key` (actor-bound) |
| C3 | `conciencia mission plan/create/list/inspect` | `mission_app.*` | ✗ | ✗ | ✗ | n/a | n/a | n/a |
| C4 | `conciencia workflow run <ref>` | `workflow_run_cmd` → `authorize_dispatch` → `execute_workflow` → settle | ✗ | ✗ | ✗ (CLI has no user) | ~ | ✓ `workflow:<id>` | ✓ `--idempotency-key` |
| C5 | `conciencia agent run` | `agent_run` → `authorize_dispatch` → adapter → settle | ✗ | ✗ | ✗ | ✗ | ✓ `agent:<id>` | ✓ `--idempotency-key` |
| C6 | `conciencia economics summary / record-external` | `economics_app` | ✗ | ✗ | ✗ | n/a | n/a | n/a |
| C7 | `conciencia status/approvals/...` | read-only | ✗ | ✗ | n/a | n/a | n/a | n/a |

CLI trust boundary (G1/G2 preflight): CLI authenticates by DB credentials; `--actor` is an asserted
approver username resolved against the DB (role checked) — an audit attestation, not cryptographic
authentication. Anyone with DB credentials can already modify the DB directly.

## 3. Runtime / adapter paths

| # | Path | Entry | Budget | Approval | Cost / telemetry |
|---|---|---|---|---|---|
| R1 | Generic adapter → `llm_harness` → `CostTracker` → `CostRecord` | `runtime=generic` | ✓ via enclosing reservation (A1/A3/A7/C1/C4/C5) | via enclosing gate | best-effort `_persist`; cost on success only |
| R2 | OpenClaw adapter → subprocess `openclaw run` | `runtime=openclaw` | ✓ via enclosing reservation | via enclosing gate | no token/cost mapping |
| R3 | External CLI runtime override (`core.agent_runtime.run_in_runtime`) | A7 runtime override | ✓ via A7 reservation | ✗ | AuditEvent at agent run level |
| R4 | WebMCP tool step (`_run_webmcp_step`) | workflow step `webmcp` | ✓ via enclosing workflow/mission reservation | via enclosing gate | `webmcp_evidence`; harness allow/deny |
| R5 | Parallel block children (`_run_parallel_block`) | step `parallel: true` | ✓ via enclosing reservation | via enclosing gate | own sessions |

## 4. State-change endpoints (approval/budget/audit related)

| # | What | Where (G2) | Transactional? | Notes |
|---|---|---|---|---|
| T1 | Mission status transitions | `mission_service` CAS / `_sync_mission_run` / approve | ✓ atomic + `mission_state_changed` audit same tx | G1 |
| T2 | BudgetReservation create | `authorize_dispatch` | ✓ atomic (advisory locks + sum + insert + audit `created` in one commit) | G2 |
| T3 | BudgetReservation settle/release/uncertain | `settle`/`release`/`mark_uncertain` | ✓ row-locked + audit same tx | G2 |
| T4 | Approval decision | `workflow_engine.approve_step` | ✓ locked + AuditEvent same tx | G1 |
| T5 | WorkflowRun events append | `_log_event` | commits per event (after decision commit) | JSON mutable (G4) |
| T6 | AuditEvent writes | `models/audit.py:audit` (+ G1/G2 callers) | G1/G2 callers commit=False; denial after rollback | no DB immutability (G4) |

## 5. Control coverage by path after G2

- **Budget**: A1/A2 continuation/A3/A4 (mission-linked)/A7/C1/C4/C5 and adapter-contained paths (R1–R5)
  require a reservation. **Ungoverned:** A9 assistant/ask; A10 not a dispatch.
- **Approval**: gate opt-in per step; `Mission.approval_policy` still ignored (G3); G1 actor/RBAC/atomic
  consumption retained.
- **RBAC**: approver roles on approve + rerun; other routes unchanged (G3).
- **Idempotency**: mission run (G1), budget reservations (G2 key+hash), approvals (actor-bound, G1/G2).
- **Remaining gaps**: S5/S6 (G3), S9 crash recovery/fencing/outbox (G4), non-mission workflow
  approval-resume continuation (P10), assistant/ask path (excluded).
