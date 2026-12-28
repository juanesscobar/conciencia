# CONCIENCIA CONTROL PLANE — BASELINE AUDIT (Phase 0 + Phase 1)

Mission: CP-002 — Conciencia AI Control Plane: Operational Consolidation & Product Evolution
Logical reference: CAP-2027-001 · Mission UUID: `796933af-7e22-58d5-93d3-67ae5be8e354`
Context pack: `06e5f2f214af5572aa0e0d999e540c21`
Mode: READ_ONLY_AUDIT · Budget: NO_ADDITIONAL_SPEND_WITHOUT_APPROVAL · Date: 2026-12-25

No production record was created, deleted, migrated or seeded during this audit. All production
checks were read-only (`SELECT` via `docker exec mission-control-db-1 psql`).

---

## 1. Executive finding — why the dashboard shows 0 missions and USD 0.0123

The dashboard is **not** mis-computing. It reports what the **production PostgreSQL** actually
contains. The historical activity lives in a **different database** (the local SQLite dev DB).

| Source | Missions | cost_records | Sum USD | Mission runs | Workflow runs |
|---|---|---|---|---|---|
| **Prod Postgres** (`/opt/mission-control`, container `mission-control-db-1`) | **0** | **8** | **0.012293** | 0 | 0 |
| Local SQLite `backend/missioncontrol.db` (dev) | 27 | 143 | 0.994238 | 12 | 17 |
| Local SQLite `backend/demo-ai-lounge.db` (launch demo seed) | 10 | 94 | 4.3096 | 5 | 5 |

Evidence:
- Prod: `select count(*) from missions` → `0`; `select count(*), sum(cost_usd) from cost_records` → `8, 0.012293`.
- Prod cost rows are **all DeepSeek** and split 4 (2026-08-22) + 4 (2026-09-15): `deepseek-v4-flash` (4) and `deepseek-flash` (4). These are real rows from two smoke-test windows, not from mission execution.
- Local SQLite: 27 missions across statuses `completed=12, waiting_approval=4, draft=4, running=3, planned=2, blocked=1, failed=1`; cost records cover 2026-08 (39 rows, $0.5016) and 2026-09 (104 rows, $0.4926).
- Prod table counts: `mission_runs=0, workflow_runs=0, workflows=0, context_packs=0, evidence=0, audit_events=0, policies=0, budget_reservations=0, decisions=0, signals=0, harnesses=0, connections=0`. Prod has `tasks=20`, `agent_executions=9`, `commercial_opportunities=11`, `leads=2422`, `tracking_events=443`, `cost_records=8`.
- Prod backup `/opt/mission-control/backups/mc-backup-20260820.dump` (Aug 20) lists `TABLE DATA` for `tasks, workflow_runs, workflows, leads, ...` but **has no `missions`, `cost_records`, `mission_runs`, `context_packs` tables**. So there was never mission history in Postgres to lose.

**Root cause (evidence-backed):** environment divergence, not data corruption. Mission/cost history
was produced against the local SQLite dev database; the production deployment was never backfilled
and no sync job exists (`grep` for a SQLite→Postgres sync in backend: none). The prod UI therefore
correctly renders an empty registry plus the 8 legacy DeepSeek rows.

**Secondary finding:** prod is running commit `1f4ebf8` (v81) while the local branch
`stabilization/ai-lounge-v1.1` is at `23bfbe7` (launch stabilization). Prod git worktree also shows
an untracked `mission-control/` directory. Prod images were rebuilt 2026-12-23.

### What this is NOT
- It is not proof that data was lost: the empty Postgres schema predates mission creation, and the
  27-request local DB + its backups exist.
- It is not proof that costs are $0.0123 in reality: it is proof that only 8 cost rows were ever
  written to Postgres.

---

## 2. Repository / branch / deployment state (read-only)

