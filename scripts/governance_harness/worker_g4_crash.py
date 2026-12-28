"""CP-002 G4 governance harness worker — simulates a worker crash on an
outbox execution intent (durable intent created by authorization consumption).

mode=before : claim the intent, then crash before dispatching (no external call).
mode=after  : claim, mark dispatching, perform the mocked external side effect
              (marker file), then crash before persisting the outcome.
Exit code 9 = simulated crash.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ap = argparse.ArgumentParser()
ap.add_argument("--mode", choices=["before", "after"], required=True)
ap.add_argument("--intent-id", required=True)
ap.add_argument("--marker", default="")
args = ap.parse_args()

import harness_common as H  # noqa: E402,F401
from app.database import SessionLocal  # noqa: E402
from app.services import execution_service  # noqa: E402

db = SessionLocal()
intent = execution_service.claim_intent(db, args.intent_id, f"crash-worker-{args.mode}",
                                        lease_seconds=60)
if args.mode == "before":
    os._exit(9)

execution_service.mark_dispatching(db, args.intent_id, f"crash-worker-{args.mode}",
                                   intent.fencing_token)
if args.marker:
    with open(args.marker, "a", encoding="utf-8") as fh:
        fh.write("external-effect-happened\n")
os._exit(9)
