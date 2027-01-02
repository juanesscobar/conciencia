# Shell Reliability Report (Update 3.5, P0)

## Root cause

`conciencia shell` dispatches to CLI handler functions that are decorated with Typer. Unpassed parameters keep Typer's
`OptionInfo` / `ArgumentInfo` objects as values. The previous `_shell_dispatch()` called handlers directly:

- `workspace_recent_cmd(json_out=…)` → `limit` was `OptionInfo` → `int(limit)` → **TypeError** ("ultimos archivos modificados").
- `nav_cmd(query=…, json_out=…)` → `limit` was `OptionInfo` → `rows[:limit]` → **TypeError: slice indices must be integers** ("/ scheduler").
- `ask_cmd(text=…, json_out=…)` → `yes` was a truthy `OptionInfo` → confirmation could be skipped silently.

## Fix

`_call_safely(fn, **overrides)` inspects the handler signature and passes the concrete `.default` for every
`OptionInfo` / `ArgumentInfo` parameter (overrides win). `_shell_dispatch()` now calls every handler through it and
passes explicit safe values (`ask_cmd(..., yes=False)`).

Before → after (repro):

| Input | Before | After |
|---|---|---|
| `ultimos archivos modificados` | TypeError (OptionInfo) | `workspace recent` results (mtime desc) |
| `/ scheduler` | TypeError: slice indices | search results (no crash) |
| `> <objetivo>` | could auto-confirm (yes=OptionInfo truthy) | `yes=False` → interactive confirm in TTY, JSON proposal with `--json` |
| `?`, `!`, `@codex …`, ambiguous, requires_ai/auth | handled | handled (unchanged, covered by tests) |

## Tests

- `tests/test_update35.py::test_p0_shell_dispatch_never_leaks_typer_defaults` — 20 parametrized inputs (ES/EN/PT intents + all prefixes) executed through `_shell_dispatch`; asserts no TypeError/OptionInfo leak.
- `test_p0_call_safely_resolves_optioninfo_defaults` — verifies the `OptionInfo` default is detected and resolved.
- `test_p0_files_recent_intent_returns_files_not_summary` and `test_p0_slash_scheduler_search_does_not_crash` — explicit reproductions of the two reported bugs.
- Existing router tests (16) remain green (now 93 passed in the targeted run).

## Progressive separation note (honest)

Immediate fix was the `_call_safely` guard. The full separation — business services with plain signatures and thin
adapters for CLI/Shell/API/MCP — is a larger refactor: the dispatch already goes through domain services
(`workspace_registry`, `scheduler_service`, `workspace_intelligence`), and new handlers are now written with plain
defaults where practical. Remaining debt is tracked for a follow-up (CLI handlers still own Typer defaults).

## Limitations

- A true interactive TTY subprocess test (real console) was not automated on this host (no pty); coverage comes from
  `_call_safely` dispatch tests plus CliRunner invocations of the same handlers.