- Repo: `juanesscobar/mission-control`. Branch audited: `stabilization/ai-lounge-v1.1` @ `23bfbe7`
  ("fix(v1.1): launch stabilization — approvals source of truth, mission UUID, CLI packaging/local
  mode, runtime adapter reporting, SQLite-safe fan-out").
- Untracked artifacts present in the working tree (must not be committed blindly): `artifacts/`,
  `scripts/ai_lounge/*`, `docs/arm-architecture.md`, `CONCIENCIA-Strategy-Review.md`, a dozen
  `missioncontrol.db.bak-*` files, `master-prompt-*.md`.
- Production: `/opt/mission-control` on `46.62.196.151`, containers `mission-control-backend-1`,
  `-frontend-1`, `-db-1` (postgres:15), `-redis-1`, `-nginx-1`. Backend image rebuilt 2026-12-23
  from `1f4ebf8`; DB URL `postgresql://missioncontrol:***@db:5432/missioncontrol`; no DB migrations
  tool table (`alembic_version` absent in prod).
- HTTPS front: nginx block `creative.conciencia.software` exists in the same nginx config; control
  plane public host configured via `CORS_ORIGINS`.
- Migration/backup posture: prod backups exist only from Aug 20 (`mc-backup-20260820.dump`,
  `mc-data-20260820.sql`, `mc-schema-prod.sql`). No scheduled production backup was found in
  `/opt/mission-control/backups`.

## 3. Schema observations relevant to the mission

- `cost_records` has **no mission_id and no project_id** (columns: id, timestamp, provider, model,
  prompt_tokens, completion_tokens, total_tokens, cost_usd, meta). Cost attribution to missions or
  projects is therefore impossible today without a new nullable FK or a join key in `meta`.
- `missions` has `budget`, `approval_policy`, `outcome`, `evidence_ids`, `context_pack_id`,
  `runtime`, `project_id`, `requester_id` (SQLite dev schema). No `code`/`external_id` column.
- `context_packs` stores `content` JSON. Context Pack rows are 5 in dev, 0 in prod.
- `budget_reservations` and `policies` exist in dev DB models but have 0 rows in dev and prod
  (7 rows each only in the `demo-ai-lounge.db` seed).

## 4. Cost / telemetry reality check

- Real zero vs missing: prod missions = real zero (empty table). Prod cost total = real value of 8
  rows. Local 143 price rows = real stored rows but **unverified against provider invoices**.
- No cost reconciliation job was found: `economics_service.platform_economics` aggregates
  `cost_records` and `mission_runs` only; `program`/ad/infra spend is not represented anywhere.
- `mission_runs` local = 12 rows, prod = 0. `agent_executions` = 9 in both (legacy E2E).
- No telemetry table carries provider request IDs, billing period, reconciliation status, or
  currency conversion. All monetary fields are USD floats.

## 5. Phase 1 — capability map (VERIFIED / PARTIAL / MISSING / UNVERIFIED)

| Capability | Status | Evidence |
|---|---|---|
| **Mission Control (missions CRUD, plan/run/approve)** | VERIFIED (dev) | `backend/app/routers/missions.py`, `services/mission_service.py`; 27 dev rows; prod 0 rows |
| **Missions API contract** | VERIFIED | `MissionResponse` UUID-typed fields; commit `23bfbe7` fixed hex UUID handling |
| **Approval Service (human gates)** | PARTIAL | `services/approval_service.py` (`pending_gates`, `approve_gate`) reads paused `WorkflowRun.step_results` where `status==waiting_approval`; approved via `mission_service.approve_mission_step` or `workflow_engine.approve_step`. Gate persistence is the `workflow_runs.step_results` JSON — no dedicated approvals table, no expiring approval tokens, no approver/actor column. Dev has 17 workflow_runs; prod 0. |
| **Budget Guard** | PARTIAL | `services/budget_service.py`: `authorize`/`commit`/`release`/`request_increase`, idempotency_key, `budget_reservations`. Explicit docstring limit: *"process-local lock plus DB transaction… not a distributed lock; multi-worker deployment needs a DB advisory lock or row-level lock."* No row-level `SELECT … FOR UPDATE`; concurrent enforcement across workers is **not guaranteed**. 0 reservations in dev/prod. |
| **Cost reconciliation (estimate vs actual)** | PARTIAL | `budget_service.commit()` returns `over_estimate` and a budget snapshot; `economics_service` aggregates `MissionRun.cost_usd`. But `CostRecord` rows are never linked to missions/reservations, and no provider-invoice reconciliation exists. |
| **Economics (platform/mission)** | PARTIAL | `routers/economics.py`, `services/economics_service.py`; windowed aggregates only; no infra, subscriptions, ads, currencies, coverage status |
| **Budget reservations (persisted)** | PARTIAL | Model + service exist; 0 rows in dev/prod; only present in `demo-ai-lounge.db` (7 seeded) |
| **Concurrent enforcement** | MISSING | Process-local `threading.RLock` only; no DB lock/advisory lock (documented gap in `budget_service.py` header) |
| **Idempotency** | PARTIAL | `budget_reservations.idempotency_key` unique-ish lookup; no request-level idempotency middleware for mission create/run |
| **Uncertain execution states** | MISSING | `MissionRun.status` is a plain string; no `uncertain`/`unknown_outcome` status nor reconciliation workflow found |
| **Crash recovery** | MISSING | No lease/heartbeat/reaper for `running` runs; no startup recovery job found |
| **Worker fencing** | MISSING | No fencing tokens / lease column / worker_id anywhere in `backend/app` |
| **Action Center** | VERIFIED (read-only) | `routers/action_center.py`: aggregates open tasks, new signals, paused workflow runs; no write actions |
| **Tracking Events** | VERIFIED | `routers/tracking.py` + `models/tracking_event.py`; dev 470 rows / prod 443; commit v64 mentions `UNIQUE event_id` dedupe, TEST exclusion, funnel |
| **Audit / Traces** | PARTIAL | `routers/audit.py`, `routers/traces.py`, `models/audit.py`; deployed `audit_events` = 0 in prod, 4 in dev |
| **LeadHunter** | VERIFIED | `modules/leadhunter` (31 backend files), leads 1632 dev / 2422 prod; `lead_hunt_runs`, `lead_events` tables |
| **CIA** | PARTIAL | `modules/cia/{router,service}.py` present; commercial_opportunities 11 in dev and prod; deeper CIA/ARM integration not verified |
| **ARM** | UNVERIFIED | Only `docs/arm-architecture.md` (design doc, untracked); no ARM code path found in `backend/app` |
| **Commercial Pipeline** | PARTIAL | `routers/commercial.py`, `commercial_opportunities`; 11 rows each env; no end-to-end deal-stage verification in this pass |
| **Client Hub** | UNVERIFIED | ADR-0012/0013 exist in conciencia-workspace; no `/clients` UI route or `client_hub` module found in this repo snapshot |
| **Wallets** | MISSING (in this repo) | 0 references in mission-control backend/frontend; separate product analysed in `audits/business-recovery-2026-12-14/deliverables/J_wallets_gap_analysis.md` |
| **Token Factory** | MISSING / UNVERIFIED | No code path in mission-control; only narrative references |
| **Conciencia Ads capabilities** | UNVERIFIED | `ads` appears in 36 backend files (mostly tracking/attribution strings); no verified Meta Ads spend ingestion found |
| **OpenClaw runtime adapter** | PARTIAL | `adapters/openclaw.py` shells out to `openclaw run --agent <role> <prompt>` with 600 s timeout. Returns `simulated=True` with a clear error when the CLI is absent. It does **not** persist an OpenClaw execution/thread ID, mission/execution linkage, or token/cost usage. |

### Verified safety primitives checklist (Phase 1 request)

| Primitive | Verdict |
|---|---|
| Budget reservations persisted | PARTIAL — table + service exist, unused in dev/prod |
| Concurrent enforcement | MISSING — process-local lock only (self-documented) |
| Cost reconciliation | PARTIAL — estimate/actual per reservation, no invoice/provider reconciliation, no mission link on CostRecord |
| Idempotency | PARTIAL — reservation idempotency key; no run/create idempotency |
| Uncertain execution states | MISSING |
| Crash recovery | MISSING |
| Worker fencing | MISSING |
| Approval persistence | PARTIAL — persisted inside `workflow_runs.step_results` JSON; no approval entity/audit trail |

## 6. OpenClaw ↔ Control Plane integration today

- `adapters/openclaw.py` invokes the CLI and captures stdout/stderr only.
- No mapping of: OpenClaw session/thread id, tool calls, model, tokens, cost, approvals.
- `agent_executions` (9 rows both envs) is a legacy E2E artifact; no live OpenClaw telemetry.
- This session itself ran on OpenClaw (`agent=main`, model `deepseek/deepseek-v4-flash`) without a
  mission execution record being written to prod — direct evidence of the integration gap.

## 7. Budget / telemetry honesty notes

- `actual_spent_usd` recorded as 0 because no paid resource was consumed for this audit.
- Telemetry unavailable (not zero): prod token/call counts per mission, provider request IDs,
  reconciliation status, approval turnaround timings, cost per mission. Recorded as UNKNOWN.
- Durations, token usage and cost of this audit session are not persisted to Mission Control
  (only this report is).

## 8. Acceptance criteria for this phase

- [x] Root cause of zero-missions/$0.0123 identified with evidence (prod vs dev DB divergence).
- [x] No mutation of production data (read-only queries only).
- [x] Reconciled values recorded and real zeros distinguished from missing data.
- [x] Capability inventory with evidence and status per capability.
- [ ] Approval for any remediation (Phase gate).
