# Performance Optimization Report — v0.7.0 sprint (Phase B)

Script: `scripts/bench_workspace.py` (isolated `CONCIENCIA_HOME`, synthetic corpus, Windows 11, Python 3.11.3,
local SQLite). Wall clock, same host. All targets are experimental; **nothing is declared met without evidence**.

## Changes implemented in this sprint

1. **Incremental index (`scan_root`)**: unchanged files (same size and mtime ±1 s) are reused without re-reading or
   re-hashing; only new/changed files are hashed/extracted; deleted files are removed from `workspace_artifacts`
   and from FTS. Stats now report `reused / new / updated / removed`.
2. **Batch DB writes**: `bulk_insert_mappings` / `bulk_update_mappings` instead of per-row ORM adds.
3. **Batch FTS rebuild**: single `executemany` insert of all FTS rows per scan (was one execute per file).
4. **N+1 removed in `search()`**: roots are prefetched in one query instead of one query per result row.
5. **LIKE fallback precision**: fallback now requires ALL tokens (AND) in path or excerpt — removes substring false
   positives (found while testing incremental removals).
6. **Monorepo detection** (IW-004): `detect_stack` walks depth 2 (bounded) — slight extra scan cost.
7. **Not done**: lazy CLI imports, lazy engine initialisation, progress/cancel UI (see below).

## 1 000 files — before (fd5e8c3) vs after (this sprint)

| Metric | Before | After |
|---|---|---|
| DB init (`setup --local`) | 4.01 s | 4.34 s |
| Cold CLI startup median (n=5) | 2.37 s | 3.44 s (min 2.63) — host under load, noisy |
| Full scan (new rows) | 6.72 s | 13.90 s (slower in this measurement — see analysis) |
| Scan peak traced memory | 4.56 MB | 4.37 MB |
| Re-scan, nothing changed | 0.85 s | **0.40 s** (incremental reuse) |
| Search in-process p50 / p95 | 14.3 / 22.3 ms | 14.6 / 17.9 ms |
| Summary in-process p50 | 381 ms | 529 ms |

## 10 000 files

| Metric (10 000 files) | Before (fd5e8c3) | After (this sprint) | Target |
|---|---|---|---|
| DB init | 4.55 s | 6.97 s (host under load) | — |
| Cold CLI startup median | 2.60 s | 3.77 s (min 3.63) | ≤ 1 s ❌ |
| Full scan (new rows) | 194.31 s | **167.82 s** | ≤ 60 s ❌ |
| Scan peak memory | 46.72 MB | **44.81 MB** | ≤ 250 MB ✅ |
| **Rescan, nothing changed** | 16.23 s | **3.41 s** | ≤ 5 s ✅ |
| **Search in-process p50 / p95** | 229 / 364 ms | **175.6 / 252.6 ms** | p95 ≤ 300 ms ✅ |
| Summary in-process p50 / p95 | 678 / 851 ms | **521.5 / 671.6 ms** | — |
| Warm-process search p50 / p95 | 251 / 347 ms | 240 / 292 ms | — |
| Warm-process summary p50 | 549 ms | 456 ms | — |

Caveat: this 10k run was executed while the host was under load (cold CLI startup median went 2.60 s → 3.77 s,
~45% slower than baseline conditions). The rescan and search improvements are structural (incremental reuse by
size+mtime, N+1 removal, AND fallback); the initial-scan delta (194 → 168 s) is therefore a lower bound.
Remaining gap for the ≤60 s initial-scan target: hash/extract cost (44.8 MB peak, 10k sha256 + excerpts in one
transaction) — next step is pipelined streaming inserts and/or deferred hashing (documented as pending).

Previous 10k baseline (fd5e8c3): scan 194.31 s · peak 46.72 MB · rescan 16.23 s · search p50 229 / p95 364 ms ·
summary p50 678 ms · startup median 2.60 s.

## Honest analysis

- **Rescan** improved clearly (0.85 s → 0.40 s at 1k) thanks to reuse; at 10k the same change removes hashing
  and excerpt reads for unchanged files.
- **Initial scan got slower** in this measurement (6.72 s → 13.9 s at 1k). Likely contributors: `bulk_insert_mappings`
  overhead vs the previous batched `add_all`, plus a noisy/slower host in this run (startup median also rose 45%).
  **Not claimed as an improvement**; next step is raw `executemany` INSERT for artifacts and re-running under
  identical conditions.
- Targets (10k scan ≤ 60 s, rescan ≤ 5 s, search p95 ≤ 300 ms, memory ≤ 250 MB, startup ≤ 1 s):
  - memory at 10k was 46.7 MB (≤ 250 MB) before this sprint — still expected OK;
  - rescan at 10k should approach ≤ 5 s with reuse (to be confirmed by the 10k run);
  - initial scan at 10k (194 s before) was **not** met and this sprint did not target hash/extract cost — the
    remaining fix is to skip re-hashing on first scan or parallelise hashing (future);
  - search p95 at 10k was 364 ms before the N+1 fix (expected improvement — pending 10k measurement);
  - **startup ≤ 1 s not met** (lazy imports not implemented; import profile in PERFORMANCE_BENCHMARK.md).

## Pending / recommended next

1. Lazy CLI imports (leadhunter ~500 ms) and lazy SQLAlchemy engine — target startup < 1.2 s.
2. Raw `executemany` artifact inserts + single FTS rebuild (measure before/after).
3. Progress callback + cancellation for `scan` (`--progress`), and chunked commits for crash recovery.
4. Re-run both benchmarks on a quiet host for a fair before/after table; add 50k exploratory run.
