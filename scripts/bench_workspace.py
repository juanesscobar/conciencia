"""Phase B benchmark: CLI startup, DB init, workspace scan/index and search performance.

Usage:
    python scripts/bench_workspace.py [--files 1000] [--json out.json]

Runs isolated (temp CONCIENCIA_HOME, synthetic corpus); no network, no project code.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

WORDS = ["alpha", "beta", "gamma", "workspace", "mission", "evidence", "search", "local", "index", "context"]


def _corpus(base: Path, files: int) -> Path:
    if base.exists():
        shutil.rmtree(base)
    (base / "src").mkdir(parents=True)
    (base / "docs").mkdir(parents=True)
    rnd = random.Random(7)
    for i in range(files):
        text = " ".join(rnd.choice(WORDS) for _ in range(60))
        if i % 2 == 0:
            (base / "src" / f"mod_{i:05d}.py").write_text(f"# {i}\n{text}\n", encoding="utf-8")
        else:
            (base / "docs" / f"file_{i:05d}.md").write_text(f"# {i}\n{text}\n", encoding="utf-8")
    return base


def _median(values):
    return round(statistics.median(values), 3) if values else None


def _pctl(values, p):
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, int(round((p / 100.0) * (len(ordered) - 1)))))
    return round(ordered[k], 4)


def _cold_cli_startup(python: str, env: dict, runs: int = 5):
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        subprocess.run([python, str(BACKEND / "cli.py"), "--version"], capture_output=True, env=env, timeout=120)
        times.append(time.perf_counter() - t0)
    return {"median_s": _median(times), "min_s": round(min(times), 3), "runs": runs}


def _warm_in_process(python: str, home: Path, corpus: Path, queries: int, out: Path):
    code = r'''
import json, os, sys, time, statistics
sys.path.insert(0, os.environ["BENCH_BACKEND"])
t0 = time.perf_counter()
from app.database import SessionLocal
from app.services import workspace_registry as wr
import_ms = (time.perf_counter() - t0) * 1000
db = SessionLocal()
roots = wr.list_roots(db)
root = wr.find_root(db, roots[0]["short_id"]) if roots else None
search_ms = []
if root:
    for i in range(%d):
        s = time.perf_counter()
        wr.search(db, "workspace evidence", limit=10)
        search_ms.append((time.perf_counter() - s) * 1000)
sum_ms = []
if root:
    for _ in range(10):
        s = time.perf_counter()
        wr.workspace_summary(db)
        sum_ms.append((time.perf_counter() - s) * 1000)
print(json.dumps({"import_ms": round(import_ms, 1), "search_ms": search_ms, "summary_ms": sum_ms, "roots": len(roots)}))
''' % queries
    env = {**os.environ, "BENCH_BACKEND": str(BACKEND)}
    proc = subprocess.run([python, "-c", code], capture_output=True, text=True, env=env, timeout=300)
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    s = data["search_ms"]
    sm = data["summary_ms"]
    return {"import_ms": data["import_ms"],
            "warm_search_count": len(s), "warm_search_p50_ms": _pctl(s, 50), "warm_search_p95_ms": _pctl(s, 95),
            "warm_summary_p50_ms": _pctl(sm, 50)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", type=int, default=1000)
    ap.add_argument("--json", dest="json_out")
    args = ap.parse_args()

    python = sys.executable
    tmp = Path(tempfile.mkdtemp(prefix="iw_bench_"))
    home = tmp / "home"
    corpus = _corpus(tmp / "corpus", args.files)
    env = {**os.environ, "CONCIENCIA_HOME": str(home), "DATABASE_URL": "", "PYTHONPATH": str(BACKEND)}
    result = {"files": args.files}

    t0 = time.perf_counter()
    subprocess.run([python, str(BACKEND / "cli.py"), "setup", "--local", "--json"], capture_output=True, env=env, timeout=300)
    result["db_init_s"] = round(time.perf_counter() - t0, 2)

    result["cold_cli_startup"] = _cold_cli_startup(python, env)
    subprocess.run([python, str(BACKEND / "cli.py"), "workspace", "add", str(corpus), "--json"],
                   capture_output=True, env=env, timeout=120)

    from app.database import SessionLocal  # noqa: E402
    from app.services import workspace_registry as wr  # noqa: E402

    os.environ["CONCIENCIA_HOME"] = str(home)
    os.environ.pop("DATABASE_URL", None)
    # import config with the temp home already set
    import importlib
    from app import config as app_config, database as app_database
    importlib.reload(app_config)
    importlib.reload(app_database)
    Session = app_database.SessionLocal
    db = Session()
    try:
        roots = wr.list_roots(db)
        root = wr.find_root(db, roots[0]["short_id"])

        tracemalloc.start()
        t = time.perf_counter()
        stats = wr.scan_root(db, root)
        scan_s = time.perf_counter() - t
        cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        result["scan"] = {"files": stats["files"], "seconds": round(scan_s, 2), "peak_mb": round(peak / 1e6, 2),
                          "implicit": "full rescan replaces the root index"}
        t = time.perf_counter()
        wr.scan_root(db, root)
        result["rescan_seconds"] = round(time.perf_counter() - t, 2)

        s = []
        for _ in range(50):
            t = time.perf_counter()
            wr.search(db, "workspace evidence", limit=10)
            s.append((time.perf_counter() - t) * 1000)
        result["search_in_process"] = {"p50_ms": _pctl(s, 50), "p95_ms": _pctl(s, 95), "n": len(s)}
        sm = []
        for _ in range(20):
            t = time.perf_counter()
            wr.workspace_summary(db)
            sm.append((time.perf_counter() - t) * 1000)
        result["summary_in_process"] = {"p50_ms": _pctl(sm, 50), "p95_ms": _pctl(sm, 95)}
    finally:
        db.close()

    result["warm_process"] = _warm_in_process(python, home, corpus, 50, tmp / "warm.json")

    print(json.dumps(result, indent=2))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
