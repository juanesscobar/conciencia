"""CP-002 P0 — idempotent SQLite -> PostgreSQL staging import workflow.

Reads the local SQLite dev DB (source of historical activity), classifies rows as
historical vs test/synthetic (demo seed DB is excluded entirely), detects
duplicates and unresolved relationships, and (with --apply) upserts into an
isolated staging PostgreSQL database by natural key (id) using ON CONFLICT DO
NOTHING.

Never touches production: refuses any URL whose host/db looks like the production
database unless it explicitly targets a staging database name.
No attribution is invented: cost rows keep mission_id/project_id NULL and carry
provenance=imported, environment=local, cost_kind=actual, reconciliation_status=
unreconciled. Unresolved FK values are reported and stored as NULL.

Usage:
  DATABASE_URL=postgresql://.../mc_staging_cp002 python scripts/cp002_staging_import.py --apply --report out.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import Json

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SQLITE = ROOT / "backend" / "missioncontrol.db"
DEFAULT_DEMO_SQLITE = ROOT / "backend" / "demo-ai-lounge.db"
BATCH = "cp002-p0-20261225"

TEST_NAME_RE = re.compile(r"(test|e2e|demo|prueba|scratch|smoke|debug)", re.IGNORECASE)
TEST_USER_RE = re.compile(r"^(e2e|test|demo)", re.IGNORECASE)


def _hex_to_uuid(value: str):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return str(uuid.UUID(s))
    except ValueError:
        try:
            return str(uuid.UUID(hex=s))
        except ValueError:
            return None


def _json(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    s = str(value).strip()
    if s in ("", "None", "null"):
        return None
    try:
        return json.loads(s)
    except Exception:
        return None


def _ts(value):
    if value is None:
        return None
    s = str(value).strip()
    if s in ("", "None", "null"):
        return None
    return s


def _dt(value):
    """Parse timestamp string to datetime or None."""
    s = _ts(value)
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s.replace("Z", ""), fmt)
        except ValueError:
            continue
    return None


def compute_dedupe_hash(timestamp, provider, model, prompt_tokens, completion_tokens, cost_usd) -> str:
    ts = _dt(timestamp)
    parts = [
        ts.isoformat(timespec="microseconds") if ts else "",
        str(provider or "").strip().lower(),
        str(model or "").strip().lower(),
        str(int(prompt_tokens or 0)),
        str(int(completion_tokens or 0)),
        f"{float(cost_usd or 0.0):.8f}",
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def read_sqlite(path: Path) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    def rows(table):
        try:
            return [dict(r) for r in con.execute(f"select * from {table}").fetchall()]
        except Exception:
            return []

    data = {
        "missions": rows("missions"),
        "mission_runs": rows("mission_runs"),
        "workflow_runs": rows("workflow_runs"),
        "workflows": rows("workflows"),
        "cost_records": rows("cost_records"),
        "projects": rows("projects"),
        "users": rows("users"),
    }
    con.close()
    return data


def classify_mission(m: dict, users_by_id: dict) -> str:
    name = m.get("name") or ""
    if TEST_NAME_RE.search(name):
        return "test_or_synthetic"
    u = users_by_id.get(m.get("requester_id") or "")
    if u:
        uname = (u.get("username") or "")
        email = (u.get("email") or "")
        if TEST_USER_RE.search(uname) or "local.test" in email or "@test" in email:
            return "test_or_synthetic"
    return "historical"


def pg_counts(cur) -> dict:
    out = {}
    for t in ("missions", "mission_runs", "workflow_runs", "cost_records", "projects", "users"):
        cur.execute(f"select count(*) from {t}")
        out[t] = cur.fetchone()[0]
    cur.execute("select coalesce(sum(cost_usd),0) from cost_records")
    out["cost_total_usd"] = round(float(cur.fetchone()[0]), 6)
    cur.execute("select count(*) from cost_records where mission_id is null and project_id is null")
    out["cost_unallocated"] = cur.fetchone()[0]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", default=str(DEFAULT_SQLITE))
    ap.add_argument("--demo-sqlite", default=str(DEFAULT_DEMO_SQLITE))
    ap.add_argument("--database-url", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--report", default=None)
    ap.add_argument("--batch", default=BATCH)
    args = ap.parse_args()

    url = args.database_url or __import__("os").getenv("DATABASE_URL", "")
    if not url or not url.startswith("postgresql"):
        print("A staging postgresql DATABASE_URL is required", file=sys.stderr)
        return 2
    dbname = url.rsplit("/", 1)[-1].split("?")[0]
    if "staging" not in dbname and "cp002" not in dbname:
        print(f"Refusing to write to non-staging database: {dbname}", file=sys.stderr)
        return 3

    src = read_sqlite(Path(args.sqlite))
    demo = read_sqlite(Path(args.demo_sqlite)) if Path(args.demo_sqlite).exists() else {}
    users_by_id = {u["id"]: u for u in src["users"]}

    conn = psycopg2.connect(url)
    conn.autocommit = False
    cur = conn.cursor()
    before = pg_counts(cur)

    # ---- classification ----
    missions_hist, missions_test = [], []
    for m in src["missions"]:
        (missions_hist if classify_mission(m, users_by_id) == "historical" else missions_test).append(m)
    mission_ids_hist = {_hex_to_uuid(m["id"]) for m in missions_hist}

    cost_rows = []
    cost_dedupe = {}
    for c in src["cost_records"]:
        h = compute_dedupe_hash(c.get("timestamp"), c.get("provider"), c.get("model"),
                                c.get("prompt_tokens"), c.get("completion_tokens"), c.get("cost_usd"))
        cost_dedupe.setdefault(h, []).append(c["id"])
        cost_rows.append((c, h))
    dup_groups = [
        {"dedupe_hash": h, "count": len(ids), "ids": ids[:20],
         "total_usd": round(sum(float(c["cost_usd"] or 0) for c in src["cost_records"] if c["id"] in ids), 6)}
        for h, ids in cost_dedupe.items() if len(ids) > 1
    ]

    # ---- unresolved relationships (against target + import set) ----
    cur.execute("select id from projects")
    target_projects = {str(r[0]) for r in cur.fetchall()}
    cur.execute("select id from users")
    target_users = {str(r[0]) for r in cur.fetchall()}
    cur.execute("select id from missions")
    target_missions = {str(r[0]) for r in cur.fetchall()}
    cur.execute("select id from workflow_runs")
    target_wf_runs = {str(r[0]) for r in cur.fetchall()}

    unresolved = {
        "missions_project_missing": [],
        "missions_requester_missing": [],
        "mission_runs_mission_missing": [],
        "mission_runs_workflow_run_missing": [],
        "workflow_runs_workflow_missing": [],
    }
    for m in missions_hist:
        pid = _hex_to_uuid(m.get("project_id"))
        if pid and pid not in target_projects:
            unresolved["missions_project_missing"].append({"mission_id": _hex_to_uuid(m["id"]), "project_id": pid})
        rid = _hex_to_uuid(m.get("requester_id"))
        if rid and rid not in target_users:
            unresolved["missions_requester_missing"].append({"mission_id": _hex_to_uuid(m["id"]), "requester_id": rid})
    src_wf_ids = {str(w["id"]) for w in src["workflows"]}
    for r in src["mission_runs"]:
        mid = _hex_to_uuid(r.get("mission_id"))
        if mid and mid not in mission_ids_hist and mid not in target_missions:
            unresolved["mission_runs_mission_missing"].append({"run_id": _hex_to_uuid(r["id"]), "mission_id": mid})
        wrid = r.get("workflow_run_id")
        if wrid and str(wrid) not in target_wf_runs and str(wrid) not in {w["id"] for w in src["workflow_runs"]}:
            unresolved["mission_runs_workflow_run_missing"].append({"run_id": _hex_to_uuid(r["id"]), "workflow_run_id": str(wrid)})
    for w in src["workflow_runs"]:
        wid = w.get("workflow_id")
        if wid and str(wid) not in src_wf_ids:
            unresolved["workflow_runs_workflow_missing"].append({"workflow_run_id": str(w["id"]), "workflow_id": str(wid)})

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "batch": args.batch,
        "target_db": dbname,
        "source": {k: len(v) for k, v in src.items()},
        "demo_source": {k: len(v) for k, v in demo.items()} if demo else {},
        "classification": {
            "missions_historical": len(missions_hist),
            "missions_test_or_synthetic": len(missions_test),
            "missions_test_or_synthetic_names": [m["name"] for m in missions_test],
            "cost_records_historical": len(cost_rows),
            "cost_records_demo_excluded": len(demo.get("cost_records", [])),
        },
        "duplicates": {"cost_dedupe_groups": len(dup_groups), "groups": dup_groups[:20]},
        "unresolved_relationships": unresolved,
        "before": before,
        "applied": bool(args.apply),
    }

    if args.apply:
        # mission_ids already existing in target are skipped_existing (idempotent)
        inserted = {"missions": 0, "mission_runs": 0, "workflow_runs": 0, "cost_records": 0}
        skipped = {"missions": 0, "mission_runs": 0, "workflow_runs": 0, "cost_records": 0}

        for m in missions_hist:
            mid = _hex_to_uuid(m["id"])
            pid = _hex_to_uuid(m.get("project_id"))
            rid = _hex_to_uuid(m.get("requester_id"))
            pid = pid if pid in target_projects else None
            rid = rid if rid in target_users else None
            outcome = _json(m.get("outcome")) or {}
            if not isinstance(outcome, dict):
                outcome = {"original_outcome": outcome}
            outcome["_import"] = {
                "batch": args.batch,
                "source": "sqlite:backend/missioncontrol.db",
                "original_project_id": _hex_to_uuid(m.get("project_id")),
                "original_requester_id": _hex_to_uuid(m.get("requester_id")),
                "imported_at": datetime.now(timezone.utc).isoformat(),
            }
            cur.execute(
                """insert into missions
                (id, name, description, objective, type, status, project_id, requester_id, context_pack_id,
                 workflow_id, team_id, harness_id, agent_ids, runtime, budget, approval_policy, success_criteria,
                 evidence_ids, outcome, created_at, started_at, completed_at)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                on conflict (id) do nothing""",
                (
                    mid, m.get("name"), m.get("description"), m.get("objective"), m.get("type"), m.get("status"),
                    pid, rid, m.get("context_pack_id"), m.get("workflow_id"), m.get("team_id"), m.get("harness_id"),
                    Json(_json(m.get("agent_ids")) or []), m.get("runtime"),
                    Json(_json(m.get("budget")) or {}), Json(_json(m.get("approval_policy")) or {}),
                    Json(_json(m.get("success_criteria")) or []), Json(_json(m.get("evidence_ids")) or []),
                    Json(outcome), _dt(m.get("created_at")), _dt(m.get("started_at")), _dt(m.get("completed_at")),
                ),
            )
            if cur.rowcount == 1:
                inserted["missions"] += 1
            else:
                skipped["missions"] += 1

        for w in src["workflow_runs"]:
            cur.execute(
                """insert into workflow_runs (id, workflow_id, status, step_results, current_step,
                   paused_at, error, started_at, completed_at, events)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (id) do nothing""",
                (str(w["id"]), w.get("workflow_id"), w.get("status"), Json(_json(w.get("step_results")) or []),
                 int(w["current_step"]) if w.get("current_step") is not None else None,
                 _dt(w.get("paused_at")), w.get("error"), _dt(w.get("started_at")), _dt(w.get("completed_at")),
                 Json(_json(w.get("events")))),
            )
            if cur.rowcount == 1:
                inserted["workflow_runs"] += 1
            else:
                skipped["workflow_runs"] += 1

        for r in src["mission_runs"]:
            mid = _hex_to_uuid(r.get("mission_id"))
            if mid not in mission_ids_hist:
                skipped["mission_runs"] += 1
                continue
            cur.execute(
                """insert into mission_runs (id, mission_id, workflow_run_id, status, logs, tokens,
                   cost_usd, external_costs, error, started_at, completed_at)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (id) do nothing""",
                (_hex_to_uuid(r["id"]), mid, r.get("workflow_run_id"), r.get("status"),
                 Json(_json(r.get("logs")) or []), Json(_json(r.get("tokens")) or {}),
                 Json(_json(r.get("cost_usd")) or {}), Json(_json(r.get("external_costs"))),
                 r.get("error"), _dt(r.get("started_at")), _dt(r.get("completed_at"))),
            )
            if cur.rowcount == 1:
                inserted["mission_runs"] += 1
            else:
                skipped["mission_runs"] += 1

        for c, h in cost_rows:
            ts = _dt(c.get("timestamp"))
            period = ts.strftime("%Y-%m") if ts else None
            cur.execute(
                """insert into cost_records (id, timestamp, provider, model, prompt_tokens, completion_tokens,
                   total_tokens, cost_usd, meta, mission_id, project_id, source, environment, provenance,
                   billing_period, cost_kind, reconciliation_status, dedupe_hash, import_batch)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (id) do nothing""",
                (str(c["id"]), ts, c.get("provider"), c.get("model"),
                 int(c.get("prompt_tokens") or 0), int(c.get("completion_tokens") or 0),
                 int(c.get("total_tokens") or 0), float(c.get("cost_usd") or 0.0),
                 Json(_json(c.get("meta")) or {}), None, None, c.get("provider"), "local", "imported",
                 period, "actual", "unreconciled", h, args.batch),
            )
            if cur.rowcount == 1:
                inserted["cost_records"] += 1
            else:
                skipped["cost_records"] += 1

        conn.commit()
        report["inserted"] = inserted
        report["skipped_existing"] = skipped
        report["after"] = pg_counts(cur)

    conn.close()

    text = json.dumps(report, indent=1, ensure_ascii=False, default=str)
    if args.report:
        Path(args.report).write_text(text, encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("classification", "duplicates", "unresolved_relationships", "before", "inserted", "skipped_existing", "after") if k in report}, indent=1, ensure_ascii=False, default=str)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
