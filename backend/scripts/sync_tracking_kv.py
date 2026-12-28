#!/usr/bin/env python3
"""Sincronizacion productiva de eventos de tracking: Cloudflare KV -> Mission Control.

Seguridad y operacion:
- La credencial de Mission Control se envia en el header X-Sync-Token, nunca en logs.
- El cliente de Cloudflare KV usa Authorization: Bearer y no imprime el valor.
- Se apoya en UNIQUE(event_id) del endpoint de ingesta para deduplicar (race-safe).
- Excluye eventos TEST antes de enviarlos a produccion.
- Guarda estado persistente: ultima sincronizacion exitosa, pendientes, errores y reintentos.
- Usa lock exclusivo para evitar ejecuciones simultaneas.
- Un fallo de red/5xx deja los eventos en pending_events para el siguiente ciclo.
- Un 401/403 se reporta como auth_error sin reintentar en bucle.

Uso:
    python sync_tracking_kv.py --once
    python sync_tracking_kv.py --once --input events.json
    python sync_tracking_kv.py --loop --interval 300
    python sync_tracking_kv.py --health
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Iterable

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_STATE = BACKEND_DIR / ".tracking_sync_state.json"
DEFAULT_LOCK = BACKEND_DIR / ".tracking_sync.lock"
DEFAULT_TOKEN_FILE = BACKEND_DIR / ".tracking_sync_token"
DEFAULT_ENV_FILE = BACKEND_DIR / ".env"
ALLOWED_TYPES = {
    "landing_view", "wa_click", "lead_submitted", "qualified",
    "quote_sent", "reservation_paid", "sale_confirmed",
}
TEST_PREFIXES = ("MC-TEST", "MC-V64SMOKE", "MC-SMOKE")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def load_env_file(path: pathlib.Path) -> dict[str, str]:
    """Lee KEY=VALUE simple; nunca registra valores."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                values[key] = value
    except OSError:
        return {}
    return values


def env_or_file(name: str, env_file: dict[str, str], default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is not None and value != "":
        return value.strip()
    value = env_file.get(name)
    if value is not None and value != "":
        return value.strip()
    return default


def load_sync_auth(state: dict[str, Any], env_file: dict[str, str], token_file: pathlib.Path) -> str | None:
    env_value = os.environ.get("TRACKING_SYNC_TOKEN")
    if env_value:
        return env_value.strip()
    file_env = env_file.get("TRACKING_SYNC_TOKEN")
    if file_env:
        return file_env.strip()
    try:
        if token_file.exists():
            value = token_file.read_text(encoding="utf-8").strip()
            if value:
                return value
    except OSError:
        pass
    return None


def is_test_event(event: dict[str, Any]) -> bool:
    metadata = event.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    if metadata.get("test") is True or metadata.get("smoke") is True:
        return True
    ref = str(event.get("ref") or "")
    return any(ref.startswith(prefix) for prefix in TEST_PREFIXES)


def valid_shape(event: Any) -> bool:
    return (
        isinstance(event, dict)
        and isinstance(event.get("event_id"), str)
        and 0 < len(event["event_id"]) <= 80
        and event.get("type") in ALLOWED_TYPES
    )


def flatten_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        out: list[dict[str, Any]] = []
        for item in payload:
            out.extend(flatten_payload(item))
        return out
    if isinstance(payload, dict):
        if isinstance(payload.get("events"), list):
            return flatten_payload(payload["events"])
        if "event_id" in payload:
            return [payload]
    return []


def load_input_file(path: pathlib.Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return flatten_payload(payload)


class CloudflareKVSource:
    """Cliente minimo de Cloudflare KV API v4."""
    def __init__(self, account_id: str, namespace_id: str, auth_value: str, base_url: str = "https://api.cloudflare.com/client/v4", timeout: int = 20):
        self.account_id = account_id
        self.namespace_id = namespace_id
        self.auth_value = auth_value
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        url = f"{self.base_url}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {self.auth_value}",
            "Accept": "application/json",
            "User-Agent": "conciencia-tracking-sync/1.0",
        })
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    def list_keys(self) -> list[str]:
        keys: list[str] = []
        cursor = None
        for _ in range(100):
            params: dict[str, Any] = {"limit": 1000}
            if cursor:
                params["cursor"] = cursor
            raw = self._get(
                f"/accounts/{self.account_id}/storage/kv/namespaces/{self.namespace_id}/keys",
                params=params,
            )
            body = json.loads(raw.decode("utf-8"))
            for item in body.get("result") or []:
                name = item.get("name") if isinstance(item, dict) else None
                if name:
                    keys.append(name)
            info = body.get("result_info") or {}
            cursor = info.get("cursor")
            if not cursor or not info.get("count"):
                break
        return keys

    def read_key(self, key: str) -> list[dict[str, Any]]:
        quoted = urllib.parse.quote(key, safe="")
        raw = self._get(
            f"/accounts/{self.account_id}/storage/kv/namespaces/{self.namespace_id}/values/{quoted}"
        )
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return []
        return flatten_payload(payload)

    def fetch_events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for key in self.list_keys():
            try:
                events.extend(self.read_key(key))
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    raise
                continue
        return events


