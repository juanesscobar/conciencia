# Workspace Intelligence Spec (Update 3.5, P1–P3)

All deterministic (no LLM, no network). Every output separates **observed** facts, **inferred** hypotheses and
**recommendations**; nothing is deleted or merged destructively.

## P1 — `workspace insights` (`workspace_intelligence.workspace_insights`)

| Capability | Source | Classification |
|---|---|---|
| Related repositories via normalized remotes | `git remote -v` → `host/owner/repo` (https, ssh, `git@`, `.git` stripped, lowercase) | observed groups; inference text when >1 root shares a remote |
| Clones / branches / worktrees | `git rev-parse`, `git worktree list --porcelain` (read-only) | observed |
| Virtualenvs / runtimes | `.venv`/`venv`/`env` with `pyvenv.cfg` (python version) | observed |
| Exact duplicates | existing `workspace_artifacts.sha256` grouped by hash (count > 1) | observed; recommendation only (no deletion) |
| Possibly inactive roots | max artifact mtime older than 30 days | observed + recommendation |
| Missing optional metadata | `.conciencia/project.yaml` absent | recommendation (not a critical degradation) |

CLI: `conciencia workspace insights [--json]` → `{observed{roots, related_groups, duplicates, inactive, virtualenvs, worktrees}, inferred[], recommendations[], sources[], deterministic: true}`.

## P2 — `workspace discover --path <dir>`

- Opt-in preview of **direct children** of an explicit directory (max 12 candidates).
- Refuses HOME and filesystem/drive roots (`ValueError` → CLI error).
- Skips hidden dirs, symlinks, `EXCLUDED_DIRS`; only folders with manifest markers (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `Dockerfile`, compose, `Makefile`, …).
- Per candidate: `purpose` (e.g. "Python project", "Node.js/TypeScript project", "containerized stack + python"), `stacks`, `markers`, `files_estimate`, `size_estimate_bytes`.
- Nothing is indexed until the user runs `conciencia workspace add <path>`.

## P3 — Index quality and search UX

- `*.egg-info` directories are excluded from scan (added alongside build/dist/caches).
- `Dockerfile` / `docker-compose*` → category `infra`, language `docker`; `Makefile`/`justfile` → category `build`.
- Missing optional metadata (`.conciencia`) no longer degrades `workspace doctor` (check stays `ready`, recommendation only).
- `project list` backfills `github_repo` from the detected normalized git remote when empty (consistent with git facts).
- `workspace recent --project <name>` filters recent files by project/root label.
- Search remains FTS5 with LIKE fallback (AND tokens); results carry path/snippet/sha256; no LLM required.
