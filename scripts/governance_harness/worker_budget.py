"""CP-002 G0 governance harness worker — concurrent budget authorization attempt.

Run as a separate OS process so the process-local threading.RLock in budget_service
cannot serialise concurrent workers (models multi-worker deployment).
Prints one JSON line: {"granted": bool, ...}.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ap = argparse.ArgumentParser()
ap.add_argument("--mission-id", required=True)
ap.add_argument("--amount", type=float, required=True)
ap.add_argument("--start-at", type=float, required=True, help="epoch seconds to start the call")
ap.add_argument("--idem", default=None)
ap.add_argument("--widen", type=float, default=0.0,
                help="synthetic race-window widening: sleep after the read, before returning")
args = ap.parse_args()

import harness_common as H  # noqa: E402  (bootstraps sys.path/env and validates DB name)
from app.database import SessionLocal  # noqa: E402
from app.services import budget_service  # noqa: E402

if args.widen > 0:
    # Widen the TOCTOU window without changing logic: return the real read, then sleep.
    _orig_sum = budget_service._sum

    def _slow_sum(*a, **k):
        v = _orig_sum(*a, **k)
        time.sleep(args.widen)
        return v

    budget_service._sum = _slow_sum

delay = args.start_at - time.time()
if delay > 0:
    time.sleep(delay)

db = SessionLocal()
out = {"granted": False}
try:
    res = budget_service.authorize(db, args.mission_id, args.amount, idempotency_key=args.idem)
    out = {"granted": True, "reservation_id": res.get("id"), "status": res.get("status"),
           "estimated_usd": res.get("estimated_usd")}
except budget_service.BudgetDenied as e:
    out = {"granted": False, "denied": str(e)[:160]}
except Exception as e:  # noqa: BLE001
    out = {"granted": False, "error": repr(e)[:200]}
finally:
    db.close()

print(json.dumps(out))
