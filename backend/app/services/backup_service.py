"""Local backup + verified restore of the Conciencia SQLite DB (Updates 3.7 - 3.9).

Security properties (Update 3.9):
- atomic, uniquely named backups (tmp file + os.replace)
- portable mode: strips secret settings + device identity, scrubs secret-looking text in ALL tables,
  disables active state, and then compacts (secure_delete + VACUUM) so deleted bytes do not linger
- include_reports: reports are bundled with the DB (encrypted together when a passphrase is given);
  names are validated strictly and each report hash is verified on verify AND on restore
- encryption: Fernet (AES) over tar.gz bundle with PBKDF2-HMAC-SHA256 derived key
- manifest integrity: HMAC-SHA256 over the metadata (key from passphrase for encrypted backups,
  local 0600 key file for plain ones) -> tampering with the manifest is detected
- restore: verification-first, exclusive lock (concurrent restores refused), safety backup
  (encrypted when the restored bundle is encrypted), applied to a temp DB and swapped atomically
  (interruption/partial failure leaves the live DB intact), and active state (schedules,
  authorizations, budget reservations, execution intents) is always disabled after restore.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.paths import conciencia_home, resolve_database_url, sqlite_path_from_url

SECRET_WORDS = ("password", "passwd", "secret", "token", "api_key", "apikey", "api-key",
                "private_key", "credential", "authorization", "bearer")

MAX_REPORT_FILES = 500
MAX_REPORT_BYTES = 50 * 1024 * 1024
REPORT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(?:json|csv|md|txt)$")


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


def _safe_report_name(name: str) -> bool:
    """Strict allowlist for report file names (no separators, no traversal, no empty)."""
    if not isinstance(name, str) or not name:
        return False
    if "/" in name or "\\" in name or ".." in name or "\x00" in name:
        return False
    return bool(REPORT_NAME_RE.match(name))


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


def _stem_taken(bdir: Path, stem: str) -> bool:
    """True if any artifact of this backup id exists (db, encrypted bundle, metadata or reports dir)."""
    return any((bdir / name).exists() for name in (
        stem + ".db", stem + ".bundle.enc", stem + ".json", stem + "-reports",
    ))


def _unique_target(bdir: Path, stamp: str, suffix: str = ".db") -> Path:
    """Unique backup id across ALL artifact kinds (encrypted backups have no .db file)."""
    stem = "backup-" + stamp
    n = 1
    while _stem_taken(bdir, stem):
        n += 1
        stem = "backup-" + stamp + "-" + str(n)
    return bdir / (stem + suffix)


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


# ---------------------------------------------------------------------------
# manifest integrity (authenticated metadata)
# ---------------------------------------------------------------------------

def _manifest_key(meta: dict, passphrase: Optional[str]) -> bytes:
    if meta.get("encrypted") and passphrase:
        salt = bytes.fromhex(meta.get("salt") or "")
        return hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"),
                                   salt + b"|manifest", 50_000, dklen=32)
    keyfile = conciencia_home() / "backup_manifest.key"
    if not keyfile.is_file():
        keyfile.parent.mkdir(parents=True, exist_ok=True)
        keyfile.write_bytes(os.urandom(32))
        try:
            os.chmod(keyfile, 0o600)
        except OSError:
            pass
    return keyfile.read_bytes()


def _canonical_meta(meta: dict) -> bytes:
    body = {k: v for k, v in meta.items() if k != "manifest_hmac"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _sign_manifest(meta: dict, passphrase: Optional[str]) -> None:
    key = _manifest_key(meta, passphrase)
    meta["manifest_hmac"] = hmac.new(key, _canonical_meta(meta), hashlib.sha256).hexdigest()


def check_manifest(meta: dict, passphrase: Optional[str] = None) -> bool:
    sig = str(meta.get("manifest_hmac") or "")
    if not sig:
        return False
    try:
        key = _manifest_key(meta, passphrase)
    except Exception:  # noqa: BLE001
        return False
    expected = hmac.new(key, _canonical_meta(meta), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


# ---------------------------------------------------------------------------
# portable hardening
# ---------------------------------------------------------------------------

def _scrub_text(db_file: Path) -> int:
    """Redact secret-looking substrings from every TEXT column of every table (portable safety)."""
    try:
        from app.services.workspace_registry import redact_secrets
    except Exception:  # noqa: BLE001
        return 0
    con = sqlite3.connect(str(db_file))
    changed = 0
    try:
        con.execute("pragma secure_delete = on")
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
    """Disable schedules/authorizations/reservations/intents (portable backups AND every restore)."""
    changed: dict = {}
    con = sqlite3.connect(str(db_file))
    try:
        con.execute("pragma secure_delete = on")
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


def _compact(db_file: Path) -> None:
    """Secure compaction: rewrite the file so deleted/redacted bytes are not recoverable."""
    con = sqlite3.connect(str(db_file))
    try:
        con.execute("pragma secure_delete = on")
        try:
            con.execute("pragma wal_checkpoint(TRUNCATE)")
        except Exception:  # noqa: BLE001
            pass
        con.execute("vacuum")
        con.commit()
    finally:
        con.close()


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
    source_counts = _counts(src_path)

    meta = {"id": target.stem, "file": target.name,
            "created_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "portable": bool(portable), "encrypted": False, "format": "sqlite-v1"}

    if portable:
        con = sqlite3.connect(str(target))
        stripped = {}
        try:
            con.execute("pragma secure_delete = on")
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
        _compact(target)  # deleted/redacted bytes are not recoverable from the file
        stripped["compacted"] = True
        meta["stripped"] = stripped

    report_files: list[Path] = []
    if include_reports:
        rdir = _reports_dir()
        candidates = sorted(rdir.glob("*.json")) if rdir.is_dir() else []
        copied = []
        dropped = 0
        total_bytes = 0
        for f in candidates:
            if len(copied) >= MAX_REPORT_FILES or not _safe_report_name(f.name) or not f.is_file():
                dropped += 1
                continue
            size = f.stat().st_size
            if size > MAX_REPORT_BYTES or total_bytes + size > MAX_REPORT_BYTES:
                dropped += 1
                continue
            data = f.read_bytes()
            total_bytes += size
            copied.append({"file": f.name, "sha256": hashlib.sha256(data).hexdigest(), "size": size})
            report_files.append(f)
        meta["reports"] = {"count": len(copied), "files": copied, "dropped": dropped}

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
            meta["counts"] = _counts(target)  # counts of the backup content (post-strip if portable)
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

    meta["source_counts"] = source_counts
    if portable:
        meta["portable_backup_counts"] = meta.get("counts", {})
    meta.update({"sha256": _sha256(final), "size_bytes": final.stat().st_size, "source_db": str(src_path)})
    _sign_manifest(meta, passphrase)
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
    """Return (db_path, cleanup_path_or_None, reports: {name: bytes}, rejected: int)."""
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
        rejected = 0
        try:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
                for member in tf.getmembers():
                    name = member.name
                    if not member.isfile():
                        continue
                    if name.startswith("/") or "\\" in name or ".." in name.split("/"):
                        rejected += 1
                        continue
                    clean = name[2:] if name.startswith("./") else name
                    if clean == "db.sqlite":
                        (tmpdir / "db.sqlite").write_bytes(tf.extractfile(member).read())
                    elif clean.startswith("reports/"):
                        report_name = clean[len("reports/"):]
                        if not _safe_report_name(report_name):
                            rejected += 1
                            continue
                        reports[report_name] = tf.extractfile(member).read()
                    else:
                        rejected += 1
        except Exception as exc:  # noqa: BLE001
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise ValueError("encrypted bundle is corrupted") from exc
        db_file = tmpdir / "db.sqlite"
        if not db_file.is_file():
            shutil.rmtree(tmpdir, ignore_errors=True)
            raise ValueError("encrypted bundle has no database")
        return db_file, tmpdir, reports, rejected
    return path, None, {}, 0


def _check_declared_reports(b: dict, reports: dict[str, bytes], unencrypted_dir: Optional[Path]) -> dict:
    declared = {str(f.get("file")): str(f.get("sha256")) for f in (b.get("reports") or {}).get("files", [])}
    out: dict = {"checked": 0, "mismatched": 0, "missing": 0, "unsafe_names": 0}
    for name, sha in declared.items():
        if not _safe_report_name(name):
            out["unsafe_names"] += 1
            continue
        out["checked"] += 1
        if reports and name in reports:
            actual: Optional[str] = hashlib.sha256(reports[name]).hexdigest()
        elif unencrypted_dir and (unencrypted_dir / name).is_file():
            actual = _sha256(unencrypted_dir / name)
        else:
            out["missing"] += 1
            continue
        if actual != sha:
            out["mismatched"] += 1
    out["ok"] = (out["mismatched"] == 0 and out["missing"] == 0 and out["unsafe_names"] == 0)
    return out


def verify_backup(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    path = backups_dir() / b["file"]
    checks = {"file_exists": path.is_file()}
    if not checks["file_exists"]:
        return {"ok": False, "backup": b.get("id"), "checks": checks}
    checks["sha256_matches"] = (_sha256(path) == b.get("sha256"))
    if b.get("manifest_hmac"):
        checks["manifest_hmac"] = check_manifest(b, passphrase if b.get("encrypted") else None)
    else:
        # legacy backup (metadata created before Update 3.9): no manifest HMAC to verify
        checks["manifest_hmac"] = None
        checks["legacy_manifest"] = True
    cleanup = None
    try:
        db_file, cleanup, reports, _rejected = _extract(b, passphrase)
        con = sqlite3.connect("file:" + db_file.as_posix() + "?mode=ro", uri=True)
        try:
            integrity = con.execute("pragma integrity_check").fetchone()[0]
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        finally:
            con.close()
        checks["integrity"] = (integrity == "ok")
        checks["core_tables_present"] = {"workspace_roots", "settings", "missions"}.issubset(tables)
        if b.get("portable") and "local_devices" in tables:
            con2 = sqlite3.connect("file:" + db_file.as_posix() + "?mode=ro", uri=True)
            try:
                checks["portable_no_device_identity"] = (con2.execute("select count(*) from local_devices").fetchone()[0] == 0)
            finally:
                con2.close()
        if (b.get("reports") or {}).get("files"):
            rep_dir = backups_dir() / b["reports"]["dir"] if b["reports"].get("dir") else None
            rep_check = _check_declared_reports(b, reports, rep_dir)
            checks["reports_hashes_match"] = bool(rep_check["ok"])
            checks["reports_included"] = (rep_check["missing"] == 0)
            checks["reports_detail"] = rep_check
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
            "manifest_hmac_present": bool(b.get("manifest_hmac")),
            "reports": (b.get("reports") or {}).get("count", 0),
            "will_disable_active_state": True,
            "requires_confirmation": True, "applied": False}


@contextlib.contextmanager
def _restore_lock(bdir: Path):
    """Exclusive lock so two restores cannot run concurrently; stale locks (>15 min) are reclaimed."""
    lock = bdir / "restore.lock"
    fd = None
    for _attempt in range(2):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            break
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                age = 0
            if age > 900:
                try:
                    lock.unlink()
                except OSError:
                    pass
                continue
            raise ValueError("another restore is in progress (restore.lock present)")
    if fd is None:
        raise ValueError("could not acquire restore lock")
    try:
        yield lock
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            lock.unlink()
        except OSError:
            pass


def _remove_sidecars(db_file: Path) -> int:
    """Remove stale SQLite WAL/SHM sidecars so they cannot shadow a freshly restored database."""
    removed = 0
    for suffix in ("-wal", "-shm", "-journal"):
        side = db_file.with_name(db_file.name + suffix)
        try:
            if side.exists():
                side.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def _replace_with_retry(src: Path, dst: Path, attempts: int = 6) -> None:
    """Atomic swap with short retries (Windows fails if another process holds the DB open)."""
    last: Optional[BaseException] = None
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:  # active connection on Windows
            last = exc
            time.sleep(0.15 * (i + 1))
    raise ValueError("could not replace the database: close other processes using it and retry "
                     "(active SQLite connections)") from last


def restore_apply(ref: str, *, passphrase: Optional[str] = None) -> dict:
    b = _find(ref)
    ver = verify_backup(ref, passphrase=passphrase)
    if not ver["ok"]:
        raise ValueError("backup verification failed; refusing to restore")
    target = _db_path()
    bdir = backups_dir()
    with _restore_lock(bdir):
        # Safety backup: encrypted with the same passphrase when restoring an encrypted bundle.
        safety = None
        if target.is_file():
            safety = create_backup(db_path=str(target),
                                   passphrase=passphrase if b.get("encrypted") else None)
        db_file, cleanup, reports, rejected = _extract(b, passphrase)
        restored_reports: list[str] = []
        rejected_reports = rejected
        post: dict = {}
        tmp = target.parent / (target.name + ".restore.tmp")
        try:
            if tmp.exists():
                tmp.unlink()
            src = sqlite3.connect(str(db_file))
            dst = sqlite3.connect(str(tmp))
            try:
                src.backup(dst)
                dst.execute("pragma secure_delete = on")
                dst.commit()
            finally:
                dst.close()
                src.close()
            # Never reactivate historical schedules/authorizations/budgets/intents.
            post = _disable_active_state(tmp)
            # Drop stale WAL/SHM/journal sidecars of the previous DB before the swap, then swap atomically.
            post["sidecars_removed_pre_swap"] = _remove_sidecars(target)
            _replace_with_retry(tmp, target)
            post["sidecars_removed_post_swap"] = _remove_sidecars(target)
            declared = {str(f.get("file")): str(f.get("sha256")) for f in (b.get("reports") or {}).get("files", [])}
            rdir = _reports_dir()
            if reports or (b.get("reports") or {}).get("dir"):
                rdir.mkdir(parents=True, exist_ok=True)
            if reports:
                for name, data in reports.items():
                    expected = declared.get(name)
                    if not _safe_report_name(name) or (expected and hashlib.sha256(data).hexdigest() != expected):
                        rejected_reports += 1
                        continue
                    _atomic_write_bytes(rdir / name, data)
                    restored_reports.append(name)
            elif (b.get("reports") or {}).get("dir"):
                src_dir = bdir / b["reports"]["dir"]
                for f in sorted(src_dir.glob("*.json")):
                    if not _safe_report_name(f.name):
                        rejected_reports += 1
                        continue
                    expected = declared.get(f.name)
                    data = f.read_bytes()
                    if expected and hashlib.sha256(data).hexdigest() != expected:
                        rejected_reports += 1
                        continue
                    _atomic_write_bytes(rdir / f.name, data)
                    restored_reports.append(f.name)
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            raise
        finally:
            if cleanup is not None:
                shutil.rmtree(cleanup, ignore_errors=True)
    return {"applied": True, "backup": b.get("id"), "target_db": str(target),
            "safety_backup": safety.get("id") if safety else None,
            "safety_backup_encrypted": bool(safety.get("encrypted")) if safety else None,
            "reports_restored": restored_reports, "reports_rejected": rejected_reports,
            "post_restore": post}
