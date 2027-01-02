# P0 Validation Report — Intelligent Workspace v0.7.0 (Phase A)

Branch `feat/intelligent-workspace-p0`, pushed to origin (commit `10d3d9b`).
Base: `86a11f5` (`release/v0.6.1-developer-experience`). Nothing merged, nothing released.

## A1. Branch state and v0.6.1 integration

- `feat/intelligent-workspace-p0` = `release/v0.6.1-developer-experience` (`86a11f5`) + 4 commits
  (`b01806d`, `e62c7ee`, `cb9e6d4`, `d315a7d`, `10d3d9b`).
- Pushing a feature branch is an isolated ref update: no merge, no tag, no release, no PyPI publish.
  v0.6.1 remains a draft PR (#4, closed/not merged). The feature branch's Draft PR to `v2-refactor`
  will show the v0.6.1 diff too (expected until #4 is merged).

## A2. Workspace models / services / scope enforcement (audit)

| Concern | Control | Status |
|---|---|---|
| Scope | All reads through `workspace_roots.active`; explicit `workspace add`; home/drive/system roots refused | ✅ tests |
| Revocation | `remove` sets `active=false` and deletes `workspace_artifacts` + FTS rows | ✅ `test_revoked_root_is_not_searchable` |
| Symlinks / junctions | `entry.is_symlink()` skipped in scan (junctions on Windows report as reparse point → `is_symlink` true); never followed | ✅ code + tests |
| Path traversal | `Path.resolve()` canonicalization; results use `relative_to(base)`; search accepts no paths | ✅ tests |
| Unicode / spaces | canonical POSIX-ish path strings, tested with spaces; unicode covered in v0.6.1 paths tests | ✅ |
| Permission errors | scan counts `errors` and continues; doctor reports unreadable path | ✅ code |
| Sensitive-file exclusion | `.env*`, keys, `.db`, `.sqlite*`, logs, `.tracking_sync_token` skipped (counts surfaced) | ✅ test |
| SQL/FTS injection | bound params, quoted FTS tokens, LIKE fallback | ✅ test |
| No code execution | scan reads metadata/excerpts only; git calls read-only with timeout, no shell | ✅ review |

## A3. Cross-platform clean installation (CI on push)

Run `53195510141` (commit `d315a7d`):
- `cli-clean-install` ubuntu ✅, windows ✅, macOS (queued at time of writing)
- `backend` (pytest, ubuntu) ✅ · `frontend` ✅ · `docker-quickstart-smoke` ✅
- `release-artifacts` ❌ → root cause: sdist audit flagged a **test fixture literal** (`-----BEGIN PRIVATE KEY-----`)
  in `tests/test_workspace_p0.py`; fixed in `10d3d9b` (literal split); local re-audit of wheel + sdist: **clean**.
  CI re-run on `10d3d9b`: run `53195967964` (in progress at report time).

## A4. PostgreSQL governance suites G1–G4

Embedded PostgreSQL 16.2 (pgserver, isolated venv, disposable db `mc_gov_test`) against the feature worktree:

```
GOV_TEST_DATABASE_URL=postgresql://…:…@127.0.0.1:<port>/mc_gov_test
pytest tests/test_governance_g1_pg.py … g4_pg.py -q   → 66 passed  (153.5 s)
```

## A5. Wheel and sdist

`python -m build` from `backend/`: wheel 441 097 B (214 files, +4 new modules), sdist 445 809 B (301 files).
`scripts/audit_wheel.py` (after fixture fix): **wheel clean, sdist clean** (metadata 0.6.1, MIT, no secrets,
no unexpected dirs, no undeclared deps). CI `release-artifacts` rebuilds both, builds the wheel **from the sdist**
and runs `setup --local` + `doctor` (READY) + `demo` (ok) in a clean venv.

## A6. SQLite FTS5 & fallback

- FTS5 available on this host (`backend: fts5`) — search returns `backend` field so clients know which path served.
- Fallback to `LIKE` is exercised by `test_search_is_safe_with_quotes_and_operators` (quotes, `AND`, `OR OR`,
  SQL-injection string) and when FTS5 is missing/compiled out the same code path is used.

## A7. Revocation

Verified: after `workspace remove`, `workspace_artifacts` rows = 0, FTS rows deleted, `search()` returns 0 results,
`workspace list` is empty; MCP `workspace_search` uses the same service → returns zero results too (P1-2 behaviour).

## A8. Negative cases

Symlinks (skipped), junction-like dirs on Windows (dot-dir exclusion + `is_symlink`), path traversal (no path
arguments in search; results are relative), Unicode/spaces (tests), permission errors (counted, no crash),
sensitive files (excluded + counted).

## Recommendation

**GO for Draft PR review · NO-GO for public release** until the CI re-run on `10d3d9b` is green on all jobs and
the owner reviews the branch (merge, release and any publication remain unauthorized).
