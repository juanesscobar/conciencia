"""Local backup + verified restore of the Conciencia SQLite DB (Update 3.8).

- atomic, uniquely named backups (tmp file + os.replace)
- portable mode: strips secret settings, device identity, scrubs secret-looking text in ALL tables,
  pauses schedules; restore of a portable backup also disables schedules/authorizations/reservations/intents
- include_reports: reports are copied into the backup (bundled + encrypted together when a passphrase is given)
- encryption: Fernet (AES) over tar.gz bundle (db + reports) with PBKDF2-HMAC-SHA256 derived key
- verify: sha256 + integrity_check + core tables (works on encrypted bundles with passphrase)
- restore: verification-first + automatic safety backup; encrypted bundles restore db AND reports (hash-verified)
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tarfile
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


def _unique_target(bdir: Path, stamp: str, suffix: str = ".db") -> Path:
    target = bdir / ("backup-" + stamp + suffix)
    n = 1
    while target.exists():
        n += 1
        target = bdir / ("backup-" + stamp + "-" + str(n) + suffix)
    return target


def _fernet(passphrase: str, salt: bytes):
    try:
        from cryptography.fernet import Fernet
    except Exception as exc:  # noqa: BLE001
        raise ValueError("encrypted backups require the 'cryptography' package (extra: conciencia-platform[recovery])") from exc
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, 200_000, dklen=32)
    return Fernet(base64.urlsafe_b64encode(key))


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _scrub_text(db_file: Path) -> int:
    """Redact secret-looking substrings from every TEXT column of every table (portable safety)."""
    try:
        from app.services.workspace_registry import redact_secrets
    except Exception:  # noqa: BLE001
        return 0
    con = sqlite3.connect(str(db_file))
    changed = 0
    try:
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'").fetchall()]
        for t in tables:
            if t.startswith("sqlite_"):
                continue
            try:
                cols = [r[1] for r in con.execute("pragma table_info(" + t + ")").fetchall()]
                for c in cols:
                    try:
                        rows = con.execute("select rowid, " + c + " from " + t + " where typeof(" + c + ")='text'").fetchall()
                    except Exception:  # noqa: BLE001
                        continue
                    for rid, val in rows:
                        if not isinstance(val, str):
                            continue
                        new = redact_secrets(val)
                        if new != val:
                            con.execute("update " + t + " set " + c + " = ? where rowid = ?", (new, rid))
                            changed += 1
            except Exception:  # noqa: BLE001
                continue
        con.commit()
    finally:
        con.close()
    return changed


def _disable_active_state(db_file: Path) -> dict:
    """Disable schedules/authorizations/reservations/intents (used for portable backups & restores)."""
    changed: dict = {}
    con = sqlite3.connect(str(db_file))
    try:
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        if "schedules" in tables:
            cur = con.execute("update schedules set paused = 1, enabled = 0")
            changed["schedules_disabled"] = int(cur.rowcount or 0)
        for table, col_sets in (("action_authorizations", [("status", ("active", "proposed", "approved"), "revoked")]),
                                ("budget_reservations", [("status", ("reserved", "uncertain"), "released")]),
                                ("execution_intents", [("status", ("pending", "claimed", "running"), "cancelled")])):
            if table not in tables:
                continue
            try:
                cols = {r[1] for r in con.execute("pragma table_info(" + table + ")")}
                for col, olds, new in col_sets:
                    if col in cols:
                        placeholders = ",".join("?" for _ in olds)
                        cur = con.execute("update " + table + " set " + col + " = ? where " + col + " in (" + placeholders + ")", (new, *olds))
                        changed[table + "_" + new] = int(cur.rowcount or 0)
            except Exception:  # noqa: BLE001
                continue
        con.commit()
    finally:
        con.close()
    return changed


def _bundle_bytes(db_file: Path, reports: list[Path]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(db_file, arcname="db.sqlite")
        for f in reports:
            tf.add(f, arcname="reports/" + f.name)
    return buf.getvalue()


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
            "portable": bool(portable), "encrypted": False, "format": "sqlite-v1"}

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
        stripped["text_values_redacted"] = _scrub_text(target)
        stripped.update(_disable_active_state(target))
        meta["stripped"] = stripped

    report_files: list[Path] = []
    if include_reports:
        rdir = _reports_dir()
        report_files = sorted(rdir.glob("*.json")) if rdir.is_dir() else []
        copied = []
        for f in report_files:
            data = f.read_bytes()
            copied.append({"file": f.name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
        meta["reports"] = {"count": len(copied), "files": copied[:200]}

    try:
        if passphrase:
            salt = os.urandom(16)
            payload = _bundle_bytes(target, report_files if include_reports else [])
            token = _fernet(passphrase, salt).encrypt(payload)
            enc = bdir / (target.stem + ".bundle.enc")
            _atomic_write_bytes(enc, token)
            meta.update({"file": enc.name, "encrypted": True, "salt": salt.hex(), "format": "bundle-v1"})
            if meta.get("reports") is not None:
                meta["reports"]["bundled"] = True
            meta["counts"] = _counts(src_path)
            target.unlink()  # no plaintext copy left behind
            final = enc
        else:
            if include_reports:
                rep_dir = bdir / (target.stem + "-reports")
                rep_dir.mkdir(parents=True, exist_ok=True)
                for f in report_files:
                    _atomic_write_bytes(rep_dir / f.name, f.read_bytes())
                if meta.get("reports") is not None:
                    meta["reports"]["dir"] = rep_dir.name
            meta["counts"] = _counts(target)
            final = target
    except Exception:
        # never leave plaintext or partial artifacts behind on encryption errors
        for leftover in (target, bdir / (target.stem + ".bundle.enc"), bdir / (target.stem + ".bundle.enc.tmp")):
            try:
                if leftover.exists():
                    leftover.unlink()
            except OSError:
                pass
        raise

    meta.update({"sha256": _sha256(final), "size_bytes": final.stat().st_size, "source_db": str(src_path)})
    (bdir / (meta["id"] + ".json")).write_text(json.dumps(meta, indent=2), encoding="utf-8")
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


def _extract(b: dict, passphrase: Optional[str]):
    """Return (db_path, cleanup_path_or_None, reports: {name: bytes})."""
    path = backups_dir() / b["file"]
    if b.get("encrypted"):
        if not passphrase:
            raise ValueError("backup is encrypted: provide a passphrase")
        salt = bytes.fromhex(b.get("salt") or "")
        try:
            raw = _fernet(passphrase, salt).decrypt(path.read_bytes())
        except Exception as exc:  # noqa: BLE001
            raise ValueError("invalid passphrase or corrupted encrypted backup") from exc
        tmpdir = Path(tempfile.mkdtemp(prefix="conciencia-restore-"))
        reports: dict[str, bytes] = {}
        try:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
                for member in tf.getmembers():
                    if not member.isfile():
                        continue
                    name = member.name.lstrip("./")
                    if name == "db.sqlite":
                        (tmpdir / "db.sqlite").write_bytes(tf.extractfile(member).read())
                    elif name.startswith("reports/") and "/" not in name[len("reports/"):]:
                        reports[name[len("reports/"):]] = tf.extractfile(member).read()
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise ValueError("encrypted bundle is corrupted") from exc
        db_file = tmpdir / "db.sqlite"
        if not db_file.is_file():
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise ValueError("encrypted bundle has no database")
        return db_file, tmpdir, reports
    return path, None, {}


def verify_backup(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    path = backups_dir() / b["file"]
    checks = {"file_exists": path.is_file()}
    if not checks["file_exists"]:
        return {"ok": False, "backup": b.get("id"), "checks": checks}
    checks["sha256_matches"] = (_sha256(path) == b.get("sha256"))
    cleanup = None
    try:
        db_file, cleanup, reports = _extract(b, passphrase)
        con = sqlite3.connect("file:" + db_file.as_posix() + "?mode=ro", uri=True)
        try:
            integrity = con.execute("pragma integrity_check").fetchone()[0]
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        finally:
            con.close()
        checks["integrity"] = (integrity == "ok")
        checks["core_tables_present"] = {"workspace_roots", "settings", "missions"}.issubset(tables)
        declared = {f["file"]: f["sha256"] for f in (b.get("reports") or {}).get("files", [])}
        if declared:
            ok_hashes = all(name in reports and hashlib.sha256(reports[name]).hexdigest() == sha
                            for name, sha in declared.items())
            checks["reports_hashes_match"] = ok_hashes
    except Exception as exc:  # noqa: BLE001
        checks["integrity"] = False
        checks["error"] = type(exc).__name__ + ": " + str(exc)[:120]
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)
    ok = all(v for v in checks.values() if isinstance(v, bool))
    return {"ok": ok, "backup": b.get("id"), "checks": checks}


def restore_preview(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    target = _db_path()
    return {"backup": b, "target_db": str(target),
            "current_counts": _counts(target) if target.is_file() else {},
            "backup_counts": b.get("counts", {}), "encrypted": bool(b.get("encrypted")),
            "reports": (b.get("reports") or {}).get("count", 0),
            "will_disable_active_state": bool(b.get("portable")),
            "requires_confirmation": True, "applied": False}


def restore_apply(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    ver = verify_backup(ref, passphrase=passphrase)
    if not ver["ok"]:
        raise ValueError("backup verification failed; refusing to restore")
    target = _db_path()
    safety = create_backup(db_path=str(target)) if target.is_file() else None
    db_file, cleanup, reports = _extract(b, passphrase)
    restored_reports = []
    post = {}
    try:
        src = sqlite3.connect(str(db_file))
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        if reports:
            rdir = _reports_dir()
            rdir.mkdir(parents=True, exist_ok=True)
            declared = {f["file"]: f["sha256"] for f in (b.get("reports") or {}).get("files", [])}
            for name, data in reports.items():
                expected = declared.get(name)
                if expected and hashlib.sha256(data).hexdigest() != expected:
                    continue
                _atomic_write_bytes(rdir / name, data)
                restored_reports.append(name)
        elif (b.get("reports") or {}).get("dir"):
            src_dir = backups_dir() / b["reports"]["dir"]
            rdir = _reports_dir()
            rdir.mkdir(parents=True, exist_ok=True)
            for f in sorted(src_dir.glob("*.json")):
                _atomic_write_bytes(rdir / f.name, f.read_bytes())
                restored_reports.append(f.name)
        if b.get("portable"):
            post = _disable_active_state(target)
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)
    return {"applied": True, "backup": b.get("id"), "target_db": str(target),
            "safety_backup": safety.get("id") if safety else None,
            "reports_restored": restored_reports, "post_restore": post}
