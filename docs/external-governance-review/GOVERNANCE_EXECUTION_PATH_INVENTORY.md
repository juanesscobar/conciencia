# GOVERNANCE_EXECUTION_PATH_INVENTORY.md

Conciencia Governance Core — **UPDATED for G4** (branch `governance/g4-reliable-execution`) · 2026-12-27
Baselines: G1 `4516b91`; G2 `58c2495`; G3 `a354d63`; G4 `a43a540` (branch `governance/g4-reliable-execution`);
production remains `1f4ebf8` (unchanged).

Purpose: list every path that can trigger execution (agent dispatch / LLM call / tool call) or
change approval/budget state, with the governance controls each path enforces after G4.

Legend: ✓ enforced · ~ partial/conditional · ✗ absent
Columns: auth; RBAC; actor; approval; **budget**; idem; **G3 authorization binding**; **G4 durable execution**.

## 0. G4 changes to entry points (summary)

- **Durable execution outbox**: `consume_authorization` now creates an `ExecutionIntent`
  (immutable action snapshot, digest, budget reservation, deterministic provider
  idempotency key, state, attempts, lease/fencing) in the SAME transaction as
  authorization consumption.
- **Worker claim/lease/fencing**: `execution_service` claims with row lock /
  `FOR UPDATE SKIP LOCKED`, monotonic fencing tokens, leases, conditional
  heartbeat/state updates; stale workers cannot overwrite state; crash recovery
  requeues `claimed`-only expired intents and moves expired `dispatching` intents
  to `reconciling` (never auto-redispatched).
- **Outcome & budget recovery**: `executed` settles actual once; `failed_confirmed`
  releases; `uncertain`/`reconciling` retain uncertain reservation. Reaper releases
  only idle `reserved` reservations past TTL without intent/gate link; never uncertain.
- **Provider capabilities**: `provider_capabilities.py`; same provider key on
  authorized idempotent retry; non-idempotent/unknown not retried automatically.
- **Governed direct paths**: `POST /api/v1/webmcp/run` and
  `POST /api/v1/agents/{id}/run` now create a policy-authorized
  `ActionAuthorization` + durable intent and dispatch through the outbox;
  `governance.direct_execution_policy=blocked` rejects them (403).
- **Reconciliation**: `reconcile_execution` (approver authority, evidence, audit).
- **Audit**: transactional with state changes; tamper-evident hash chain NOT
  implemented (documented non-claim).
- **Leadhunter test flake root cause fixed**: `create_job(start_thread=False)`
  for synchronous execution; full suite 484 passed / 0 failed.
- **Remaining excluded**: assistant/ask path; external side effects inside runtimes
  beyond the Conciencia dispatch boundary; non-gated mission crash auto-resume.

## 0. G3 changes to entry points (summary)

- **ActionAuthorization binding**: an `approval: true` workflow gate now creates an
  `ActionAuthorization` bound to the canonical descriptor of the following step
  (RFC 8785 JSON + SHA-256 digest, target, tool identity, parameters). Approval
  revalidates the digest; resume consumes the authorization atomically at the
  dispatch boundary and dispatches the deep-copied validated snapshot.
- **Lifecycle**: expiry, revocation, single-use consumption, deterministic
  concurrent consume/revoke, idempotent approval bound to actor+operation+payload.
- **Approval policy**: `Mission.approval_policy` validated (fail closed) and
  requires a declared approval gate when approval is required.
- **Budget continuation**: paused non-mission workflow keeps its reservation
  held; approval reuses it or creates a `workflow_resume` reservation (remaining
  `max_cost` estimate) and settles/releases/uncertain by outcome.
- **New endpoints**: `POST /api/v1/workflows/runs/{run_id}/revoke`,
  `POST /api/v1/authorizations/{id}/revoke`, `GET /api/v1/authorizations*`.
