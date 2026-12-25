# DATA INTEGRITY AND RECOVERY PLAN

Mission CP-002 / CAP-2027-001 · Mode: read-only audit + plan · Date: 2026-12-25

This plan is **not executed**. Every action below requires explicit approval
(`approval_policy.deployment = requires_approval`) before touching production.

## 1. Evidence summary

| Fact | Value | Source |
|---|---|---|
| Prod Postgres missions | 0 | `mission-control-db-1` |
| Prod Postgres cost_records | 8 / USD 0.012293 | idem |
| Dev SQLite missions | 27 | `backend/missioncontrol.db` |
| Dev SQLite cost_records | 143 / USD 0.994238 | idem |
| Demo seed DB missions | 10 / cost USD 4.3096 | `backend/demo-ai-lounge.db` |
| Prod mission_runs / workflow_runs | 0 / 0 | idem |
| Prod context_packs / evidence / policies / budget_reservations | 0 each | idem |
| Prod backup set | 3 files, all 2026-08-20 | `/opt/mission-control/backups` |
| Prod alembic_version | table absent | idem |
| SQLite backups | 12+ dated copies | `backend/missioncontrol.db.bak-*` |

Root cause: **environment divergence**, not corruption. Mission/cost history was created against
local SQLite; Postgres never received it. The Aug-20 prod dump has no `missions`/`cost_records`
table data, proving mission history never existed there.

## 2. Integrity classification

- **Verifiable real data:** dev SQLite rows (27 missions, 143 costs, 12 runs, 17 workflow_runs,
  470 tracking_events, 1632 leads). Not yet verified against external provider invoices.
- **Derived/seed data:** `demo-ai-lounge.db` (94 costs, $4.31, 7 budget reservations) is a launch
  demonstration seed — must never be promoted to production as real history.
- **Unknown:** prod token usage per mission, provider request IDs, invoice linkage,
  approval turnaround, true production spend outside `cost_records`.
- **Real zero:** prod missions/runs/approvals — empty tables, not missing data.

## 3. Recovery principles

1. **Additive only.** No `DELETE`, no column drop, no `UPDATE` of existing prod rows during Phase 0/1.
2. **Preserve evidence.** Every DB write path requires a timestamped backup first
   (`pg_dump` for Postgres; file copy for SQLite).
3. **No silent backfill.** Historical rows can only be imported with a verified mapping and an
   idempotent natural key; anything uncertain is recorded as `UNVERIFIED`, not invented.
4. **No mixing environments.** Demo seed rows must be tagged (`meta.source=demo_seed`) and never
   imported into prod.
5. **Traceable writes.** All migrations go through Alembic and are reviewed; ad-hoc SQL is a
   last resort with an evidence record.

## 4. Proposed steps (awaiting approval)

| Step | Action | Risk | Rollback |
|---|---|---|---|
| R1 | Full prod Postgres backup (`pg_dump -Fc`) + store sha256 | none (read) | n/a |
| R2 | Add a **staging** database restored from prod to dry-run all data steps | none (staging) | drop staging |
| R3 | Introduce a provenance field (`meta.source`) on `cost_records` and a nullable `mission_id` FK (additive migration) | low | alembic downgrade drops only new column |
| R4 | Export dev SQLite history into a reconciliation report (JSON) with per-row natural key (`uuid`/timestamp) and confidence; do NOT insert yet | none | delete report |
| R5 | Decide with owner which historical missions/costs are legitimately attributable to production. Import only approved rows with idempotent upsert on UUID. | medium | delete inserted rows by import batch id |
| R6 | Tag and quarantine `demo-ai-lounge.db` as non-prod; ensure no script imports it | low | n/a |
| R7 | Add scheduled prod backup (daily `pg_dump`, 14-day retention) + restore drill | low | disable cron |
| R8 | Add `alembic` baseline stamping to prod so schema changes are trackable | low | re-drop version table if needed |

## 5. Data quality rules

- Distinct fields: actual charge / estimate / budget / reserved / balance / credit / invoice / reconciled.
- Every cost row must carry: source, timestamp, billing period, currency, sync status, coverage.
- Never double count: if importing aggregated invoice totals, they enter a separate table
  (`external_costs` candidate), not `cost_records` which is LLM-call granular.
- `0` vs `UNKNOWN`: API responses must return `null` + `coverage: UNKNOWN` when a source was not queried,
  not `0`.

## 6. Acceptance criteria

- Prod backup exists with checksum and successful restore test in staging.
- Reconciliation report produced listing every candidate historical row with classification.
- No production row inserted without an explicit owner approval record.
- Dashboard distinguishes "sin datos" from "0".

## 7. Rollback strategy

Every DB change ships as an Alembic forward/downgrade pair. Data imports carry a batch id stored in
`meta.import_batch`; rollback = `DELETE ... WHERE meta->>'import_batch' = '<id>'` after a fresh backup.