class StateStore:
    def __init__(self, path: pathlib.Path):
        self.path = path

    def load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, json.JSONDecodeError):
                pass
        return {}

    def save(self, state: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)


class SyncLock:
    def __init__(self, path: pathlib.Path, stale_seconds: int = 900):
        self.path = path
        self.stale_seconds = stale_seconds
        self.acquired = False

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if self.path.exists():
                age = time.time() - self.path.stat().st_mtime
                if age <= self.stale_seconds:
                    return False
                self.path.unlink(missing_ok=True)
            fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"pid": os.getpid(), "started_at": utc_now()}))
            self.acquired = True
            return True
        except OSError:
            return False

    def release(self) -> None:
        if self.acquired:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
            self.acquired = False


def post_events(base_url: str, auth_value: str, events: list[dict[str, Any]], timeout: int = 20) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/api/v1/tracking/ingest"
    body = json.dumps({"events": events}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Sync-Token": auth_value,
        "User-Agent": "conciencia-tracking-sync/1.0",
    }, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
        return json.loads(raw) if raw.strip() else {}


def send_with_retries(base_url: str, auth_value: str, events: list[dict[str, Any]], *, attempts: int = 3, timeout: int = 20, backoff_seconds: float = 1.0) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return post_events(base_url, auth_value, events, timeout=timeout)
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (401, 403):
                raise SyncAuthError(f"HTTP {exc.code} autenticacion rechazada") from None
            if exc.code < 500 and exc.code != 429:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
        if attempt < attempts:
            time.sleep(backoff_seconds * (2 ** (attempt - 1)))
    raise SyncTransientError(f"fallo tras {attempts} intentos: {type(last_error).__name__}") from None


class SyncError(RuntimeError):
    pass


class SyncAuthError(SyncError):
    pass


class SyncTransientError(SyncError):
    pass


def default_state() -> dict[str, Any]:
    return {
        "version": 1,
        "last_attempt_at": None,
        "last_success_at": None,
        "last_error": None,
        "consecutive_failures": 0,
        "pending_events": [],
        "pending_count": 0,
        "last_batch": {"sent": 0, "inserted": 0, "duplicates": 0, "rejected": 0, "test_skipped": 0},
        "totals": {"inserted": 0, "duplicates": 0, "rejected": 0, "test_skipped": 0},
        "auth": {"last_ok_at": None, "last_error": None},
    }


