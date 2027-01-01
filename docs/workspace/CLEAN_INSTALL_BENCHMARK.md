# Clean-Install & Workspace Benchmark — P0

## A. Install profile (unchanged from v0.6.1 RC)

The P0 work adds **no new third-party dependency** (stdlib + existing SQLAlchemy/SQLite), so the v0.6.1 clean-install
numbers still apply:

| Segment | Cold | Cached |
|---|---|---|
| T0→T1 install (venv + wheel + deps) | 127.51 s | 120.17 s |
| T1→T2 `setup --local` | 6.06 s | 8.15 s |
| T2→T3 `doctor` READY | 3.44 s | 4.88 s |
| T3→T4 `demo` completed | 4.97 s | 4.59 s |
| **Total T0→T4** | **141.98 s** | **137.79 s** |

(The v0.6.1 measurements were taken on Windows 11, Python 3.11.3, wheel-only clean venv, path with spaces.
No re-measurement of the install leg was done in this mission; `setup --local` now creates 42 tables instead of 40.)

## B. Workspace P0 command timings

Environment: same Windows host, Python 3.11.3 (`.venv311`), local SQLite profile (`CONCIENCIA_HOME` isolated),
synthetic corpus of **1 000 files** (500 `.py` + 500 `.md`, ~60 words each, mixed vocabulary).
Each timing is a full CLI invocation (includes ~2.5 s Python/import startup).

| Command | Wall time | Notes |
|---|---|---|
| `workspace add <path> --json` | 2.69 s | registry insert + project row (≈0.1 s work; rest is startup) |
| `workspace scan --json` | 13.43 s | 1 000 files indexed (size, mtime, sha256, excerpt, FTS5 rows) ≈ 11 s of scan work |
| `workspace search "workspace evidence" --json` | 2.68 s | FTS5; ≈0.2 s query work |
| `workspace summary --json` | 3.21 s | git/db/root facts |

### Targets vs measured

| Target (strategy §09, hypothesis) | Measured | Verdict |
|---|---|---|
| Hot search p95 ≤ 300 ms | query itself ≈0.2 s in-process; CLI wall 2.68 s dominated by interpreter startup | ⚠️ measure properly in-process before claiming; CLI startup is the cost |
| Indexing ≤ 60 s (10k small docs) | 1 000 files in ~11 s → linear extrapolation ≈110 s for 10k | ❌ not verified at 10k; needs profiling before claiming |
| Memory ≤ 250 MB | not measured | pending |
| Change visible ≤ 5 s | re-scan required (no watcher yet) | not met — P1 opt-in watcher |

These numbers are **first measurements on a synthetic corpus**, not acceptance results.

## C. What was measured for correctness rather than speed

- 4 `skipped_secret`/`skipped_excluded` counters were verified (`.env` skipped, `node_modules` excluded).
- FTS5 backend selected on this host (`backend: fts5`), LIKE fallback covered by unit test
  (`test_search_is_safe_with_quotes_and_operators`).
