# Real Windows User Test Report (owner machine, update 3.5)

Environment: Windows, Python 3.11.9, **no Docker, no virtualization, no API keys, no external AI runtimes**.

## Observed evidence (reported by the owner)

| Item | Result |
|---|---|
| Install `v0.7.0b1` | ✅ successful |
| Workspace roots | 3 registered |
| Indexed files | 1 667 |
| First scan of 650 files | **4 394 ms** |
| Rescan of the same root, no changes | **124 ms** (incremental reuse) |
| Accumulated internal scan for the three roots | 4 890 ms |
| Search | FTS5 working |
| Connect | local identity, manifest export, sync preview working |
| Scheduler | manual run working |
| Doctor | READY after `init` |

## Issues found by the real user and fixed in this update (P0)

| # | Repro | Error | Cause | Fix |
|---|---|---|---|---|
| 1 | `ultimos archivos modificados` in `conciencia shell` | `TypeError` (OptionInfo in `int(...)`) | `_shell_dispatch` called Typer-decorated handlers directly; unpassed params keep `typer.Option(...)` `OptionInfo` objects | `_call_safely()` resolves `OptionInfo`/`ArgumentInfo` defaults; all dispatch calls use it (`files.recent` now truly returns recent files) |
| 2 | `/ scheduler` in shell | `TypeError: slice indices must be integers` | same root cause on `nav_cmd(limit=OptionInfo)` | same fix (`limit` resolves to its concrete default) |

Also fixed while auditing dispatch: `ask_cmd` received `yes=OptionInfo` (truthy) → could skip confirmation; now explicit `yes=False`.

Regression tests: `tests/test_update35.py` — 20 parametrized dispatcher intents (ES/EN/PT + prefixes) + explicit bug queries + `_call_safely` check; 93 passed together with connect/scheduler/shell/workspace suites.
