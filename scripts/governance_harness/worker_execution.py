"""CP-002 G4 harness worker (independent process) — claims a durable execution
intent and performs a mocked provider call with a provider-side effect ledger.

Modes:
  normal              claim -> dispatching -> provider effect (ledger) -> record executed
  crash_after_effect  claim -> dispatching -> provider effect -> os._exit(9) (no local persistence)
  timeout             claim -> dispatching -> provider timeout -> record uncertain

The provider ledger is a JSONL file keyed by provider_idempotency_key; providers
with native idempotency dedupe by the SAME key (executed=False on replay), which
lets the harness verify actual external side-effect counts independently of
local success flags.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ap = argparse.ArgumentParser()
ap.add_argument("--intent-id", default="")
ap.add_argument("--worker-id", default="g4-worker")
ap.add_argument("--ledger", default="")
ap.add_argument("--mode", choices=["normal", "crash_after_effect", "timeout"], default="normal")
ap.add_argument("--lease-seconds", type=int, default=60)
args = ap.parse_args()

import harness_common as H  # noqa: E402,F401
from app.database import SessionLocal  # noqa: E402
from app.services import execution_service, provider_capabilities  # noqa: E402


def _ledger_append(path: str, key: str, idempotent: bool):
    entries = []
    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entries.append(json.loads(line))
    executed = True
    if idempotent:
        executed = not any(e.get("key") == key and e.get("executed") for e in entries)
    rec = {"key": key, "executed": executed, "ts": datetime.utcnow().isoformat()}
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    return executed


db = SessionLocal()
if args.intent_id:
    intent = execution_service.claim_intent(
        db, args.intent_id, args.worker_id, lease_seconds=args.lease_seconds,
    )
else:
    intent = execution_service.claim_next_intent(
        db, args.worker_id, lease_seconds=args.lease_seconds,
    )
if intent is None:
    print(json.dumps({"claimed": False, "worker_id": args.worker_id}))
    raise SystemExit(0)

claimed_id = intent.id
token = intent.fencing_token
execution_service.mark_dispatching(db, claimed_id, args.worker_id, token)

idempotent = intent.provider_capability in (
    provider_capabilities.NATIVE_IDEMPOTENCY,
    provider_capabilities.SAFE_READ_ONLY_RETRY,
)
ledger = args.ledger or str(HERE / "g4_provider_ledger.jsonl")
key = intent.provider_idempotency_key
executed = _ledger_append(ledger, key, idempotent)

if args.mode == "crash_after_effect":
    os._exit(9)
if args.mode == "timeout":
    execution_service.record_execution_outcome(
        db, claimed_id, args.worker_id, token, state="uncertain",
        error="provider timeout (mocked)", outcome={"status": "uncertain"},
    )
    print(json.dumps({"claimed": True, "intent_id": claimed_id, "state": "uncertain",
                      "executed": executed, "worker_id": args.worker_id}))
    raise SystemExit(0)

done = execution_service.record_execution_outcome(
    db, claimed_id, args.worker_id, token, state="executed",
    result_payload={"provider": "mock", "executed": executed},
    outcome={"status": "completed", "cost_usd": 0.01},
    actual_cost_usd=0.01,
)
print(json.dumps({"claimed": True, "intent_id": claimed_id, "state": done.state,
                  "executed": executed, "worker_id": args.worker_id}))
