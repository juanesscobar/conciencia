# EVIDENCE — read-only probing log (2026-12-25)

All production probes were read-only SELECT statements. No production row was written.

## Production (mc-server → docker exec mission-control-db-1 psql, Postgres 15)

- `select count(*) from missions` → 0
- `select count(*), sum(cost_usd) from cost_records` → 8, 0.012293
- cost rows: 4 × `deepseek/deepseek-v4-flash` @ 2026-08-22, 4 × `deepseek/deepseek-flash` @ 2026-09-15
- `mission_runs=0, workflow_runs=0, workflows=0, context_packs=0, evidence=0, audit_events=0,
  policies=0, budget_reservations=0, decisions=0, signals=0, harnesses=0, connections=0`
- `tasks=20, agent_executions=9, leads=2422, tracking_events=443, commercial_opportunities=11,
  projects=6, users=2, agents=11`
- `alembic_version` relation absent
- prod backups: `mc-backup-20260820.dump`, `mc-data-20260820.sql`, `mc-schema-prod.sql` (all 2026-08-20)
- `pg_restore -l mc-backup-20260820.dump` TABLE DATA list: no `missions`, no `cost_records`
- prod git HEAD: `1f4ebf8`; local branch tip: `23bfbe7`
- backend images rebuilt 2026-12-23; backend env DB `postgresql://missioncontrol:***@db:5432/missioncontrol`

## Local (read-only)

- `backend/missioncontrol.db`: missions 27 (completed 12, waiting_approval 4, draft 4, running 3,
  planned 2, blocked 1, failed 1); cost_records 143 = 0.994238; mission_runs 12; workflow_runs 17;
  context_packs 5; evidence 10; tracking_events 470; leads 1632; commercial_opportunities 11;
  budget_reservations 0; policies 2
- `backend/demo-ai-lounge.db`: missions 10; cost_records 94 = 4.3096; budget_reservations 7; policies 7
- `cost_records` schema: `id, timestamp, provider, model, prompt_tokens, completion_tokens,
  total_tokens, cost_usd, meta` — no `mission_id` / `project_id`

## Code references

- `backend/app/routers/costs.py` (`/api/v1/costs/summary` reads `cost_records`)
- `backend/app/routers/missions.py`, `services/mission_service.py`
- `backend/app/services/budget_service.py` (process-local RLock; documented non-distributed)
- `backend/app/services/approval_service.py` (`pending_gates`, `approve_gate`)
- `backend/app/services/workflow_engine.py` (approval gate → `waiting_approval` in step_results JSON)
- `backend/app/adapters/openclaw.py` (`openclaw run --agent`, 600s timeout, no telemetry)
- `backend/app/routers/economics.py`, `services/economics_service.py`
- `backend/app/routers/action_center.py`, `routers/tracking.py`, `routers/audit.py`, `routers/traces.py`
- `backend/app/modules/cia/{router,service}.py`, `modules/leadhunter/`
- `frontend/src/pages/Overview.tsx`
