# Performance Benchmark — Phase B (Intelligent Workspace P0)

Script: `scripts/bench_workspace.py` (isolated temp `CONCIENCIA_HOME`, synthetic corpus, Windows 11, Python 3.11.3,
`.venv311`, local SQLite profile). No network; no project code executed.

## Measurements — 1 000 files (500 .py + 500 .md, ~60 words each)

| Metric | Value | Notes |
|---|---|---|
| DB init (`conciencia setup --local`, fresh home, 42 tables) | 4.01 s | includes interpreter start |
| Cold CLI startup (`cli.py --version`, n=5) | **median 2.37 s** (min 2.25 s) | dominates every CLI command |
| `import cli` (in-process, `-X importtime`) | **2.29 s** cumulative | see breakdown below |
| Warm process `import_ms` | 1 066 ms | partial import subset inside bench helper |
| Full scan, 1 000 files (`scan_root`) | **6.72 s** | sha256 + excerpt + FTS rows; peak traced memory **4.56 MB** |
| Re-scan (immediate second full scan) | 0.85 s | OS file cache; full re-index (not incremental) |
| Search (in-process, FTS5, n=50) | **p50 14.3 ms · p95 22.3 ms** | query work only |
| Search (warm process, n=50) | p50 13.1 ms · p95 15.6 ms | consistent with above |
| Summary (`workspace_summary`, n=20) | p50 381 ms · p95 427 ms | includes per-root `git` subprocess + DB counts |
| CLI wall for `workspace search` (cold) | ~2.5 s | ≈ 2.37 s startup + ~0.015 s query → startup-dominated |

## Import cost breakdown (`-X importtime import cli`, cumulative)

| Module | Cumulative | Share |
|---|---|---|
| `cli` (whole) | 2 285 ms | 100% |
| `app.database` (sqlalchemy engine at import) | 800 ms | 35% |
| `typer` (typer.main/core/rich_utils) | 677 ms | 30% |
| `app.modules.leadhunter.search` | 280 ms | 12% |
| `app.modules.leadhunter.enrich` (bs4/httpx) | 220 ms | 10% |
| `rich.markdown` | 221 ms | 10% |
| sqlalchemy sub-imports (util/engine) | 310 ms | 14% |

## Analysis

1. **Cold CLI startup is the dominant cost** for workspace/Leadhunter-less commands: ~2.3 s of imports for a query
   that takes 14 ms in-process. Lazy imports are the highest-leverage optimisation.
2. **Concrete lazy-import candidates** (measured): `leadhunter.search` (280 ms) + `leadhunter.enrich` (220 ms) +
   `leadhunter.discovery/ranking/service` — only needed by `search/hunt/lead/...` commands, not by `workspace`
   or `mcp`. Load them inside the commands that use them (or behind a lazy accessor in `cli.py`).
3. `app.database` (800 ms) creates the SQLAlchemy engine **at import time**. Moving `create_engine` behind a lazy
   factory would save part of it for commands that never touch the DB (e.g. `--help`, `--version`).
4. **Search path meets the hot-loop target** (p95 22 ms in-process; strategy hypothesis ≤ 300 ms) — the false
   impression of slowness comes from CLI startup, not from the index.
5. **Summary is comparatively slow** (p50 381 ms): per-root `git` subprocess calls (`rev-parse`, `log`, `status` with
   4 s timeout budget each) + DB counts. Candidate: cache git facts per (root, last_scanned_at) or add a
    time-bounded `git` call set; measure again.
6. **Scan throughput**: 1 000 files / 6.72 s ≈ 149 files/s on this host (sha256 + excerpt reads + FTS insert).
   Linear extrapolation to 10 000 files ≈ 67 s — close to the strategy hypothesis of ≤ 60 s; **not yet verified
   at 10 000 files** (pending measurement). Peak traced memory at 1k is 4.6 MB (artifacts are flushed in batches).
7. **Incremental rescan**: not implemented — each `scan` rebuilds the root index (0.85 s warm for 1k files).
   A watch/mtime-diff incremental mode is an explicit P1/P2 item.

## Work performed in this phase

- Added `scripts/bench_workspace.py` (reproducible: `python scripts/bench_workspace.py --files 1000`).
- No production code changes were needed for the measured targets. **Lazy imports were NOT implemented** in this
  round (would touch many call sites in `cli.py`); they are specified as the next concrete performance task with
  the measured budget above (~0.5 s from leadhunter imports + possible engine laziness).

## Pending measurements

- 10 000-file corpus scan (time + peak memory), p50/p95 search at 10k.
- Memory footprint of `serve` MCP loop (long-lived process) under repeated calls.
- Linux/macOS timings (CI validates correctness only).