def merge_pending(pending: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    merged: list[dict[str, Any]] = []
    for event in list(pending) + list(incoming):
        if not valid_shape(event):
            continue
        eid = event["event_id"]
        if eid in seen:
            continue
        seen.add(eid)
        merged.append(event)
    return merged


def run_sync(
    *,
    base_url: str,
    auth_value: str | None,
    events: Iterable[dict[str, Any]] | None = None,
    state_path: pathlib.Path = DEFAULT_STATE,
    lock_path: pathlib.Path = DEFAULT_LOCK,
    skip_test: bool = True,
    dry_run: bool = False,
    batch_size: int = 100,
    attempts: int = 3,
) -> dict[str, Any]:
    """Ejecuta un ciclo de sincronizacion. El lock cubre todo el ciclo."""
    store = StateStore(state_path)
    lock = SyncLock(lock_path)
    if not lock.acquire():
        return {"ok": False, "skipped": True, "reason": "sync_already_running", "state_path": str(state_path)}
    try:
        state = default_state()
        state.update(store.load())
        state["pending_events"] = list(state.get("pending_events") or [])
        state["totals"] = dict(default_state()["totals"], **(state.get("totals") or {}))
        state["last_batch"] = dict(default_state()["last_batch"])
        state["auth"] = dict(default_state()["auth"], **(state.get("auth") or {}))
        state["last_attempt_at"] = utc_now()

        incoming: list[dict[str, Any]] = []
        for item in events or []:
            if valid_shape(item):
                incoming.append(item)
        if skip_test:
            test_count = sum(1 for item in incoming if is_test_event(item))
            incoming = [item for item in incoming if not is_test_event(item)]
        else:
            test_count = 0

        pending = merge_pending(state["pending_events"], incoming)
        state["last_batch"]["test_skipped"] = test_count
        state["totals"]["test_skipped"] = int(state["totals"].get("test_skipped") or 0) + test_count

        if dry_run:
            state["pending_count"] = len(pending)
            state["pending_events"] = pending[:5000]
            store.save(state)
            return {
                "ok": True, "dry_run": True, "would_send": len(pending),
                "test_skipped": test_count, "pending_count": len(pending),
            }

        if not auth_value:
            err = "sync_auth_missing"
            state["last_error"] = err
            state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
            state["pending_events"] = pending[:5000]
            state["pending_count"] = len(state["pending_events"])
            state["auth"]["last_error"] = err
            store.save(state)
            return {"ok": False, "error": err, "pending_count": len(state["pending_events"])}

        sent = inserted = duplicates = rejected = 0
        unsent: list[dict[str, Any]] = []
        try:
            for idx in range(0, len(pending), batch_size):
                batch = pending[idx:idx + batch_size]
                result = send_with_retries(base_url, auth_value, batch, attempts=attempts)
                sent += len(batch)
                inserted += int(result.get("inserted") or 0)
                duplicates += int(result.get("duplicates") or 0)
                rejected += len(result.get("rejected") or [])
            state["last_success_at"] = utc_now()
            state["last_error"] = None
            state["consecutive_failures"] = 0
            state["pending_events"] = []
            state["pending_count"] = 0
            state["auth"]["last_ok_at"] = state["last_success_at"]
            state["auth"]["last_error"] = None
            state["last_batch"] = {
                "sent": sent, "inserted": inserted, "duplicates": duplicates,
                "rejected": rejected, "test_skipped": test_count,
            }
            state["totals"]["inserted"] = int(state["totals"].get("inserted") or 0) + inserted
            state["totals"]["duplicates"] = int(state["totals"].get("duplicates") or 0) + duplicates
            state["totals"]["rejected"] = int(state["totals"].get("rejected") or 0) + rejected
            store.save(state)
            return {
                "ok": True, "sent": sent, "inserted": inserted, "duplicates": duplicates,
                "rejected": rejected, "test_skipped": test_count, "pending_count": 0,
                "last_success_at": state["last_success_at"],
            }
        except SyncAuthError as exc:
            state["last_error"] = str(exc)
            state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
            state["auth"]["last_error"] = str(exc)
            state["pending_events"] = (unsent + pending[sent:])[:5000]
            state["pending_count"] = len(state["pending_events"])
            store.save(state)
            return {"ok": False, "error": "auth_rejected", "detail": str(exc),
                    "pending_count": state["pending_count"], "auth_required": True}
        except (SyncTransientError, urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            detail = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else str(exc)
            state["last_error"] = detail
            state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
            state["pending_events"] = (unsent + pending[sent:])[:5000]
            state["pending_count"] = len(state["pending_events"])
            store.save(state)
            return {"ok": False, "error": "transient", "detail": detail,
                    "pending_count": state["pending_count"]}
    finally:
        lock.release()


def health_from_state(state_path: pathlib.Path = DEFAULT_STATE, max_age_seconds: int = 10800) -> dict[str, Any]:
    state = StateStore(state_path).load()
    last_success = state.get("last_success_at")
    parsed = parse_iso(last_success)
    age = None
    stale = True
    if parsed:
        age = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())
        stale = age > max_age_seconds
    pending_count = int(state.get("pending_count") or len(state.get("pending_events") or []))
    return {
        "file": str(state_path),
        "last_attempt_at": state.get("last_attempt_at"),
        "last_success_at": last_success,
        "last_success_age_seconds": round(age, 1) if age is not None else None,
        "stale": stale,
        "pending_count": pending_count,
        "last_error": state.get("last_error"),
        "consecutive_failures": state.get("consecutive_failures", 0),
        "auth": state.get("auth") or {},
        "last_batch": state.get("last_batch") or {},
        "totals": state.get("totals") or {},
        "healthy": bool(parsed and not stale and pending_count == 0 and not state.get("last_error")),
    }


def fetch_from_kv(env_file: dict[str, str], timeout: int = 20) -> list[dict[str, Any]]:
    account_id = env_or_file("CF_ACCOUNT_ID", env_file)
    namespace_id = env_or_file("CF_KV_NAMESPACE_ID", env_file)
    auth_value = env_or_file("CF_API_TOKEN", env_file)
    base_url = env_or_file("CF_API_BASE_URL", env_file, "https://api.cloudflare.com/client/v4") or ""
    if not account_id or not namespace_id or not auth_value:
        raise SyncError("CF_ACCOUNT_ID, CF_KV_NAMESPACE_ID y CF_API_TOKEN son requeridos para leer KV")
    return CloudflareKVSource(account_id, namespace_id, auth_value, base_url, timeout=timeout).fetch_events()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sync Cloudflare KV tracking events -> Mission Control")
    ap.add_argument("--once", action="store_true", help="Ejecuta un ciclo y termina")
    ap.add_argument("--loop", action="store_true", help="Ejecuta ciclos continuos")
    ap.add_argument("--interval", type=int, default=300, help="Segundos entre ciclos en --loop")
    ap.add_argument("--input", help="Archivo JSON local con eventos (modo file)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--health", action="store_true", help="Muestra estado persistido")
    ap.add_argument("--include-test", dest="skip_test", action="store_false", help="No excluir eventos TEST en el envio")
    ap.set_defaults(skip_test=True)
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--state-file", default=str(DEFAULT_STATE))
    ap.add_argument("--lock-file", default=str(DEFAULT_LOCK))
    ap.add_argument("--token-file", default=str(DEFAULT_TOKEN_FILE))
    args = ap.parse_args(argv)

    state_path = pathlib.Path(args.state_file)
    lock_path = pathlib.Path(args.lock_file)
    token_file = pathlib.Path(args.token_file)
    env_file = load_env_file(DEFAULT_ENV_FILE)
    base_url = args.base_url or env_or_file("MISSION_CONTROL_URL", env_file, "http://127.0.0.1:8000") or "http://127.0.0.1:8000"

    if args.health:
        health = health_from_state(state_path)
        print(json.dumps(health, indent=2, ensure_ascii=False))
        return 0 if health.get("healthy") else 1

    def cycle() -> int:
        auth_value = load_sync_auth({}, env_file, token_file)
        try:
            if args.input:
                incoming = load_input_file(pathlib.Path(args.input))
            else:
                incoming = fetch_from_kv(env_file)
        except (SyncError, urllib.error.HTTPError, urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            detail = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else str(exc)
            store = StateStore(state_path)
            state = default_state()
            state.update(store.load())
            state["last_attempt_at"] = utc_now()
            state["last_error"] = f"source_error: {detail}"
            state["consecutive_failures"] = int(state.get("consecutive_failures") or 0) + 1
            store.save(state)
            print(json.dumps({"ok": False, "error": "source", "detail": detail}, ensure_ascii=False))
            return 1
        result = run_sync(
            base_url=base_url,
            auth_value=auth_value,
            events=incoming,
            state_path=state_path,
            lock_path=lock_path,
            skip_test=args.skip_test,
            dry_run=args.dry_run,
        )
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 1

    if args.loop:
        while True:
            code = cycle()
            print(json.dumps({"cycle_exit": code, "at": utc_now(), "next_in_seconds": args.interval}), flush=True)
            time.sleep(args.interval)
        return 0
    return cycle()


if __name__ == "__main__":
    sys.exit(main())
