# Implementation Report — Intelligent Workspace P0 (branch `feat/intelligent-workspace-p0`)

Base: `86a11f5` (`release/v0.6.1-developer-experience`) · Worktree `tmp/iw-p0` · Local commits only (no push, no merge).

## Scope delivered (P0 only)

| P0 requirement | Implementation |
|---|---|
| 1. Workspace registry + isolation per project | `app/models/workspace.py` (`workspace_roots`, `workspace_artifacts`); `app/services/workspace_registry.py`: `add_root`, `list_roots`, `find_root`, `revoke_root` |
| 2. Discovery of authorized folders, repos, stacks, runtimes | `add_root()` canonicalizes + refuses home/drive/system roots; `scan_root()` walks only that root; `detect_stack()` (marker files), `git_facts()` (branch/head/dirty, read-only git with timeout); runtimes stay on `capability_readiness` |
| 3. Inventory of files, modules, resources | `workspace_artifacts` (rel_path, size, mtime, sha256 ≤1 MiB, language, category, bounded excerpt); `project_inventory()` aggregates counts/bytes by category, language, top dirs |
| 4. Local lexical + metadata search | `search()` — SQLite FTS5 (`unicode61`, token-quoted, bound params) with `LIKE` fallback; filters: root, project, category; results include path/URI, category, language, size, mtime, sha256, snippet, source |
| 5. Deterministic categorization | `_classify()` extension + filename rules → `code/docs/config/test/data/other` and language |
| 6. Project diagnosis | `workspace_doctor()` — per root: path, readable, git, metadata, stack, index, project → READY / DEGRADED / BLOCKED / NOT_INITIALIZED |
| 7. Summaries with real sources | `workspace_summary()` → `observed` / `inferred` / `unavailable` / `sources[]`; `work_service.summarize_work` fixed (see below) |
| 8. Consistency: init / project list / summary / outcome / evidence | `init` registers the workspace root + Project; `summarize_work` ignores terminal missions for pending work, dedupes, adds `coverage_scope`; `approve` validates the approver BEFORE the interactive prompt; `demo` persists outcome + deliverable |
| 9. Verifiable mission deliverables | `demo` writes `Mission.outcome` (canonical JSON incl. `digest: sha256:…`) and a `Deliverable` (type report, status final, `external_id` = digest prefix) linked in `Mission.evidence_ids` |
| 10. CLI + install without registration/API keys | New `conciencia workspace add/list/remove/scan/search/doctor/summary`; everything runs on the local SQLite profile (`setup --local`), no API keys, no account |

## Files added

| File | Purpose |
|---|---|
| `backend/app/models/workspace.py` | `WorkspaceRoot`, `WorkspaceArtifact` (additive tables) |
| `backend/app/services/workspace_registry.py` | registry, safe scan, inventory, FTS5/LIKE search, doctor, summary |
| `backend/tests/test_workspace_p0.py` | 16 tests (see `TEST_EVIDENCE.md`) |
| `docs/workspace/*` | this evidence pack |

## Files modified

| File | Change |
|---|---|
| `backend/app/models/__init__.py` | imports the new models (registered in `Base.metadata`) |
| `backend/cli.py` | `workspace` sub-app (7 commands); `init` registers root+project; `demo` persists outcome+deliverable; `approve` actor-before-prompt ordering |
| `backend/app/services/work_service.py` | pending excludes completed/cancelled missions; lists deduplicated; `coverage_scope` in the summary |

## Behavior details worth knowing

- **Roots**: `workspace add <path> [--label X] [--kind project|folder]`. Refuses home dir, drive/filesystem root, `$HOME.parent`, `%SystemRoot%`, `Program Files`, `/etc`, `/usr`, `/var`, `/bin`. Adding the same canonical path twice returns `existing: true` (idempotent).
- **Scan**: iterative `os.scandir` walk; skips symlinks, dot-directories, `node_modules`, `.git`, venvs, caches, `dist/build/.next`, `target/.gradle/.terraform`; skips secret-like files (`.env*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `*.db`, `*.sqlite*`, `*.bak`, `*.log`, `.tracking_sync_token`); limits `max_files=20000`, `max_bytes=50MB`, excerpt ≤1200 chars from at most 256 KiB per file; never runs project code.
- **Search**: `conciencia workspace search "<text>" [--project X] [--root REF] [--limit N] [--json]`. Only ACTIVE roots. FTS5 `MATCH` with quoted tokens; `LIKE` fallback on any error (e.g. FTS5 not compiled). Query is never interpolated into SQL.
- **Revoke**: `workspace remove <ref>` sets `active=false`, deletes the root's artifacts and FTS rows → search returns nothing for it.
- **Summary** (`workspace summary`): `observed` (roots with git facts, artifact counts, stacks; missions counts + pending + recent; deliverables/signals/evidence), `inferred` (e.g. stack from marker files), `unavailable` (e.g. "git facts unavailable (not a git repository)", "artifact index empty (run scan)"), `sources` (`filesystem`, `git`, `database`).

## Design / ADR summary

`docs/workspace/ADRs.md` (ADR-0001 roots & isolation, ADR-0002 derived index + FTS5, ADR-0003 summary epistemics, ADR-0004 deliverables + MCP read-only contract (P1 design), ADR-0005 additive schema).

## Governance and G1–G4

No governance code, contract or table was modified. No new execution path was added: workspace commands are read-only
with respect to project files (writes only to the local Conciencia DB index/registry). Missions/demo still go through
`approval_service.approve_gate` with approver RBAC; the `approve` change strictly tightens the flow (identity
validated before the confirmation prompt).

## Explicitly NOT done (by design / scope limits)

- No MCP server (P1), no LLM synthesis (P1), no connectors (P2), no portable manifest export/import (P4).
- No Alembic revision for the two new tables (SQLite local profile uses `create_all`; PostgreSQL deployments need an
  additive migration before enabling the feature — ADR-0005).
- No remote push, merge, publication or deploy.

## Rollback

All changes are additive on the isolated branch. Rollback = discard the branch (or revert its commits). Tables
`workspace_roots`/`workspace_artifacts` are derived/new and can be dropped without affecting existing data.
