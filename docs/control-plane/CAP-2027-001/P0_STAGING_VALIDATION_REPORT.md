# P0 STAGING VALIDATION REPORT

Mission CP-002 / CAP-2027-001 · P0 approved for **local + isolated staging only** · Date: 2026-12-25

Execution mode: local isolated PostgreSQL 17.4 on `127.0.0.1:55432` (trust auth, temp data dir
`workspace/tmp/cp002-staging/pgdata`), restored from a read-only production dump.
**Production was not written, migrated or deployed.** Verified after the work: prod
`missions=0`, `cost_records=8`, `sum(cost_usd)=0.012293`, no `alembic_version`.

## 1. Isolated staging environment

| Step | Evidence |
|---|---|
| Prod dump (read-only, `pg_dump -Fc`) | `mc-prod-baseline-20261225.dump` · 486 612 bytes · sha256 `45f06f5bf300181b511beae25d6edba1984417fcf7d0972ed14280320e6733ee` |
| Restore into `mc_staging_cp002` | `pg_restore --no-owner --no-privileges` OK |
| Restore verification vs prod | missions 0, cost_records 8 / 0.012293, leads 2422 — identical to prod read-only queries |
| Local staging PostgreSQL | `postgres 17.4` on `127.0.0.1:55432`, database `mc_staging_cp002` |

**Restorable backup evidence:** the backup produced from production was restored into an isolated
database and its counts/sums matched the production read-only values (above). No production rows
were modified during dump.

## 2. Schema comparison (SQLite dev vs PostgreSQL deployed vs models)

`scripts/cp002_schema_compare.py` compares a live DB against SQLAlchemy metadata.

- Tables: 41 in DB, 41 in models → `missing_tables: []`, `extra_tables: []`.
- Columns: no missing/extra columns in any table.
- Documented drift (pre-existing, not introduced by P0):
  - `leads`: 5 model indexes absent in deployed DB (`ix_leads_job_id`, `ix_leads_normalized_domain`,
    `ix_leads_normalized_name`, `ix_leads_normalized_phone`, `ix_leads_region`).
  - `task_dependencies`: extra unique constraint `uq_task_dep` in deployed DB.
  - `agents.provider` / `agents.runtime`: model NOT NULL, deployed nullable.
  - Type representation differences `Uuid↔uuid`, `datetime↔timestamp`, `float↔double precision`
    (expected SQLite→Postgres mapping in the models).
- Full JSON: `P0_EVIDENCE/schema-diff-prod.json`.

## 3. Alembic baseline investigation and validation

Findings:
- Production Postgres has **no `alembic_version` table** → migrations were never tracked there.
- Before P0 the revision graph had **two heads**: `b8c9d0e1f2a3` and `c3d4e5f6a7b9`.
- Replaying from `<base>` fails at `99662dfb6315_initial.py`: `DuplicateObject: type "agentstatus" already exists`
  (enum created explicitly and again by the table column). The from-base chain is not replayable as-is.

Changes (code, additive):
- `cp002_merge_heads.py` — revision `cp002merge01` merging both heads (no DDL).
- `cp002_baseline.py` — revision `cp002baseline` no-op marker representing the verified deployed
  schema (stamp only after the schema comparison above).
- `cp002_economics_cost_attribution.py` — revision `cp002econ01` (see §4).

Validated in isolated staging:
1. `alembic current` → empty (no tracking).
2. `alembic stamp cp002baseline` (after schema comparison evidence).
3. `alembic upgrade head` → `alembic_version.version_num = cp002econ01`; 10 new columns present;
   rows preserved (8 → 8, sum 0.012293).
4. `alembic downgrade -1` → new column `mission_id` gone (0 of 10), version back to
   `cp002baseline`; 8 rows / 0.012293 intact.
5. `alembic upgrade head` again → columns restored, version `cp002econ01`.

## 4. Economics foundation (additive, no invented attribution)

New nullable columns on `cost_records` (migration `cp002econ01`):
`mission_id` (FK missions, nullable), `project_id` (FK projects, nullable), `source`,
`environment`, `provenance`, `billing_period`, `cost_kind`, `reconciliation_status`,
`dedupe_hash` (indexed), `import_batch` (indexed).

- No existing row was attributed, estimated or reconciled retroactively: all new fields stay NULL
  for rows without evidence.
- Helper `backend/app/services/cost_attribution.py`: deterministic `compute_dedupe_hash`,
  `backfill_dedupe_hash`, `duplicate_groups`, `unallocated_summary`.
