#!/usr/bin/env python3
"""Minimal, reproducible Nebius Token Factory smoke test for NVIDIA Nemotron.

Reads NEBIUS_API_KEY from the environment. Never writes the key to disk.
Writes a JSON evidence file with the request shape, latency and token usage.

Usage:
    python scripts/nebius_nemotron_smoke.py \
        --model nvidia/Nemotron-3_5-Lightning \
        --out evidence/nebius/nemotron-smoke.json
"""

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://api.tokenfactory.nebius.com/v1/"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="nvidia/Nemotron-3_5-Lightning")
    parser.add_argument("--prompt", default="Answer in one sentence: what does an approval gate protect in an AI agent workflow?")
    parser.add_argument("--max-tokens", type=int, default=128)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--out", default="evidence/nebius/nemotron-smoke.json")
    parser.add_argument("--list-models", action="store_true", help="List model IDs exposed by the endpoint and exit")
    args = parser.parse_args()

    api_key = os.getenv("NEBIUS_API_KEY", "").strip()
    if not api_key:
        print("NEBIUS_API_KEY is not set. Add it through the host's masked secret entry.", file=sys.stderr)
        return 2

    try:
        from openai import OpenAI
    except ImportError:
        print("The openai SDK is required (pip install openai).", file=sys.stderr)
        return 2

    client = OpenAI(api_key=api_key, base_url=BASE_URL, timeout=60)

    if args.list_models:
        for model in client.models.list().data:
            print(model.id)
        return 0

    started = time.perf_counter()
    response = client.chat.completions.create(
        model=args.model,
        messages=[{"role": "user", "content": args.prompt}],
        max_tokens=args.max_tokens,
        temperature=args.temperature,
    )
    latency_ms = int((time.perf_counter() - started) * 1000)

    output = response.choices[0].message.content or ""
    usage = response.usage
    record = {
        "schema": "conciencia.nebius.nemotron_smoke.v1",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider": "nebius",
        "service": "Token Factory",
        "base_url": BASE_URL,
        "model_requested": args.model,
        "model_returned": getattr(response, "model", None),
        "request": {
            "prompt": args.prompt,
            "max_tokens": args.max_tokens,
            "temperature": args.temperature,
        },
        "result": {
            "finish_reason": response.choices[0].finish_reason,
            "content": output,
            "content_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest(),
        },
        "usage": {
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "total_tokens": getattr(usage, "total_tokens", None),
        },
        "latency_ms": latency_ms,
        "secrets_in_record": False,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "model": record["model_returned"], "latency_ms": latency_ms, "out": str(out_path)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
