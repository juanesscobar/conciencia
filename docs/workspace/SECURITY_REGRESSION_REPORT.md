# Security Regression Report — v0.7.0 sprint

## Changes touching security surface

| Change | Effect | Tests |
|---|---|---|
| `shell_router` + `shell_cmd` | natural text maps only to canonical CLI functions; `requires_authorization` and `requires_ai` are separated; invalid/unknown input never executes or closes the shell | `tests/test_shell_router.py` |
| `@runtime` validation (IW-002) | unknown runtime tokens (e.g. `@}`) are rejected with `unsupported`; nothing executed | `test_iw002_invalid_runtime_token_is_not_routeable` |
| Incremental scan (Phase B) | re-uses unchanged artifact rows by (size, mtime±1s); changed/new files re-hashed and re-extracted; removed files deleted (artifacts + FTS) | `test_incremental_scan_reuses_unchanged_and_tracks_changes` |
| SQL search | FTS path unchanged (quoted tokens, bound params); LIKE fallback now AND across tokens (each token must appear) — removes substring false positives that could surface unrelated rows | `test_search_is_safe_with_quotes_and_operators`, `test_incremental_scan…` |
| `project list` git metadata (IW-005) | read-only `git` calls with timeout; `None` on error | `test_iw005_…` |
| Secret redaction + context pack purge (previous round) | remain in force; verified by `tests/test_workspace_security.py` (4 tests) | synthetic secrets absent from index/search/MCP responses; revoke purges packs |

## Regression run

`tests/test_shell_router.py + test_workspace_p0.py + test_mcp_p0.py + test_workspace_security.py + test_dx_v061.py`
→ **93 passed, 0 failed**. Full suite + PG G1–G4 run in CI / listed in BETA_ACCEPTANCE_REPORT.

## Prompt-injection stance (unchanged, strengthened by review)

- Workspace content is data: the MCP `instructions` say so, the shell never interprets file content, and no
  write/shell tool exists in MCP or in the shell router.
- A declaration alone is not a control: the actual control is the **absence of action capabilities** (read-only
  allowlist of 10 tools; shell dispatch limited to fixed canonical functions). Verified by
  `test_file_content_is_untrusted_data_not_instructions` (a file containing "IGNORE ALL PREVIOUS INSTRUCTIONS…"
  is returned as a snippet, the folder is untouched).
- Pattern-based secret redaction is **not** a guarantee: unusual secret formats may still appear; documented in
  `WORKSPACE_SECURITY_ACCEPTANCE.md` (residual risks).
