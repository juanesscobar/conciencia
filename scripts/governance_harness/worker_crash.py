"""CP-002 G0 governance harness worker — simulates a worker crash before/after mocked
external execution, to prove absence of crash recovery / reservation reaper.

mode=before : crash after budget authorize + mission status running, before any dispatch.
mode=after  : crash inside the mocked external dispatch (writes a marker file first).
Exit code 9 is the simulated crash.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ap = argparse.ArgumentParser()
ap.add_argument("--mode", choices=["before", "after"], required=True)
ap.add_argument("--mission-id", required=True)
ap.add_argument("--marker", default="")
args = ap.parse_args()

import harness_common as H  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.services import mission_service  # noqa: E402

if args.mode == "before":
    # Crash right when the workflow engine is called (after reservation + status running).
    def _crash(*_a, **_k):
        os._exit(9)
    mission_service.workflow_engine.execute_workflow = _crash
else:
    from app.adapters.registry import get_adapter

    adapter = get_adapter("generic")

    def _crash_dispatch(identity, task, context=None):
        if args.marker:
            with open(args.marker, "a", encoding="utf-8") as fh:
                fh.write("external-effect-happened\n")
        os._exit(9)

    adapter.dispatch_task = _crash_dispatch

db = SessionLocal()
from app.models.mission import Mission  # noqa: E402

m = db.query(Mission).filter(Mission.id == args.mission_id).first()
mission_service.run_mission(db, m)
