# P0-B HISTORICAL RECOVERY — READ-ONLY IMPORT PREVIEW (NOT APPLIED)

Mission CP-002 / CAP-2027-001 · Date: 2026-12-25 · Status: PREVIEW ONLY — no production import performed

Source: `backend/missioncontrol.db` (local SQLite dev DB). Demo seed `backend/demo-ai-lounge.db`
is excluded. Target: production `missioncontrol` PostgreSQL (after P0-A migration `cp002econ01`).

## 1. Missions and classifications (27 source rows)

| Classification | Count | Detail |
|---|---|---|
| historical → import candidate | 25 | real missions (CP-001 family, MARKET-*, CONCIENCIA-*, WALLETS-*, FIN-*, COMMERCIAL-*, CIA-*, research missions, etc.) |
| test / synthetic → excluded | 3 | "Test mission CLI" ×2, "Mision WebMCP E2E" |
| historical with project/requester link | 9 | reference local project `797e172d…` and local user `1ea0507d…` (see mappings) |
| historical without project/requester | 19 | NULL in source; import as NULL |

Target impact if approved: missions `0 → 25`.

## 2. Project mapping proposal (requires owner decision)

Only one local project is referenced by historical missions; it does not exist in production.

| Local project (source) | Missions | Proposed production target | Confidence | Status |
|---|---|---|---|---|
| `797e172d64c440baa4443e5d3c0498db` "Conciencia" | 9 | `03dcf126423e482496b73d81acfd2d31` "Conciencia Software" | name similarity only | **needs approval** |

Other local projects (OpenAgent, Mission Control, Legacy Dashboard, EduKit) are referenced by **0**
historical missions → no mapping proposed. If the mapping is not approved, the 9 missions import
with `project_id = NULL` and original id preserved in `outcome._import.original_project_id`.

## 3. Requester mapping proposal (requires owner decision)

| Local user (source) | Missions | Candidates in production | Confidence | Status |
|---|---|---|---|---|
| `1ea0507d995a4d6fa655040fe09b8214` username `admin`, role `ceo`, `redacted@example.invalid` | 9 | `e0b568506d8643438c6a4cbcfc061b0b` username `admin`, role `admin`, `redacted@example.invalid` / `6a05feba6b2249798c05501e066812d0` username `irontoto`, role `admin`, `redacted@example.invalid` | username-only match; identity differs | **needs approval** |

If not approved, the 9 missions import with `requester_id = NULL` and original id preserved.

## 4. Workspace ownership

- Workspace: `client.conciencia` / `project.conciencia-core` (workspace protocol contract mission.cp-002).
- Owner: Juan Andres Escobar; executor: OpenClaw; client: client.conciencia.
- Mission Control project attribution for CP-002 itself: prod project `Conciencia Software`? — CP-002
  was registered only in the local registry; its own production row is a separate decision (the
  preview lists the 25 historical missions; CP-002 itself was created in the local DB on 2026-12-25).

## 5. Excluded records

- 3 test/synthetic missions (names above) → not imported.
- 2 `mission_runs` belonging to excluded test missions → skipped.
- 94 cost rows from `demo-ai-lounge.db` (seed, USD 4.3096) → excluded entirely.
- Also excluded from P0-B scope: `context_packs`, `evidence`, `tasks`, `agents` (not analyzed/imported).

## 6. Cost provenance (143 source rows → import)

For each imported cost row: `provenance='imported'`, `environment='local'`, `cost_kind='actual'`,
`reconciliation_status='unreconciled'`, `source=provider`, `billing_period=YYYY-MM` (derived from
`timestamp`), `dedupe_hash` (sha256 of natural tuple), `import_batch='cp002-p0-20261225'`,
`mission_id=NULL`, `project_id=NULL`.
Status: 143 rows / **USD 0.994238**; 0 dedupe duplicate groups; 0 existing-id collisions.

## 7. Unallocated historical costs

143 / 143 imported cost rows (**USD 0.994238**, 0% attribution coverage) stay **unallocated** —
there is no evidence linking LLM calls to specific missions or projects. No association will be
invented. Production cost total would move `0.012293 → 1.006531`; unallocated `8 → 151` rows.

## 8. Import batch identity

- Batch: `cp002-p0-20261225` (constant `BATCH` in `scripts/cp002_staging_import.py`).
- Markers: `cost_records.import_batch = 'cp002-p0-20261225'`; missions carry
  `outcome._import = {batch, source: "sqlite:backend/missioncontrol.db", original_project_id, original_requester_id, imported_at}`.
- Idempotency: `ON CONFLICT (id) DO NOTHING`; second run expected: 0 inserted, all skipped_existing.

## 9. Dependency-aware rollback plan (if applied and later rolled back)

Order matters (FK `mission_runs.mission_id → missions.id`; `cost_records.mission_id/project_id → SET NULL`):

1. Fresh verified backup before rollback.
2. `DELETE FROM cost_records WHERE import_batch='cp002-p0-20261225';` (no dependents)
3. `DELETE FROM mission_runs WHERE mission_id IN (<imported mission ids>);` (children first)
4. `DELETE FROM workflow_runs WHERE id IN (<imported workflow_run ids>);` (no FK dependents)
5. `DELETE FROM missions WHERE outcome->'_import'->>'batch'='cp002-p0-20261225';` (last)
6. Verify counts/totals return to pre-import snapshot (missions 0, runs 0, workflow_runs 0,
   cost_records 8 / 0.012293).

Selection sets are captured in `P0B_EVIDENCE/import-preview.json` (imported ids per table).
No production delete/restore is authorized or executed by this preview.

## 10. Proposal status

**NOT APPLIED.** Awaiting explicit owner approval for the two mappings (project, requester) and the
import window. If mappings are declined, P0-B can still run with NULL FKs + preserved originals.
