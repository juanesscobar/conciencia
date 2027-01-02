# Workspace Manifest v2 — Spec (implemented)

`app/services/workspace_manifest.py` · `MANIFEST_VERSION = 2` · kind `conciencia.workspace.manifest`.

## Payload v2

| Section | Content | Import |
|---|---|---|
| `workspaces` | label, kind, path, active, exclude_globs, **uid**, **policy** | ✅ added if path exists (never policy from manifest: local-only) |
| `projects` | name, description, status, priority, category, github_repo, tech_stack | ✅ created if missing |
| `settings` | non-secret keys only (key-name filter) | ✅ created if absent (never overwritten) |
| `context_packs` | title, source, target, project_id, content (sanitized) | ✅ created if title+source missing |
| `agents`, `workflows` | definitions (sanitized) | exported only (reported skipped) |
| `missions` | last 100: name, objective, type, status, outcome (text-redacted) | exported only (reported) |
| `deliverables` | last 100: title, description, type, status, external_id, url | exported only (reported) |
| `schedules` | name, kind, interval_minutes, root_ref | reported (`schedules_available`) |
| `meta` | `caches_excluded: [workspace_artifacts, workspace_fts]`, `irreplaceable_sections`, `secrets_excluded: true` | — |

## Operations

- `build_manifest(db)` / `export_manifest(db, path=None, sections=[...])`.
- `filter_sections(manifest, sections)` — subset + checksum recompute; unknown section → error.
- `sanitize_text(value)` — **content-level** secret scan: `redact_secrets` applied to every string (mission objective/outcome, deliverable description, context content, project fields), not only key names.
- `preview_import(db, manifest)` — read-only plan with counts (new / existing / missing_path / skipped sections, manifest_version).
- `import_manifest(db, manifest, apply=False, remap={old_prefix: new_prefix}, sections=[...])` — additive, idempotent, **never overwrites settings**; `--apply` required; v1 manifests remain accepted (version 1 validated + treated as v2-subset).
- Path remap: prefix rewrite for workspace paths at import (e.g. `C:/old/projects=C:/new/projects`).

## CLI

`conciencia workspace export [--out FILE] [--sections projects,context_packs]`
`conciencia workspace import FILE [--apply] [--sections ...] [--remap OLD=NEW[,..]] [--json]`

Tests: `tests/test_update36.py` (v2 sections, text redaction, sections filter, v1 compat, remap import) + `tests/test_workspace_manifest.py` (secrets excluded, tamper rejected, idempotent).
