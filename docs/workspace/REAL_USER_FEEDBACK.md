# Real User Feedback — Windows original machine (Phase A)

Recorded from the user's report on the original Windows computer (no virtualization, no Docker, no WSL,
no external AI runtimes):

| Item | Result |
|---|---|
| Python | 3.11.9 |
| Installation | ✅ successful (`scripts/install.ps1` path / wheel) |
| Schema + agents | 42 tables, 11 agents |
| Indexing | **606 files in 6.2109 s end-to-end** |
| Workspace / project | registered correctly |
| Onboarding | generated a ContextPack |

## Issues reported → status (fixes with reproduction tests in `tests/test_shell_router.py`)

| ID | Symptom | Root cause found | Fix |
|---|---|---|---|
| IW-001 | `KeyError: 'next'` when entering `@` in the shell | `_shell_agent_boundary('@')` returned `needs_input` without a `next` key while `shell_cmd` printed `payload['next']` unconditionally | router `route_prefix_runtime` always returns `next`; shell prints through `_shell_dispatch`; test `test_iw001_at_sign_never_raises_keyerror` |
| IW-002 | `@}` treated as valid routing | `_shell_agent_boundary` accepted any token as runtime | runtime token validated against the known list (`generic, claude_code, codex, opencode, openclaw, mcp`); invalid → `status: invalid` / `kind: unsupported`, suggestions shown, nothing executed; test `test_iw002_invalid_runtime_token_is_not_routeable` |
| IW-003 | simple natural queries not recognized | the shell only knew the 5 prefixes; any bare text printed "Unknown input" | new deterministic router `app/services/shell_router.py` (ES/EN/PT, 11 intents, typed contract); test `test_simple_natural_queries_are_recognized` (23 parametrized cases) |
| IW-004 | incomplete tech detection in monorepos | `detect_stack` only read the root directory | depth-2 nested scan (skips node_modules/.git/dot dirs, bounded), returns `projects[]`, `nested_projects`; test `test_iw004_monorepo_nested_stacks_detected` |
| IW-005 | git metadata missing in `project list` | project rows had no link to the registered root | `project list` adds `git: {is_repo, branch, head, dirty_files, last_commit_at}` from the active workspace root (read-only `git`), `None` when no root; test `test_iw005_project_list_includes_git_metadata` |
| IW-006 | version coherence for v0.7.0 | pyproject/CLI/API/frontend/README mixed 0.6.1 | bumped coherently to **0.7.0** (pyproject, `CLI_VERSION`, API fallback, frontend package.json, README badge); test `test_iw006_version_is_coherent_070` |

All six fixes have reproduction tests written before/with the fix; targeted suites: 93 passed
(`test_shell_router.py`, `test_workspace_p0.py`, `test_mcp_p0.py`, `test_workspace_security.py`, `test_dx_v061.py`).
