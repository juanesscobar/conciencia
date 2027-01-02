"""Update 3.9 (P6): Digital Work Recovery experiment with two isolated local profiles.

Device A: creates projects, context/mission/workflow/harness/deliverables data, exports a portable
manifest (metadata sync) and a portable encrypted backup (full recovery).
Device B: fresh CONCIENCIA_HOME, setup from scratch, reviews preview, imports the manifest and
restores the backup; we measure times, bytes, preserved data, safety state and zero LLM cost.

Usage: python scripts/bench_two_device.py [--keep]
Writes JSON results to stdout and to $TEMP/conciencia_two_device_bench.json
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
PASSPHRASE = "bench-pass-update39"


def _env(home: Path) -> dict:
    env = dict(os.environ)
    env["CONCIENCIA_HOME"] = str(home)
    env["PYTHONUTF8"] = "1"
    for key in ("DATABASE_URL", "CONCIENCIA_MCP_TOKEN", "TEST_DATABASE_URL"):
        env.pop(key, None)
    return env


def run(home: Path, args: list[str], input_text: str | None = None, timeout: int = 600):
    started = time.perf_counter()
    proc = subprocess.run([sys.executable, str(BACKEND / "cli.py"), *args], cwd=str(BACKEND),
                          env=_env(home), input=input_text, capture_output=True, text=True,
                          timeout=timeout, encoding="utf-8", errors="replace")
    elapsed = round(time.perf_counter() - started, 3)
    return proc, elapsed


def run_json(home: Path, args: list[str], input_text: str | None = None):
    proc, elapsed = run(home, args, input_text)
    payload = None
    if proc.returncode == 0:
        text = proc.stdout.strip()
        try:
            payload = json.loads(text)
        except Exception:  # noqa: BLE001
            for candidate in (text.splitlines()[-1] if text else "",):
                try:
                    payload = json.loads(candidate)
                    break
                except Exception:  # noqa: BLE001
                    payload = None
    else:
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(args)}\nSTDOUT:{proc.stdout[-2000:]}\nSTDERR:{proc.stderr[-2000:]}")
    return payload, elapsed


def main() -> int:
    keep = "--keep" in sys.argv
    base = Path(tempfile.mkdtemp(prefix="conciencia-two-device-"))
    home_a = base / "device-a-home"
    home_b = base / "device-b-home"
    project = base / "device-a-project"
    project.mkdir(parents=True, exist_ok=True)
    (project / "README.md").write_text("# Device A project\n\nRecovery bench.\n", encoding="utf-8")
    (project / "app.py").write_text("print('hello')\n", encoding="utf-8")
    results: dict = {"base": str(base)}

    # ---------------- Device A ----------------
    run_json(home_a, ["setup", "--local", "--json"])
    proc, t_add = run(home_a, ["workspace", "add", str(project)])
    if proc.returncode != 0:
        raise SystemExit("workspace add failed: " + proc.stdout + proc.stderr)
    proc, t_scan = run(home_a, ["workspace", "scan"])
    if proc.returncode != 0:
        raise SystemExit("workspace scan failed: " + proc.stdout + proc.stderr)
    audit1, t_audit1 = run_json(home_a, ["workspace", "audit", "--json"])
    audit2, t_audit2 = run_json(home_a, ["workspace", "audit", "--json"])
    devices_a, t_dev = run_json(home_a, ["connect", "devices", "--name", "Device A", "--json"])
    home_a_before, _ = run_json(home_a, ["home", "--json"])

    manifest_path = base / "manifest.json"
    proc, t_export = run(home_a, ["workspace", "export", "--out", str(manifest_path)])
    if proc.returncode != 0:
        raise SystemExit("export failed: " + proc.stdout + proc.stderr)
    manifest_bytes = manifest_path.stat().st_size
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_sections = {k: (len(v) if isinstance(v, (list, dict)) else v)
                        for k, v in (manifest.get("payload") or {}).items() if k != "meta"}

    backup_meta, t_backup = run_json(
        home_a, ["backup", "create", "--portable", "--include-reports", "--passphrase-stdin", "--json"],
        input_text=PASSPHRASE + "\n")
    backup_file = home_a / "backups" / backup_meta["file"]
    backup_bytes = backup_file.stat().st_size

    # ---------------- transfer (only manifest + encrypted bundle + metadata) ----------------
    transfer_dir = base / "transfer"
    transfer_dir.mkdir()
    shutil.copy2(manifest_path, transfer_dir / manifest_path.name)
    shutil.copy2(backup_file, transfer_dir / backup_file.name)
    shutil.copy2(home_a / "backups" / (backup_meta["id"] + ".json"), transfer_dir / (backup_meta["id"] + ".json"))
    transferred_bytes = manifest_bytes + backup_bytes + (home_a / "backups" / (backup_meta["id"] + ".json")).stat().st_size

    # ---------------- simulate total loss of Device A ----------------
    lost_a = base / "device-a-lost"
    shutil.move(str(home_a), str(lost_a))
    results["device_a_lost"] = True

    # ---------------- Device B ----------------
    setup_b, t_setup_b = run_json(home_b, ["setup", "--local", "--json"])
    (home_b / "backups").mkdir(parents=True, exist_ok=True)
    for item in transfer_dir.iterdir():
        if item.suffix == ".enc" or item.name.endswith(".json"):
            shutil.copy2(item, home_b / "backups" / item.name)
    manifest_b = home_b / "incoming-manifest.json"
    shutil.copy2(transfer_dir / "manifest.json", manifest_b)

    preview, t_preview = run_json(home_b, ["workspace", "import", str(manifest_b), "--json"])
    apply_res, t_import = run_json(home_b, ["workspace", "import", str(manifest_b), "--apply", "--json"])
    verify_b, t_verify = run_json(home_b, ["backup", "verify", backup_meta["id"], "--passphrase-stdin", "--json"],
                                  input_text=PASSPHRASE + "\n")
    restore_b, t_restore = run_json(home_b, ["restore", "apply", backup_meta["id"], "--passphrase-stdin", "--json"],
                                    input_text=PASSPHRASE + "\n")
    home_b_after, t_home_b = run_json(home_b, ["home", "--json"])

    def _counts(home: Path) -> dict:
        import sqlite3

        db_file = home / "data" / "conciencia.db"
        if not db_file.is_file():
            candidates = sorted(home.rglob("*.db"))
            db_file = candidates[0] if candidates else db_file
        if not db_file.is_file():
            return {}
        con = sqlite3.connect(str(db_file))
        try:
            tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
            out = {"tables": len(tables)}
            for t in ("workspace_roots", "workspace_artifacts", "missions", "deliverables", "context_packs",
                      "agents", "workflows", "harnesses", "schedules", "local_devices"):
                if t in tables:
                    out[t] = con.execute("select count(*) from " + t).fetchone()[0]
            return out
        finally:
            con.close()

    counts_b = _counts(home_b)
    results.update({
        "device_a": {
            "setup_seconds": None,
            "scan_seconds": t_scan,
            "audit_seconds": [t_audit1, t_audit2],
            "audit_mission_names": [audit1["mission"]["name"], audit2["mission"]["name"]],
            "llm_cost_usd": [audit1["run"]["cost_usd"], audit2["run"]["cost_usd"]],
            "simulated": audit1["run"]["simulated"],
            "devices": len(devices_a.get("devices") or []),
            "export_seconds": t_export,
            "backup_seconds": t_backup,
            "manifest_bytes": manifest_bytes,
            "backup_bytes": backup_bytes,
            "manifest_sections": manifest_sections,
            "backup_portable": backup_meta.get("portable"),
            "backup_encrypted": backup_meta.get("encrypted"),
            "backup_stripped": backup_meta.get("stripped"),
            "home_state_before_loss": {
                "missions_planned": len(home_a_before.get("missions_planned") or []),
                "missions_completed": len(home_a_before.get("missions_completed") or []),
                "recent_deliverables": len(home_a_before.get("recent_deliverables") or []),
                "devices_count": home_a_before.get("devices_count"),
            },
        },
        "transfer": {"bytes": transferred_bytes, "files": ["manifest.json", backup_meta["file"], backup_meta["id"] + ".json"]},
        "device_b": {
            "setup_seconds": t_setup_b,
            "preview_seconds": t_preview,
            "import_seconds": t_import,
            "verify_seconds": t_verify,
            "restore_seconds": t_restore,
            "recovery_seconds_total": round(t_setup_b + t_preview + t_import + t_verify + t_restore, 3),
            "preview_conflicts": {k: len(v.get("existing") or []) for k, v in preview.items()
                                  if isinstance(v, dict) and "existing" in v},
            "import_created": apply_res.get("created"),
            "verify_ok": verify_b.get("ok"),
            "verify_checks": verify_b.get("checks"),
            "restore_applied": restore_b.get("applied"),
            "restore_reports": restore_b.get("reports_restored"),
            "restore_post": restore_b.get("post_restore"),
            "safety_backup_encrypted": restore_b.get("safety_backup_encrypted"),
            "counts": counts_b,
            "home_state_after": {
                "missions_planned": len(home_b_after.get("missions_planned") or []),
                "missions_completed": len(home_b_after.get("missions_completed") or []),
                "recent_deliverables": len(home_b_after.get("recent_deliverables") or []),
                "devices_count": home_b_after.get("devices_count"),
                "sync_state": (home_b_after.get("sync") or {}).get("state"),
            },
            "llm_cost_usd": 0.0,
        },
    })

    out_path = Path(tempfile.gettempdir()) / "conciencia_two_device_bench.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2, default=str))
    print(f"\n[bench] results written to {out_path}")
    if not keep:
        shutil.rmtree(base, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
