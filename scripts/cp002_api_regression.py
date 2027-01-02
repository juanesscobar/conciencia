"""CP-002 P0 — API regression against the isolated staging database.

Runs the FastAPI app in-process with TestClient against DATABASE_URL (staging),
authenticates as the existing admin user, and checks that the missions list, a
mission detail, costs summary and economics agree with the database.

Usage:
  DATABASE_URL=postgresql://.../mc_staging_cp002 python scripts/cp002_api_regression.py --report out.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models.mission import Mission  # noqa: E402
from app.models.cost_record import CostRecord  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.auth import create_access_token  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=None)
    args = ap.parse_args()

    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql") or not ("staging" in url or "cp002" in url):
        print(f"Refusing non-staging DATABASE_URL: {url.rsplit('/',1)[-1]}", file=sys.stderr)
        return 2
    dbname = url.rsplit("/", 1)[-1].split("?")[0]

    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == "admin").first() or db.query(User).first()
        if not admin:
            print("no user found in staging", file=sys.stderr)
            return 3
        token = create_access_token(admin.id)
        headers = {"Authorization": f"Bearer {token}"}
        db_missions = db.query(Mission).count()
        db_costs = db.query(CostRecord).count()
        db_cost_sum = round(sum(float(c.cost_usd or 0) for c in db.query(CostRecord).all()), 6)
        first_hist = db.query(Mission).filter(Mission.status != "cancelled").order_by(Mission.created_at.asc()).first()
    finally:
        db.close()

    client = TestClient(app)
    checks = []

    def check(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    r = client.get("/health")
    check("health", r.status_code == 200 and r.json().get("status") == "healthy", {"status": r.status_code, "body": r.json()})

    r = client.get("/api/v1/missions/", params={"limit": 200}, headers=headers)
    body = r.json() if r.status_code == 200 else None
    api_count = len(body) if isinstance(body, list) else None
    check("missions_list", r.status_code == 200 and api_count == db_missions,
          {"status": r.status_code, "api_count": api_count, "db_count": db_missions})

    if first_hist:
        r = client.get(f"/api/v1/missions/{first_hist.id}", headers=headers)
        check("mission_detail", r.status_code == 200 and str(r.json().get("id")) == str(first_hist.id),
              {"status": r.status_code, "mission_id": str(first_hist.id)})
    else:
        check("mission_detail", False, {"reason": "no mission to fetch"})

    r = client.get("/api/v1/costs/summary", headers=headers)
    cs = r.json() if r.status_code == 200 else {}
    check("costs_summary",
          r.status_code == 200 and cs.get("records") == db_costs and abs(float(cs.get("total_usd", -1)) - db_cost_sum) < 1e-6,
          {"status": r.status_code, "api_records": cs.get("records"), "db_records": db_costs,
           "api_total_usd": cs.get("total_usd"), "db_total_usd": db_cost_sum})

    r = client.get("/api/v1/economics/", params={"days": 365}, headers=headers)
    econ = r.json() if r.status_code == 200 else {}
    check("economics", r.status_code == 200 and econ.get("missions_count") == db_missions,
          {"status": r.status_code, "missions_count": econ.get("missions_count"), "db_count": db_missions})

    r = client.get("/api/v1/costs/records", params={"limit": 5}, headers=headers)
    recs = r.json() if r.status_code == 200 else []
    has_new_fields = bool(recs) and all("dedupe_hash" in x and "provenance" in x for x in recs)
    check("costs_records_new_fields", r.status_code == 200 and has_new_fields,
          {"status": r.status_code, "sample_keys": sorted(recs[0].keys()) if recs else []})

    out = {"database": dbname, "checks": checks,
           "passed": sum(1 for c in checks if c["ok"]), "total": len(checks),
           "all_ok": all(c["ok"] for c in checks)}
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if args.report:
        Path(args.report).write_text(text, encoding="utf-8")
    print(text)
    return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