- (Historical G3 note) still not covered at G3: direct `POST /api/v1/webmcp/run`,
  direct agent run (budget only), assistant/ask path (excluded), S9 recovery (G4).
  Direct webmcp/agent are now governed in G4 (see §0).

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
| A3 | `POST /api/v1/workflows/{wf_id}/run` | `routers/workflows.py:run_wf` → `authorize_dispatch` → `execute_workflow` → settle (or keep hold when paused) | ✓ | ✗ | ✓ actor id in reservation | ✓ gate creates ActionAuthorization | ✓ `workflow:<id>`; held while paused; 402 deny | ✓ optional `Idempotency-Key` | ✓ binding on next step after gate |
| A4 | `POST /api/v1/workflows/runs/{run_id}/approve` | `approval_service.approve_gate` → `workflow_engine.approve_step` (locked) | ✓ | ✓ approver roles | ✓ | ✓ bindings verified (digest/target/tool) | ✓ mission-linked settles via mission path; non-mission reuses hold or creates `workflow_resume` reservation | ✓ actor-bound | ✓ consume atomically at dispatch |
| A4b | `POST /api/v1/workflows/runs/{run_id}/revoke` | `approval_service.revoke_gate` | ✓ | ✓ approver roles | ✓ | ✓ revokes gate before consumption | releases workflow reservation | n/a | ✓ authorization → revoked; run cancelled |
| A4c | `GET /api/v1/authorizations*`, `POST /api/v1/authorizations/{id}/revoke` | `routers/authorizations.py` | ✓ | ✓ revoke requires approver role | ✓ | n/a | n/a | n/a | ✓ read + explicit revocation |
| A5 | `POST /api/v1/workflows/runs/{run_id}/pause` \| `/cancel` | `workflow_engine.pause_run/cancel_run` | ✓ | ✗ | ✗ | n/a | n/a | n/a |
| A6 | `GET /api/v1/workflows/runs/pending` | `approval_service.pending_gates` | ✓ | ✗ | n/a | read-only | n/a | n/a |
| A7 | `POST /api/v1/agents/{agent_id}/run` | `routers/agents.py:run_agent` → `authorize_dispatch` (agent scope) → `execution_service.begin_direct_action` (policy-authorized authz + outbox) → adapter / run_in_runtime → `finish_direct_action` | ✓ | ✗ (authz user) | ✓ actor id in reservation + requesting actor | ✓ policy-authorized authz (no human gate; audited `human_approval:false`) | ✓ `agent:<id>`; outcome settles/releases/uncertain via intent; 402 deny | ✓ optional `Idempotency-Key` | ✓ policy-authorized authz bound to digest | ✓ claim/fence/outcome; blocked by setting |
| A8 | `PUT /api/v1/agents/runtimes/config` | `routers/agents.py` | ✓ | ✓ admin/owner/ceo | n/a | n/a | n/a | n/a |
| A9 | `POST /api/v1/assistant` / ask | `routers/assistant.py`, `services/ask_service.py` — LLM path, **no budget_service** | ✓ | ✗ | ✗ | ✗ | ✗ **excluded from G2/G3 claim** | ✗ | ✗ excluded |
| A10 | `POST /api/v1/economics/external-cost` | `economics_service.record_external_cost` | ✓ | ✗ | ✗ | n/a | n/a (cost record only, not a dispatch) | n/a |
| A11 | `GET /api/v1/costs/*`, `/economics/*` | read-only aggregation; economics now includes `budget` snapshot (reserved/settled/uncertain/available) | ✓ | ✗ | n/a | n/a | n/a | n/a |
| A12 | `POST /api/v1/webmcp/run` | `routers/webmcp.py` → `execution_service.run_direct_action` (policy-authorized authz + outbox) → `wm.run_script` | ✓ | ✗ (authz user) | ✓ requesting actor | ✓ policy-authorized authz (no human gate; audited `human_approval:false`) | ~ spending ceiling 0 (no budget cost model) | ~ key on intent | ✓ policy-authorized authz bound to digest | ✓ claim/fence/outcome; blocked by setting |

## 2. CLI paths (`backend/cli.py`, G2 @ `58c2495`)

| # | Command | Handler | auth | RBAC | actor | approval | budget | idem |
|---|---|---|---|---|---|---|---|---|
| C1 | `conciencia mission run <ref>` | `mission_service.run_mission` | ✗ direct DB | ~ rerun approver actor | ✓ | ~ gates | ✓ mission scope | ✓ `--idempotency-key` |
| C2 | `conciencia approve <ref> [step]` / `reject` | `approval_service.approve_gate` | ✗ direct DB | ✓ approver roles (DB lookup) | ✓ | ✓ G3 binding verified + consumed | ✓ settles mission reservation on completion; non-mission continuation reservation | ✓ `--idempotency-key` (actor-bound) | ✓ |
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
| R4 | WebMCP tool step (`_run_webmcp_step`) | workflow step `webmcp` | ✓ via enclosing workflow/mission reservation | via enclosing gate — G3 descriptor `action_type=webmcp_action`, `tool_identity=webmcp:<url>` | `webmcp_evidence`; harness allow/deny |
| R5 | Parallel block children (`_run_parallel_block`) | step `parallel: true` | ✓ via enclosing reservation | via enclosing gate — G3 binds the block descriptor (`tool_identity=parallel_block`, children in parameters); children not separately authorized | own sessions |

