# P0-A PRODUCTION ROLLOUT REPORT (schema migration only)

Mission CP-002 / CAP-2027-001 · Date: 2026-12-25 (UTC) · Status: completed, awaiting next gate

Authorized scope: production schema rollout P0-A only. No application deploy, no historical import,
no external writes, no paid resource, no schema-drift fixes, no migration-history replay.

## Preflight (all passed before touching production)

| Check | Result |
|---|---|
| Pinned migration source | commit `8b235c8ad376d4b4f2f20dafc0583c4b9f71c7c6`; `git diff` empty for all cp002 migration/model/script files |
| Deployed application | repo HEAD `1f4ebf8`, backend image `sha256:29913824…` created 2026-12-23T20:20:32Z, DB `postgresql://missioncontrol:***@db:5432/missioncontrol` |
| Compatibility | deployed `CostRecord` model has 9 fields; migration is additive nullable columns + FKs + indexes only; app code unchanged; entrypoint does not run alembic → old app runs unchanged (verified post-migration) |
| Schema drift vs staging baseline | fresh `pg_dump --schema-only` + restored fingerprint identical to baseline: 445 columns / 82 indexes / 71 constraints; fresh restore counts identical |
| Fresh backup | `mc-pre-p0a-20261225-2128.dump` · 486 612 bytes · sha256 `163e20bcb18e750f69836b4dfa0b7b33208dab90fa8149759369b941dfc089fc` · copied to `/opt/mission-control/backups/cp002-p0a-pre-20261225-2128.dump` |
| Restore verification | restored into separate local DB `mc_prod_verify_p0a`; counts identical to prod (missions 0, cost 8 / 0.012293, leads 2422, tracking 443, tasks 20, agent_executions 9, commercial 11, projects 6, users 2, agents 11) |
| Maintenance window / freeze | window `2026-12-25T21:28:48Z → 21:30:57Z` (129 s); `docker compose stop backend` (container exited 0) to freeze writes |

## Migration (performed inside the window)

1. Confirmed `alembic_version` absent and deployed schema verified (above).
2. Stamped `cp002baseline` (SQL generated offline from pinned commit; `alembic_version` created with one row).
3. Upgraded specifically `cp002baseline → cp002econ01` (not an unpinned head): 10 `ALTER TABLE ADD COLUMN`,
   2 FK constraints, 5 indexes; all nullable; `UPDATE alembic_version SET version_num='cp002econ01'`.
4. No unrelated drift corrected; no replay attempted.

Result: `alembic_version = cp002econ01`, `cost_records` columns 9 → 19, new columns all NULL,
FKs validated (2), orphans 0.

## Verification (before vs after, same values)

- counts unchanged: missions 0, mission_runs 0, workflow_runs 0, cost_records 8, leads 2422,
  tracking_events 443, tasks 20, agent_executions 9, commercial_opportunities 11, projects 6,
  users 2, agents 11, context_packs 0, evidence 0, audit_events 0, policies 0, budget_reservations 0.
- monetary totals unchanged: `sum(cost_usd) = 0.012293`.
- schema 445→456 columns (+10 new + alembic_version column), 82→88 indexes, 71→74 constraints.
- API regression in prod backend container: **9/9 OK** (health, missions 0, costs summary 8/0.012293,
  costs records 5, economics 0, agents 11, workflows/runs/pending 0, context-packs 0, audit 0).
- CLI in prod container: `mission list --json` → `[]`; `status` → 0 missions, 11 agents, 2422 leads.
- Dashboard via nginx: `https://app.conciencia.software/` 200 (466 B index), JS asset 200,
  unauthenticated API 403 (auth intact).
- Backend logs: no errors/tracebacks after restart (`docker compose start backend`; health 200 internal and
  via `mc.46.62.196.151.sslip.io/health`).
- Application compatibility: old app (1f4ebf8) works against migrated schema; no new app fields deployed.

## Telemetry (CP-002)

- execution: preflight + backup + restore verification + migration + verification in a single supervised
  session on 2026-12-25; maintenance window 129 s; downtime caused by the freeze only.
- tasks completed: preflight 5/5; migration; verification 9/9; evidence recorded.
- tests: prod API 9/9; CLI checks; staging tests previously 16.
- resource consumption: $0 external incremental; no paid resources; local temp PostgreSQL used only for
  backup restore verification (stopped after).
- token usage: not available from runtime; model `deepseek/deepseek-v4-flash`.

## Unresolved / not done (by scope)

- historical import NOT applied (P0-B preview only, see `P0B_IMPORT_PREVIEW.md`).
- pre-existing schema drift untouched.
- from-base migration replay still broken (documented, not in scope).

## Rollback (if needed)

- Migration rollback: generate reverse SQL for `cp002econ01 → cp002baseline` from pinned commit and apply
  (drops the 5 indexes, 2 FKs, 10 columns; verified on staging in P0) OR restore
  `cp002-p0a-pre-20261225-2128.dump` (restore verified). No automatic restore/delete performed.
