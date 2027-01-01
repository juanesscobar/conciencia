# Test Evidence — Intelligent Workspace P0

Worktree `tmp/iw-p0`, branch `feat/intelligent-workspace-p0` (base `86a11f5`), Windows 11 x64, Python 3.11.3 (`.venv311`).

## 1. Full regression suite

```
cd backend && python -m pytest tests -q --no-header -p no:cacheprovider
-> 524 passed, 4 skipped, 24 warnings in 171.40s
```

- Baseline on the same base commit (`86a11f5`): 508 passed, 4 skipped, 0 failed.
- Delta: **+16 tests** (`tests/test_workspace_p0.py`), 0 failures, 0 regressions.
- The 4 skipped are the PostgreSQL-only governance suites (`GOV_TEST_DATABASE_URL` not set).
- One intermediate regression was detected and fixed during development: moving actor validation ahead of the
  multi-gate listing broke `test_cli.py::TestTerminalV1::test_approve_multiple_pending_steps_is_actionable`;
  final ordering: multi-gate actionable message preserved, identity validated before the interactive prompt.

## 2. New tests (`backend/tests/test_workspace_p0.py` — 16 passed)

| Group | Test |
|---|---|
| Registry | `test_add_root_registers_project_and_is_idempotent` (idempotent add; 1 Project row) |
| Registry | `test_add_root_refuses_home_and_missing_paths` (home, drive/filesystem root, nonexistent dir) |
| Scan | `test_scan_indexes_files_and_skips_excluded_and_secrets` (4 indexed; `.env`/`server.pem` skipped; `node_modules` + `.git` excluded; categories/language/hash/excerpt) |
| Scan | `test_scan_respects_max_files_limit` (`truncated: true`) |
| Scan | `test_scan_is_idempotent` (no duplicated artifacts) |
| Inventory | `test_project_inventory_aggregates` (totals, by_category, by_language) |
| Search | `test_search_finds_content_and_path` (content + filename) |
| Search | `test_search_is_safe_with_quotes_and_operators` (quotes, `AND`, `; DROP TABLE`, `OR OR` → no crash, data intact) |
| Search | `test_revoked_root_is_not_searchable` (revoke purges index → 0 results) |
| Doctor | `test_doctor_states_and_summary_sections` (index `not_initialized` before scan → `ready` after; metadata/stack/git/project; READY; summary `observed/inferred/unavailable/sources`) |
| Doctor | `test_workspace_doctor_without_roots_is_not_initialized` (next step present) |
| CLI | `test_cli_workspace_add_scan_search_flow` |
| CLI | `test_cli_init_registers_project_so_project_list_is_not_empty` (I03 fix) |
| CLI | `test_approve_validates_actor_before_prompting` (I03 fix: `--actor` error, no `Approve?` prompt) |
| Summary | `test_summarize_work_does_not_report_completed_missions_as_pending` (I03 fix; dedupe; `coverage_scope`) |
| Deliverable | `test_demo_persists_verifiable_deliverable_and_outcome` (sha256 digest, `external_id`, `evidence_ids`) |

## 3. Manual functional run (local profile, isolated `CONCIENCIA_HOME`)

```
conciencia setup --local            -> Schema 42 tablas (adds workspace_roots, workspace_artifacts)
conciencia workspace add "<sample with spaces>" --json
                                    -> id, label "mi proyecto", project "mi proyecto" (created)
conciencia workspace scan --json    -> files 4, bytes 178, dirs 2, skipped_secret 1 (.env), skipped_excluded 1 (node_modules)
conciencia workspace search "workspace search" --json
                                    -> backend fts5, count 1, src/app.py (code/python), snippet
conciencia workspace doctor --json  -> state DEGRADED (metadata missing) → checks path/git/stack/index/project ready
conciencia workspace summary --json -> observed {roots, missions, deliverables, signals, evidence, counts}, inferred 1, unavailable 0, sources 3
conciencia init "<dir>" --json      -> workspace_root.id + project "proyecto init"
conciencia project list --json      -> includes "proyecto init"   (was empty before P0)
conciencia demo --json              -> ok true, deliverable "Demo report - ..." digest sha256:2480fb267c700…
```

## 4. What is not covered by automated tests (explicit)

- PostgreSQL behaviour of the two new tables (no migration in this commit; SQLite profile only).
- Very large corpora (>20k files): limits are unit-tested with `max_files`, not with a 20k corpus.
- Windows-specific path edge cases beyond spaces + unicode (covered indirectly by earlier v0.6.1 tests).
- MCP: no server implemented in P0 (design only).
