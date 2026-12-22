#!/usr/bin/env python3
"""Monitor local de tracking productivo (v6.5).

Integra sync_tracking_kv.py en un ciclo supervisado:
1) lee eventos (Cloudflare KV o archivo local),
2) sincroniza con Mission Control usando lock y estado persistente,
3) publica un resumen de salud (ultima sincronizacion, pendientes, errores).

No imprime credenciales. No envia datos a terceros distintos de Mission Control.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import sync_tracking_kv as sync

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]


def run_cycle(args: argparse.Namespace) -> dict:
    env_file = sync.load_env_file(sync.DEFAULT_ENV_FILE)
    state_path = pathlib.Path(args.state_file)
    auth_value = sync.load_sync_auth({}, env_file, pathlib.Path(args.token_file))
    base_url = args.base_url or sync.env_or_file("MISSION_CONTROL_URL", env_file, "http://127.0.0.1:8000") or "http://127.0.0.1:8000"

    source_error = None
    try:
        if args.input:
            incoming = sync.load_input_file(pathlib.Path(args.input))
        else:
            incoming = sync.fetch_from_kv(env_file)
    except Exception as exc:  # se registra sin credenciales
        source_error = f"{type(exc).__name__}: {exc}"
        incoming = []

    if source_error:
        store = sync.StateStore(state_path)
        state = sync.default_state()
        state.update(store.load())
        state["last_attempt_at"] = sync.utc_now()
        state["last_error"] = f"source_error: {source_error}"
        state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
        store.save(state)
        result = {"ok": False, "error": "source", "detail": source_error}
    else:
        result = sync.run_sync(
            base_url=base_url,
            auth_value=auth_value,
            events=incoming,
            state_path=state_path,
            lock_path=pathlib.Path(args.lock_file),
            skip_test=not args.include_test,
            dry_run=args.dry_run,
        )

    health = sync.health_from_state(state_path)
    return {
        "at": sync.utc_now(),
        "sync": result,
        "health": health,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Monitor local del tracking productivo v6.5")
    ap.add_argument("--once", action="store_true", help="Ejecuta un ciclo")
    ap.add_argument("--loop", action="store_true", help="Ejecuta ciclos continuos")
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--input", help="Archivo JSON local de eventos (si no se usa KV)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--include-test", action="store_true")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--state-file", default=str(sync.DEFAULT_STATE))
    ap.add_argument("--lock-file", default=str(sync.DEFAULT_LOCK))
    ap.add_argument("--token-file", default=str(sync.DEFAULT_TOKEN_FILE))
    args = ap.parse_args(argv)

    if args.loop:
        while True:
            result = run_cycle(args)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            time.sleep(args.interval)
        return 0

    result = run_cycle(args)
    print(json.dumps(result, ensure_ascii=False))
    ok = bool(result.get("sync", {}).get("ok")) or bool(result.get("sync", {}).get("skipped"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
