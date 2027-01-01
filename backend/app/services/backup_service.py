"""Local backup + verified restore of the Conciencia SQLite database (Update 3.6, Phase D).

Backups are local copies created with the SQLite online backup API plus a sha256 sidecar.
Restore verifies sha256 + sqlite integrity before touching the live DB and takes a safety backup first.
Encryption for remote snapshots is documented (see BACKUP_AND_RECOVERY_MODEL.md) and not implemented here.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.paths import conciencia_home, resolve_database_url, sqlite_path_from_url


def _db_path() -> Path:
    url, _ = resolve_database_url()
    path = sqlite_path_from_url(url)
    if path is None:
        raise ValueError("backups require the SQLite local profile (DATABASE_URL is not a SQLite file)")
    return path


def backups_dir() -> Path:
    d = conciencia_home() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _counts(db_file: Path) -> dict:
    con = sqlite3.connect("file:" + db_file.as_posix() + "?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        out = {"tables": len(tables)}
        for t in ("workspace_roots", "workspace_artifacts", "missions", "projects", "context_packs", "local_devices"):
            if t in tables:
                out[t] = con.execute("select count(*) from " + t).fetchone()[0]
        return out
    finally:
        con.close()


def create_backup(db_path: Optional[str] = None) -> dict:
    src_path = Path(db_path) if db_path else _db_path()
    if not src_path.is_file():
        raise ValueError(f"database not found: {src_path}")
    bdir = backups_dir()
    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    target = bdir / f"backup-{stamp}.db"
    _n = 1
    while target.exists():  # same-second backups must never overwrite each other (safety backup vs original)
        _n += 1
        target = bdir / f"backup-{stamp}-{_n}.db"
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    meta = {"id": target.stem, "file": target.name,
            "created_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sha256": _sha256(target), "size_bytes": target.stat().st_size,
            "source_db": str(src_path), "counts": _counts(target)}
    (bdir / f"{target.stem}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def list_backups() -> list[dict]:
    bdir = backups_dir()
    out = []
    for meta_file in sorted(bdir.glob("backup-*.json"), reverse=True):
        try:
            out.append(json.loads(meta_file.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            continue
    return out


def _find(ref: str) -> dict:
    for b in list_backups():
        bid = str(b.get("id") or "")
        if bid == ref or bid.endswith(ref) or b.get("file") == ref:
            return b
    raise ValueError(f"backup not found: {ref}")


def verify_backup(ref: str) -> dict:
    b = _find(ref)
    path = backups_dir() / b["file"]
    checks = {"file_exists": path.is_file()}
    if not checks["file_exists"]:
        return {"ok": False, "backup": b.get("id"), "checks": checks}
    checks["sha256_matches"] = (_sha256(path) == b.get("sha256"))
    try:
        con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
        try:
            integrity = con.execute("pragma integrity_check").fetchone()[0]
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        finally:
            con.close()
        checks["sqlite_integrity"] = (integrity == "ok")
        checks["core_tables_present"] = {"workspace_roots", "settings", "missions"}.issubset(tables)
    except Exception as exc:  # noqa: BLE001
        checks["sqlite_integrity"] = False
        checks["error"] = type(exc).__name__
    ok = all(v for k, v in checks.items() if isinstance(v, bool))
    return {"ok": ok, "backup": b.get("id"), "checks": checks}


def restore_preview(ref: str) -> dict:
    b = _find(ref)
    target = _db_path()
    return {"backup": b, "target_db": str(target),
            "current_counts": _counts(target) if target.is_file() else {},
            "backup_counts": b.get("counts", {}), "requires_confirmation": True, "applied": False}


def restore_apply(ref: str) -> dict:
    b = _find(ref)
    ver = verify_backup(ref)
    if not ver["ok"]:
        raise ValueError("backup verification failed; refusing to restore")
    target = _db_path()
    safety = create_backup(db_path=str(target)) if target.is_file() else None
    src = sqlite3.connect(str(backups_dir() / b["file"]))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return {"applied": True, "backup": b.get("id"), "target_db": str(target),
            "safety_backup": safety.get("id") if safety else None}
