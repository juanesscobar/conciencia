"""Local backup + verified restore of the Conciencia SQLite DB (Update 3.6/3.7).

- atomic, uniquely named backups (tmp file + os.replace)
- optional include_reports (copies $CONCIENCIA_HOME/reports/*.json)
- optional portable mode (strips secret settings + local device identity)
- optional encryption (Fernet/AES via cryptography when installed; PBKDF2-derived key)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.paths import conciencia_home, resolve_database_url, sqlite_path_from_url

SECRET_WORDS = ("password", "passwd", "secret", "token", "api_key", "apikey", "api-key",
                "private_key", "credential", "authorization", "bearer")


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


def _reports_dir() -> Path:
    return conciencia_home() / "reports"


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


def _unique_target(bdir: Path, stamp: str) -> Path:
    target = bdir / ("backup-" + stamp + ".db")
    n = 1
    while target.exists():
        n += 1
        target = bdir / ("backup-" + stamp + "-" + str(n) + ".db")
    return target


def _fernet(passphrase: str, salt: bytes):
    try:
        from cryptography.fernet import Fernet
    except Exception as exc:  # noqa: BLE001
        raise ValueError("encrypted backups require the 'cryptography' package (pip install cryptography)") from exc
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, 200_000, dklen=32)
    return Fernet(base64.urlsafe_b64encode(key))


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def create_backup(db_path: Optional[str] = None, *, include_reports: bool = False,
                  portable: bool = False, passphrase: Optional[str] = None) -> dict:
    src_path = Path(db_path) if db_path else _db_path()
    if not src_path.is_file():
        raise ValueError(f"database not found: {src_path}")
    bdir = backups_dir()
    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    target = _unique_target(bdir, stamp)
    tmp_target = target.with_suffix(".db.tmp")
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(tmp_target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.replace(tmp_target, target)

    meta = {"id": target.stem, "file": target.name,
            "created_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "portable": bool(portable), "encrypted": False}

    if portable:
        con = sqlite3.connect(str(target))
        stripped = {}
        try:
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
            if "settings" in tables:
                keys = [r[0] for r in con.execute("select key from settings").fetchall()]
                bad = [k for k in keys if any(w in str(k).lower() for w in SECRET_WORDS)]
                for k in bad:
                    con.execute("delete from settings where key = ?", (k,))
                stripped["settings"] = len(bad)
            if "local_devices" in tables:
                n = con.execute("delete from local_devices").rowcount
                stripped["local_devices"] = int(n or 0)
            con.commit()
        finally:
            con.close()
        meta["stripped"] = stripped

    if include_reports:
        rdir = _reports_dir()
        files = sorted(rdir.glob("*.json")) if rdir.is_dir() else []
        rep_dir = bdir / (target.stem + "-reports")
        rep_dir.mkdir(parents=True, exist_ok=True)
        copied = []
        for f in files:
            data = f.read_bytes()
            _atomic_write_bytes(rep_dir / f.name, data)
            copied.append({"file": f.name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
        meta["reports"] = {"count": len(copied), "files": copied[:200], "dir": rep_dir.name}

    if passphrase:
        salt = os.urandom(16)
        token = _fernet(passphrase, salt).encrypt(target.read_bytes())
        enc = target.with_suffix(".db.enc")
        _atomic_write_bytes(enc, token)
        target.unlink()
        meta.update({"file": enc.name, "encrypted": True, "salt": salt.hex()})
        target = enc

    if meta["encrypted"]:
        meta["counts"] = _counts(src_path)
    else:
        meta["counts"] = _counts(target)
    meta.update({"sha256": _sha256(target), "size_bytes": target.stat().st_size,
                 "source_db": str(src_path)})
    meta_path = bdir / (meta["id"] + ".json")
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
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


def _plain_sqlite(b: dict, passphrase: Optional[str]):
    path = backups_dir() / b["file"]
    if not b.get("encrypted"):
        return path, None
    if not passphrase:
        raise ValueError("backup is encrypted: provide a passphrase")
    salt = bytes.fromhex(b.get("salt") or "")
    try:
        data = _fernet(passphrase, salt).decrypt(path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid passphrase or corrupted encrypted backup") from exc
    fd, tmp_name = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    tmp = Path(tmp_name)
    tmp.write_bytes(data)
    return tmp, tmp


def verify_backup(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    path = backups_dir() / b["file"]
    checks = {"file_exists": path.is_file()}
    if not checks["file_exists"]:
        return {"ok": False, "backup": b.get("id"), "checks": checks}
    checks["sha256_matches"] = (_sha256(path) == b.get("sha256"))
    tmp = None
    try:
        plain, tmp = _plain_sqlite(b, passphrase)
        con = sqlite3.connect("file:" + plain.as_posix() + "?mode=ro", uri=True)
        try:
            integrity = con.execute("pragma integrity_check").fetchone()[0]
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        finally:
            con.close()
        checks["integrity"] = (integrity == "ok")
        checks["core_tables_present"] = {"workspace_roots", "settings", "missions"}.issubset(tables)
    except Exception as exc:  # noqa: BLE001
        checks["integrity"] = False
        checks["error"] = type(exc).__name__ + ": " + str(exc)[:120]
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
    ok = all(v for v in checks.values() if isinstance(v, bool))
    return {"ok": ok, "backup": b.get("id"), "checks": checks}


def restore_preview(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    target = _db_path()
    return {"backup": b, "target_db": str(target),
            "current_counts": _counts(target) if target.is_file() else {},
            "backup_counts": b.get("counts", {}), "encrypted": bool(b.get("encrypted")),
            "requires_confirmation": True, "applied": False}


def restore_apply(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    ver = verify_backup(ref, passphrase=passphrase)
    if not ver["ok"]:
        raise ValueError("backup verification failed; refusing to restore")
    target = _db_path()
    safety = create_backup(db_path=str(target)) if target.is_file() else None
    plain, tmp = _plain_sqlite(b, passphrase)
    try:
        src = sqlite3.connect(str(plain))
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
    return {"applied": True, "backup": b.get("id"), "target_db": str(target),
            "safety_backup": safety.get("id") if safety else None}
