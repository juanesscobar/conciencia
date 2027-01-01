# Workspace 10K Benchmark — Phase D

Script: `scripts/bench_workspace.py --files 10000` · Windows 11, Python 3.11.3 (`.venv311`), local SQLite profile,
temp `CONCIENCIA_HOME`, synthetic corpus (5 000 `.py` + 5 000 `.md`, ~60 words each). No network, no project code.

| Metric | 1 000 files | **10 000 files** |
|---|---|---|
| DB init (`setup --local`, fresh home) | 4.01 s | **4.55 s** |
| Cold CLI startup median (n=5) | 2.37 s | **2.60 s** (min 2.33 s) |
| Full scan (`scan_root`) | 6.72 s | **194.31 s** (≈ 51 files/s) |
| Scan peak traced memory | 4.56 MB | **46.72 MB** |
| Re-scan (immediate full rebuild, warm FS cache) | 0.85 s | **16.23 s** |
| Search in-process p50 / p95 (n=50) | 14.3 / 22.3 ms | **229 / 364 ms** |
| Warm-process import | 1 067 ms | **2 079 ms** |
| Warm-process search p50 / p95 | 13.1 / 15.6 ms | **251 / 347 ms** |
| Summary in-process p50 / p95 (n=20) | 381 / 427 ms | **678 / 851 ms** |
| CLI end-to-end search (wall) | ~2.5 s | ~2.9 s (startup-dominated) |

## Verdict against strategy hypotheses (§09)

| Target | 10k result | Verdict |
|---|---|---|
| Hot search p95 ≤ 300 ms | p95 **364 ms** (p50 229 ms) | ❌ slightly above target at 10k in-process |
| Indexing ≤ 60 s for 10k | **194 s** | ❌ not met (3.2× over) |
| Memory ≤ 250 MB | 46.7 MB traced peak during scan | ✅ |
| Change visible ≤ 5 s | requires full rescan (16 s warm) | ❌ no watcher/incremental |

## Analysis

1. **Scan cost scales super-linearly** (1k 6.7 s → 10k 194 s, ~29× for 10×). Dominant work: sha256 of each file +
   reading excerpts + inserting 10k rows + FTS rebuild in one transaction. Candidate fixes (must be benchmarked
   after implementation): batch FTS inserts per chunk instead of per-file execute; defer sha256 (only on demand or
   change detection); exclude reading/hashing unchanged files on rescan (incremental by mtime+size).
2. **Search at 10k** p50 229 ms / p95 364 ms — FTS5 `MATCH` + join with artifacts + `_snippet` in Python + per-row
   root query (N+1) likely the main cost; move root lookup into the join.
3. **Summary** grew to ~680 ms (more rows/missions + git subprocess per root).
4. **Startup remains the biggest constant**: ~2.6 s per CLI invocation (mostly `import cli`; see
   PERFORMANCE_BENCHMARK.md import breakdown). Lazy imports and a lazy SQLAlchemy engine are the next concrete
   optimisation with measured budget (~0.5 s leadhunter + engine creation share).
5. **Re-scan is much faster warm** (16 s) because files come from the OS cache, not because the scan is
   incremental (it re-hashes every file).

## What was NOT done (by design: no optimisation without comparative benchmark)

- No lazy imports, no engine laziness, no incremental scan implemented in this round.
- No new language/database/dependency introduced (per requirement).

## Recommended next steps (ordered by impact, each with its benchmark)

1. Incremental rescan by (mtime, size): only re-hash/re-extract changed files — target 10k warm rescan < 3 s.
2. Batch FTS + artifact inserts (executemany / chunked) — target 10k scan < 60 s.
3. Remove N+1 root query in `search()` (join roots) — target p95 < 300 ms at 10k.
4. Lazy CLI imports + lazy engine — target cold startup < 1.2 s.
5. Cache git facts per (root, last_scan) — target summary p50 < 200 ms at 10k.
