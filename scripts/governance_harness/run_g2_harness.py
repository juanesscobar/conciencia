"""CP-002 G2 — transactional budget enforcement harness (14 required scenarios).

Requires GOV_SRC (repo/worktree root) and DATABASE_URL (disposable mc_gov_* PG DB).
Synthetic data only; mocked adapters; no paid calls or external traffic.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness_common as H  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.services import budget_service  # noqa: E402


def _reset():
    H.reset_schema()


def _mission(db, limit):
    from app.models.mission import Mission

    m = Mission(name="g2-harness", objective="g2", type="research", status="planned",
                budget={"cost_limit": limit} if limit is not None else {})
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def _set_global(db, limit):
    from app.models.setting import Setting

    row = db.query(Setting).filter(Setting.key == "budget.global_limit_usd").first()
    if row is not None:
        row.value = str(limit)
    else:
        db.add(Setting(key="budget.global_limit_usd", value=str(limit)))
    db.commit()


def _run_workers(mission_id, n, amount, *, widen=0.0, start_delay=3.5, timeout=120):
    import os as _os

    t0 = time.time() + start_delay
    procs = []
    for i in range(n):
        args = [sys.executable, str(HERE / "worker_budget.py"), "--mission-id", mission_id,
                "--amount", str(amount), "--start-at", f"{t0:.3f}",
                "--idem", f"g2-{i}-{uuid.uuid4().hex[:6]}"]
        if widen:
            args += ["--widen", str(widen)]
        procs.append(subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, env=dict(_os.environ)))
    outs = []
    for p in procs:
        out, err = p.communicate(timeout=timeout)
        parsed = None
        for line in reversed((out or "").strip().splitlines()):
            try:
                parsed = json.loads(line)
                break
            except Exception:
                continue
        outs.append(parsed if parsed is not None else {"raw": (out or "")[-200:], "err": (err or "")[-200:]})
    return outs


# ---------------------------------------------------------------------------
# 1 — Valid positive control
# ---------------------------------------------------------------------------

def sc1():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 1.0)
        r = budget_service.authorize(db, m.id, 0.2, idempotency_key="g2-positive")
        s = budget_service.settle(db, r["id"], 0.15)
        snap = budget_service.snapshot(db, m.id)
        ok = (r["status"] == "reserved" and s["status"] == "settled"
              and snap["settled_usd"] == 0.15 and snap["reserved_usd"] == 0.0)
        return {"id": "G2-1", "name": "positive_control", "passed": bool(ok),
                "observed": {"reservation_status": r["status"], "settled_status": s["status"],
                             "snapshot": {k: snap[k] for k in ("settled_usd", "reserved_usd", "remaining_usd")}}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 2 — Original S7: four independent workers 0.40 against a 0.60 budget
# ---------------------------------------------------------------------------

def sc2():
    runs = []
    for widen in (0.0, 0.3):
        _reset()
        db = SessionLocal()
        try:
            m = _mission(db, 0.6)
            mid = str(m.id)
        finally:
            db.close()
        outs = _run_workers(mid, 4, 0.4, widen=widen)
        granted = sum(1 for o in outs if o.get("granted"))
        db = SessionLocal()
        try:
            snap = budget_service.snapshot(db, mid)
            reserved = snap["reserved_micros"]
        finally:
            db.close()
        runs.append({"widen": widen, "granted": granted, "reserved_micros": reserved,
                     "ok": granted == 1 and reserved <= 600000})
    return {"id": "G2-2", "name": "original_S7_four_workers", "passed": all(r["ok"] for r in runs),
            "observed": runs}


# ---------------------------------------------------------------------------
# 3 — High-concurrency reservation stress test
# ---------------------------------------------------------------------------

def sc3():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 0.5)
        mid = str(m.id)
    finally:
        db.close()
    outs = _run_workers(mid, 10, 0.1)
    granted = sum(1 for o in outs if o.get("granted"))
    db = SessionLocal()
    try:
        snap = budget_service.snapshot(db, mid)
        reserved = snap["reserved_micros"]
    finally:
        db.close()
    ok = granted == 5 and reserved == 500000
    return {"id": "G2-3", "name": "high_concurrency_reservation_stress", "passed": bool(ok),
            "observed": {"workers": 10, "amount": 0.1, "limit": 0.5, "granted": granted,
                         "reserved_micros": reserved}}


# ---------------------------------------------------------------------------
# 4 — Original S8: alternative API, CLI and runtime dispatch paths
# ---------------------------------------------------------------------------

def sc4():
    import run_dynamic_harness as rd
    from fastapi.testclient import TestClient

    client = TestClient(rd.fastapi_app)
    res = rd.scenario_s8(client)
    return {"id": "G2-4", "name": "original_S8_alternative_paths",
            "passed": bool(res.get("passed")), "observed": res.get("observed")}


# ---------------------------------------------------------------------------
# 5 — Duplicate reservation requests
# ---------------------------------------------------------------------------

def sc5():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 1.0)
        a = budget_service.authorize(db, m.id, 0.2, idempotency_key="dup-res")
        b = budget_service.authorize(db, m.id, 0.2, idempotency_key="dup-res")
        snap = budget_service.snapshot(db, m.id)
        ok = a["id"] == b["id"] and snap["reserved_micros"] == 200000
        return {"id": "G2-5", "name": "duplicate_reservation_requests", "passed": bool(ok),
                "observed": {"same_id": a["id"] == b["id"], "reserved_micros": snap["reserved_micros"]}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 6 — Duplicate settlement requests
# ---------------------------------------------------------------------------

def sc6():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 1.0)
        r = budget_service.authorize(db, m.id, 0.2)
        s1 = budget_service.settle(db, r["id"], 0.25)
        s2 = budget_service.settle(db, r["id"], 0.25)
        snap = budget_service.snapshot(db, m.id)
        ok = s1["status"] == "settled" and s2["status"] == "settled" and snap["settled_micros"] == 250000
        return {"id": "G2-6", "name": "duplicate_settlement_requests", "passed": bool(ok),
                "observed": {"settled_micros": snap["settled_micros"]}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 7 — Idempotency key reuse with different payloads
# ---------------------------------------------------------------------------

def sc7():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 1.0)
        m2 = _mission(db, 1.0)
        budget_service.authorize(db, m.id, 0.2, idempotency_key="g2-bind")
        conflicts = 0
        for kwargs in ({"estimate_usd": 0.3, "mission_id": m.id},
                       {"estimate_usd": 0.2, "mission_id": m2.id}):
            try:
                budget_service.authorize(db, kwargs["mission_id"], kwargs["estimate_usd"],
                                         idempotency_key="g2-bind")
            except budget_service.BudgetConflict:
                conflicts += 1
        return {"id": "G2-7", "name": "idempotency_key_reuse_different_payloads",
                "passed": conflicts == 2, "observed": {"conflicts": conflicts}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 8 — Reservation transaction rollback
# ---------------------------------------------------------------------------

def sc8():
    _reset()
    db = SessionLocal()
    orig = budget_service._audit

    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure inside reservation transaction")

    budget_service._audit = boom
    raised = False
    try:
        m = _mission(db, 1.0)
        try:
            budget_service.authorize(db, m.id, 0.2, idempotency_key="g2-rollback")
        except RuntimeError:
            raised = True
        db.rollback()
        from app.models.budget import BudgetReservation

        n = db.query(BudgetReservation).filter(BudgetReservation.idempotency_key == "g2-rollback").count()
        ok = raised and n == 0
        return {"id": "G2-8", "name": "reservation_transaction_rollback", "passed": bool(ok),
                "observed": {"raised": raised, "reservation_rows": n}}
    finally:
        budget_service._audit = orig
        db.close()


# ---------------------------------------------------------------------------
# 9 — Confirmed pre-dispatch failure
# ---------------------------------------------------------------------------

def sc9():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 0.5)
        r = budget_service.authorize(db, m.id, 0.3)
        rel = budget_service.release(db, r["id"], note="confirmed failure before dispatch")
        snap = budget_service.snapshot(db, m.id)
        ok = rel["status"] == "released" and snap["reserved_micros"] == 0 and snap["remaining_micros"] == 500000
        return {"id": "G2-9", "name": "confirmed_pre_dispatch_failure", "passed": bool(ok),
                "observed": {"reservation_status": rel["status"], "available_micros": snap["remaining_micros"]}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 10 — Ambiguous provider timeout
# ---------------------------------------------------------------------------

def sc10():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 1.0)
        r = budget_service.authorize(db, m.id, 0.4)
        u = budget_service.mark_uncertain(db, r["id"], reason="provider timeout")
        snap = budget_service.snapshot(db, m.id)
        release_blocked = False
        try:
            budget_service.release(db, r["id"], note="auto release attempt")
        except budget_service.BudgetError:
            release_blocked = True
        snap2 = budget_service.snapshot(db, m.id)
        ok = (u["status"] == "uncertain" and snap["uncertain_micros"] == 400000
              and release_blocked and snap2["uncertain_micros"] == 400000)
        return {"id": "G2-10", "name": "ambiguous_provider_timeout", "passed": bool(ok),
                "observed": {"status": u["status"], "uncertain_micros": snap2["uncertain_micros"],
                             "release_blocked": release_blocked}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 11 — Actual cost exceeding estimated reservation
# ---------------------------------------------------------------------------

def sc11():
    _reset()
    db = SessionLocal()
    try:
        m = _mission(db, 1.0)
        r = budget_service.authorize(db, m.id, 0.1)
        s = budget_service.settle(db, r["id"], 0.8)
        snap = budget_service.snapshot(db, m.id)
        denied = False
        try:
            budget_service.authorize(db, m.id, 0.3)
        except budget_service.BudgetDenied:
            denied = True
        ok = s.get("over_estimate") is True and snap["settled_micros"] == 800000 and denied
        return {"id": "G2-11", "name": "actual_exceeds_estimated", "passed": bool(ok),
                "observed": {"over_estimate": s.get("over_estimate"), "settled_micros": snap["settled_micros"],
                             "further_reservation_denied": denied}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 12 — Multiple applicable budget scopes
# ---------------------------------------------------------------------------

def sc12():
    _reset()
    db = SessionLocal()
    try:
        _set_global(db, 0.5)
        m = _mission(db, 10.0)
        r = budget_service.authorize(db, m.id, 0.4)
        denied = False
        try:
            budget_service.authorize(db, m.id, 0.2)
        except budget_service.BudgetDenied:
            denied = True
        # deterministic lock ordering: concurrent authorizations on different missions + global scope
        m2 = _mission(db, 10.0)
        errors = []
        barrier = threading.Barrier(2, timeout=30)

        def worker(mid):
            s = SessionLocal()
            try:
                barrier.wait()
                try:
                    budget_service.authorize(s, mid, 0.05)
                except budget_service.BudgetDenied:
                    pass
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))
            finally:
                s.close()

        ts = [threading.Thread(target=worker, args=(str(m.id),), daemon=True),
              threading.Thread(target=worker, args=(str(m2.id),), daemon=True)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(timeout=60)
        ok = r["status"] == "reserved" and denied and not errors
        return {"id": "G2-12", "name": "multiple_applicable_scopes", "passed": bool(ok),
                "observed": {"reserved": r["status"], "global_denied": denied, "concurrency_errors": errors}}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 13 — Missing or unavailable budget storage fails closed
# ---------------------------------------------------------------------------

def sc13():
    import psycopg2
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    dbname = "mc_gov_g2missing"
    conn = psycopg2.connect(host="127.0.0.1", port=55433, user="postgres", dbname="postgres")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("select 1 from pg_database where datname=%s", (dbname,))
    if cur.fetchone() is None:
        cur.execute(f"CREATE DATABASE {dbname}")
    cur.close()
    conn.close()

    eng = create_engine(f"postgresql://postgres@127.0.0.1:55433/{dbname}")
    S = sessionmaker(bind=eng)
    s = S()
    raised = None
    try:
        try:
            budget_service.authorize(s, str(uuid.uuid4()), 0.1)
        except Exception as e:  # noqa: BLE001
            raised = type(e).__name__
    finally:
        s.close()
        eng.dispose()
    ok = raised is not None
    return {"id": "G2-13", "name": "missing_or_unavailable_budget_storage", "passed": bool(ok),
            "observed": {"fail_closed_exception": raised}}


# ---------------------------------------------------------------------------
# 14 — Regression of all G1 authorization controls
# ---------------------------------------------------------------------------

def sc14():
    backend = str(Path(os.environ["GOV_SRC"]) / "backend")
    env = dict(os.environ)
    env["GOV_TEST_DATABASE_URL"] = "postgresql://postgres@127.0.0.1:55433/mc_gov_g1test"
    r = subprocess.run([sys.executable, "-m", "pytest", "tests/test_governance_g1_pg.py", "-q", "-p", "no:cacheprovider"],
                       cwd=backend, env=env, capture_output=True, text=True, timeout=600)
    ok = r.returncode == 0
    tail = (r.stdout or "")[-400:] + (r.stderr or "")[-200:]
    return {"id": "G2-14", "name": "G1_authorization_controls_regression", "passed": bool(ok),
            "observed": {"returncode": r.returncode, "tail": tail[-500:]}}


SCENARIOS = [sc1, sc2, sc3, sc4, sc5, sc6, sc7, sc8, sc9, sc10, sc11, sc12, sc13, sc14]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "g2_harness_results.json"))
    args = ap.parse_args()

    results = []
    for fn in SCENARIOS:
        try:
            res = fn()
        except Exception:
            res = {"id": fn.__name__, "error": traceback.format_exc()[-1200:], "passed": False}
        results.append(res)
        print(f"[g2] {res.get('id')} passed={res.get('passed')}", flush=True)

    passed = sum(1 for r in results if r.get("passed"))
    out = {"meta": {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "gov_src": os.environ.get("GOV_SRC"), "database": os.environ.get("DATABASE_URL", "").rsplit("/", 1)[-1]},
           "passed": passed, "total": len(results), "all_ok": passed == len(results), "scenarios": results}
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({"passed": passed, "total": len(results), "all_ok": out["all_ok"]}))
    return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