- Unit tests `backend/tests/test_cp002_economics.py` → **4 passed**.
- Staging backfill of `dedupe_hash` on the 8 pre-existing prod rows: 8 examined / 8 updated;
  duplicate groups: **0**.

## 5. SQLite → staging import (idempotent workflow)

Script: `scripts/cp002_staging_import.py` (refuses non-staging DB names; `--apply` required).
Classification: mission name regex `test|e2e|demo|prueba|scratch|smoke|debug` or test requester →
`test_or_synthetic`; everything else `historical`. Demo DB `demo-ai-lounge.db` is excluded entirely.

| Metric | Before | After |
|---|---|---|
| missions | 0 | 25 |
| mission_runs | 0 | 10 |
| workflow_runs | 0 | 17 |
| cost_records | 8 | 151 |
| cost total USD | 0.012293 | 1.006531 |
| cost records unallocated (no mission/project) | 8 | 151 |

Classification & exclusions:
- Missions: 25 historical imported, 3 test/synthetic excluded (2× "Test mission CLI", 1× "Mision WebMCP E2E").
- Cost records: 143 dev rows imported with `provenance=imported`, `environment=local`,
  `cost_kind=actual`, `reconciliation_status=unreconciled`, `billing_period=YYYY-MM`,
  `dedupe_hash`; **94 demo-seed rows excluded**.
- Duplicates: 0 dedupe groups among source cost rows.
- Unresolved relationships (reported, set to NULL — not invented):
  - 9 missions referenced project `797e172d64c440baa4443e5d3c0498db` (local "Conciencia") that does
    not exist in the deployed DB;
  - 9 missions referenced requester `1ea0507d995a4d6fa655040fe09b8214` not present in staging;
  - 2 mission_runs belong to excluded test missions (skipped).
- Idempotency proof: re-running `--apply` → inserted `{missions:0, mission_runs:0, workflow_runs:0, cost_records:0}`,
  skipped_existing `{25, 12, 17, 143}`.

JSON: `P0_EVIDENCE/import-apply-1.json`, `import-apply-2.json`, `dedupe-check.json`.

## 6. API / CLI validation against staging

- `scripts/cp002_api_regression.py` → **6/6 checks OK**: `/health`; missions list 25 == DB 25;
  mission detail; costs summary records 151 / 1.006531 == DB; economics missions_count 25 == DB;
  new cost fields exposed by `/api/v1/costs/records`.
- CLI: `cli.py mission list --limit 100 --json` against staging → 25 missions (matches API/DB).
- Regression tests: `tests/test_cp002_economics.py tests/test_missions.py tests/test_economics.py`
  → **16 passed**.

## 7. Unresolved issues / decisions needed

1. From-`<base>` migration replay is still broken (duplicate enum at `99662dfb6315`); baseline
   approach unblocks stamped DBs, but a fix/squash can be a separate approved change.
2. Pre-existing schema drift (missing `leads` indexes, `task_dependencies` extra constraint,
   nullable `agents.provider/runtime`) is not corrected by P0.
3. Historical missions reference project/requester UUIDs absent from prod; they were imported with
   NULL FK plus original ids recorded in `outcome._import`. Mapping/importing projects/users needs a
   product decision.
4. All 151 cost rows remain unallocated (0% attribution coverage) — by design, no evidence exists.
5. `context_packs`/`evidence`/`tasks`/`agents` were not part of this staging import pass.

## 8. Proposed production rollout sequence (for explicit approval, not executed)

1. Fresh verified production backup (`pg_dump -Fc` + sha256) and restore drill to a separate DB.
2. Freeze writes window; run read-only schema comparison again on prod.
3. `alembic stamp cp002baseline` on prod (after step 2 evidence) → `alembic upgrade head`.
4. Verify: columns present, row counts/sums unchanged, no attribution changed.
5. Optionally run the idempotent import dry-run, review classification, then `--apply` with owner sign-off.
6. API/CLI smoke checks and dashboard coverage check.
7. Unfreeze.

## 9. Rollback plan

- Migration: `alembic downgrade cp002baseline` drops the 10 columns + indexes/FKs (verified on staging);
  or restore the pre-migration `pg_dump` (verified restorable).
- Import: rows carry `import_batch='cp002-p0-20261225'` and imported missions carry
  `outcome._import.batch`; rollback = delete by batch after a fresh backup (staging-tested logic,
  not executed in prod).

## 10. Reproducibility scripts (committed)

- `scripts/cp002_schema_compare.py`
- `scripts/cp002_staging_import.py`
- `scripts/cp002_api_regression.py`
- `backend/alembic/versions/cp002_*.py`
- `backend/app/services/cost_attribution.py`, `backend/tests/test_cp002_economics.py`