## 4. State-change endpoints (approval/budget/audit related)

| # | What | Where (G2) | Transactional? | Notes |
|---|---|---|---|---|
| T1 | Mission status transitions | `mission_service` CAS / `_sync_mission_run` / approve | ✓ atomic + `mission_state_changed` audit same tx | G1 |
| T2 | BudgetReservation create | `authorize_dispatch` | ✓ atomic (advisory locks + sum + insert + audit `created` in one commit) | G2 |
| T3 | BudgetReservation settle/release/uncertain | `settle`/`release`/`mark_uncertain` | ✓ row-locked + audit same tx | G2 |
| T4 | Approval decision | `workflow_engine.approve_step` | ✓ locked + AuditEvent same tx | G1; G3 adds ActionAuthorization approve/reject + digest revalidation |
| T5 | WorkflowRun events append | `_log_event` | commits per event (after decision commit) | JSON mutable (no tamper-evidence) |
| T6 | AuditEvent writes | `models/audit.py:audit` (+ G1–G4 callers) | callers commit=False in same tx; denial after rollback | no DB immutability / tamper-evident chain (documented non-claim) |
| T7 | ActionAuthorization state changes | `authorization_service` | ✓ row-locked (PG `FOR UPDATE`) + AuditEvent same tx | G3 |
| T8 | Authorization consumption + dispatch attempt | `consume_authorization` (creates ExecutionIntent same tx) → `execution_service.claim_intent` + `mark_dispatching` | ✓ atomic single-winner commit before external call | G3/G4 |
| T9 | ExecutionIntent claim/lease/fencing/outcome | `execution_service.claim_intent`, `claim_next_intent`, `heartbeat`, `mark_dispatching`, `record_execution_outcome` | ✓ row-locked / SKIP LOCKED + AuditEvent same tx; stale fencing rejected | G4 |
| T10 | Execution recovery (lease expiry) | `execution_service.recover_expired_intents` | ✓ row-locked transitions; never auto-redispatches dispatching | G4 |
| T11 | Reconciliation / reaper | `reconcile_execution`, `reaper_release_idle_reservations` | ✓ approver authority + audit evidence; reaper never releases uncertain | G4 |

## 5. Control coverage by path after G4

- **Budget**: A1/A2 continuation/A3/A4/A4b-adjacent/A7/A12/C1/C2/C4/C5 and
  adapter-contained paths (R1–R5) require a reservation (A12 has explicit 0 ceiling).
  Recovery (executed/verified → settle; failed_confirmed → release; uncertain → retained)
  is driven by `ExecutionIntent` state. **Ungoverned:** A9 assistant/ask; A10 not a dispatch.
- **Approval binding**: gate-bound steps require a valid `ActionAuthorization` consumed
  atomically at dispatch; `Mission.approval_policy` enforced. Direct agent run (A7/C5)
  and direct webmcp (A12) use policy-authorized authorizations (audited as non-human)
  and can be blocked via `governance.direct_execution_policy=blocked`.
- **Durable execution**: every authorized/outbox-backed dispatch (A1/A2/A3/A4/C1/C2/
  A7/A12/R1–R5) has an `ExecutionIntent` with claim/lease/fencing/outcome/attempts;
  crash recovery and reconciliation per G4.
- **RBAC**: approver roles on approve/revoke/reconcile + rerun; other routes unchanged.
- **Idempotency**: mission run (G1), budget reservations (G2 key+hash), approval
  idempotency bound to actor+operation+payload digest (G3); provider idempotency key
  per intent (G4, preserved on authorized retry).
- **Remaining gaps / excluded**: tamper-evident audit (not implemented, documented);
  non-gated synchronous mission/workflow crash auto-resume; real-provider idempotency
  verification; assistant/ask path; capability-matched agent resolution not in digest.
