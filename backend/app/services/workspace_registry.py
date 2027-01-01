"""Workspace registry: authorized roots, discovery, inventory and local lexical search (P0).

Guarantees:

* Nothing is scanned outside an explicitly registered (authorized) root.
* Discovery never executes project code; only filesystem metadata, bounded text
  excerpts and read-only `git` queries (``rev-parse`` / ``log`` / ``status``).
* Secret-looking files (.env*, keys, databases, logs) are never indexed.
* The artifact index is a derived cache: ``revoke_root`` removes it; ``scan_root``
  can always rebuild it.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import subprocess
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.workspace import WorkspaceArtifact, WorkspaceRoot

DEFAULT_MAX_FILES = 20_000
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_EXCERPT = 1200
DEFAULT_HASH_MAX_BYTES = 1024 * 1024
TEXT_READ_MAX_BYTES = 256 * 1024

EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nyc_output", "dist",
    "build", ".next", ".nuxt", "site-packages", ".idea", ".vscode", "coverage",
    "htmlcov", ".conciencia", "target", ".gradle", ".terraform",
}
EXCLUDED_FILE_PATTERNS = (
    r"^\.env($|\.)", r"\.pem$", r"\.key$", r"\.p12$", r"\.pfx$", r"^id_(rsa|ed25519|dsa|ecdsa)",
    r"\.db$", r"\.sqlite3?$", r"\.bak$", r"\.log$", r"^\.tracking_sync_token$",
)
PROTECTED_PATHS = {"etc", "var", "usr", "bin", "sbin", "sys", "proc", "boot", "dev"}

LANGUAGE_BY_EXT = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript",
    ".tsx": "typescript", ".go": "go", ".rs": "rust", ".java": "java", ".rb": "ruby",
    ".php": "php", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp",
    ".sh": "shell", ".ps1": "powershell", ".sql": "sql", ".html": "html", ".css": "css",
    ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".md": "markdown",
}
CODE_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".rb", ".php", ".c", ".h", ".cpp", ".hpp", ".cs", ".sh", ".ps1", ".sql"}
DOC_EXTS = {".md", ".rst", ".txt", ".adoc"}
CONFIG_EXTS = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".XML".lower(), ".conf", ".lock"}
DATA_EXTS = {".csv", ".tsv", ".parquet", ".xml"}

STACK_MARKERS = {
    "pyproject.toml": "python", "requirements.txt": "python", "setup.py": "python",
    "package.json": "node", "tsconfig.json": "typescript", "go.mod": "go",
    "Cargo.toml": "rust", "pom.xml": "java", "composer.json": "php",
    "Dockerfile": "docker", "docker-compose.yml": "docker", "docker-compose.yaml": "docker",
    "Makefile": "make",
}


# ---------------------------------------------------------------------------
# path safety / normalization
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def canonical_path(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def refuse_reason(path: Path) -> Optional[str]:
    """Return a reason when the path is too broad/protected to be a root."""
    p = canonical_path(path)
    home = canonical_path(Path.home())
    protected = {home, home.parent, Path(p.anchor) if p.anchor else None}
    if os.name == "nt":
        for env in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)"):
            value = os.getenv(env)
            if value:
                protected.add(canonical_path(value))
    if p in protected or p == Path(p.anchor):
        return "path is a filesystem/drive root, the user home directory or a protected system folder"
    if os.name == "nt" and len(p.parts) <= 2:
        return "path is too broad; register a specific project or folder"
    if os.name != "nt" and p.parts[:2] in {("/", "etc"), ("/", "usr"), ("/", "var"), ("/", "bin")}:
        return "system directory; register a specific project or folder"
    return None


def _normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").casefold())


def _iso(value) -> Optional[str]:
    return value.isoformat() if value else None


# ---------------------------------------------------------------------------
# registry operations
# ---------------------------------------------------------------------------

def _ensure_project(db: Session, name: str) -> Project:
    wanted = _normalized(name)
    for project in db.query(Project).all():
        if _normalized(project.name) == wanted:
            return project
    project = Project(name=name[:255], description="Registered from a local workspace root")
    db.add(project)
    db.flush()
    return project


def _root_dict(db: Session, root: WorkspaceRoot, *, artifacts: Optional[int] = None) -> dict:
    if artifacts is None:
        artifacts = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == root.id).count()
    project = db.query(Project).filter(Project.id == root.project_id).first() if root.project_id else None
    return {
        "id": str(root.id),
        "short_id": str(root.id)[:8],
        "label": root.label,
        "path": root.path,
        "kind": root.kind,
        "active": bool(root.active),
        "uid": root.uid,
        "policy": root.policy or "local-only",
        "project_id": str(root.project_id) if root.project_id else None,
        "project": project.name if project else None,
        "artifacts": artifacts,
        "stats": root.stats or {},
        "created_at": _iso(root.created_at),
        "last_scanned_at": _iso(root.last_scanned_at),
    }


def add_root(
    db: Session,
    path: str | Path,
    *,
    label: Optional[str] = None,
    kind: str = "folder",
    project_id: Optional[str] = None,
    exclude_globs: Optional[Iterable[str]] = None,
) -> dict:
    """Register an explicitly authorized folder (or project root). Idempotent."""
    canonical = canonical_path(path)
    if not canonical.exists() or not canonical.is_dir():
        raise ValueError(f"not a directory: {canonical}")
    reason = refuse_reason(canonical)
    if reason:
        raise ValueError(f"refusing to register root: {reason} ({canonical})")
    if kind not in {"folder", "project"}:
        raise ValueError("kind must be 'folder' or 'project'")

    existing = (
        db.query(WorkspaceRoot)
        .filter(WorkspaceRoot.path == str(canonical), WorkspaceRoot.active.is_(True))
        .first()
    )
    if existing:
        result = _root_dict(db, existing)
        result["existing"] = True
        return result

    name = (label or canonical.name or "workspace").strip()
    project = None
    if project_id:
        project = db.query(Project).filter(Project.id == project_id).first() if hasattr(Project.id, "type") else None
        if project is None:
            raise ValueError(f"project not found: {project_id}")
    elif kind == "project":
        project = _ensure_project(db, name)

    import uuid as _uuid

    root = WorkspaceRoot(
        label=name[:200],
        path=str(canonical),
        kind=kind,
        project_id=project.id if project else None,
        exclude_globs=list(exclude_globs or []),
        stats={},
        uid=_uuid.uuid4().hex,
        policy="local-only",
    )
    db.add(root)
    db.commit()
    db.refresh(root)
    result = _root_dict(db, root, artifacts=0)
    result["existing"] = False
    return result


POLICIES = ("local-only", "connected", "synchronized")


def set_policy(db: Session, ref: str, policy: str) -> dict:
    """Set a workspace policy (local-only | connected | synchronized). Local state only; no network."""
    if policy not in POLICIES:
        raise ValueError(f"invalid policy: {policy} (valid: {', '.join(POLICIES)})")
    root = find_root(db, ref)
    if root is None:
        raise ValueError(f"workspace root not found: {ref}")
    root.policy = policy
    db.commit()
    db.refresh(root)
    return _root_dict(db, root)


def list_roots(db: Session, *, include_revoked: bool = False) -> list[dict]:
    q = db.query(WorkspaceRoot)
    if not include_revoked:
        q = q.filter(WorkspaceRoot.active.is_(True))
    rows = q.order_by(WorkspaceRoot.created_at.asc()).all()
    counts = dict(
        db.query(WorkspaceArtifact.root_id, func_count(WorkspaceArtifact.id)).group_by(WorkspaceArtifact.root_id).all()
    ) if rows else {}
    return [_root_dict(db, r, artifacts=counts.get(r.id, 0)) for r in rows]


def func_count(col):
    from sqlalchemy import func

    return func.count(col)


def find_root(db: Session, ref: str, *, include_revoked: bool = False) -> Optional[WorkspaceRoot]:
    ref = (ref or "").strip()
    if not ref:
        return None
    q = db.query(WorkspaceRoot)
    if not include_revoked:
        q = q.filter(WorkspaceRoot.active.is_(True))
    candidates = q.all()
    ref_norm = _normalized(ref)
    for root in candidates:
        if str(root.id).startswith(ref) or str(root.id).replace("-", "").startswith(ref_norm):
            return root
    for root in candidates:
        if _normalized(root.label) == ref_norm:
            return root
    for root in candidates:
        if Path(root.path).name.lower() == ref.lower() or root.path == ref:
            return root
    return None


def revoke_root(db: Session, ref: str) -> dict:
    """Revoke a root: deactivate it and purge its derived index entries."""
    root = find_root(db, ref, include_revoked=True)
    if root is None:
        raise ValueError(f"workspace root not found: {ref}")
    removed = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == root.id).delete()
    _fts_delete_root(db, str(root.id))
    packs_removed = _purge_derived_context_packs(db, root)
    root.active = False
    db.commit()
    return {"id": str(root.id), "label": root.label, "path": root.path, "active": False,
            "indexed_removed": removed, "context_packs_removed": packs_removed}


def _purge_derived_context_packs(db: Session, root: WorkspaceRoot) -> int:
    """Delete context packs derived from a root's content when the root is revoked."""
    from app.models.context_pack import ContextPack

    removed = 0
    try:
        rows = db.query(ContextPack).all()
    except Exception:  # noqa: BLE001 - table may not exist in isolated unit tests
        return 0
    for pack in rows:
        content = pack.content if isinstance(pack.content, dict) else {}
        target = content.get("target") if isinstance(content, dict) else None
        refs = content.get("refs") if isinstance(content, dict) else None
        derived_from_root = (
            content.get("root_id") == str(root.id)
            or (isinstance(target, dict) and target.get("path") == root.path)
            or (isinstance(refs, list) and any(isinstance(r, dict) and r.get("root_id") == str(root.id) for r in refs))
        )
        if derived_from_root:
            db.delete(pack)
            removed += 1
    return removed


# ---------------------------------------------------------------------------
# scanning / inventory
# ---------------------------------------------------------------------------

def _is_excluded_file(name: str) -> bool:
    low = name.lower()
    for pattern in EXCLUDED_FILE_PATTERNS:
        if re.search(pattern, low):
            return True
    return False


def _classify(rel_path: str, name: str) -> tuple[Optional[str], str]:
    ext = Path(name).suffix.lower()
    low = name.lower()
    if low == "dockerfile" or low.startswith("docker-compose"):
        return "docker", "infra"
    if low in {"makefile", "justfile"}:
        return None, "build"
    language = LANGUAGE_BY_EXT.get(ext)
    if low.startswith("test_") or low.endswith("_test.py") or ".test." in low or ".spec." in low:
        return language, "test"
    if ext in CODE_EXTS:
        return language, "code"
    if ext in DOC_EXTS:
        return language, "docs"
    if ext in CONFIG_EXTS:
        return language, "config"
    if ext in DATA_EXTS:
        return language, "data"
    return language, "other"


_SECRET_REDACTIONS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "[REDACTED_KEY]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED_TOKEN]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b\s*[:=]\s*[\"\']?[^\s\"\']{6,}"), r"\1=[REDACTED]"),
)


def redact_secrets(text_value: str) -> str:
    """Redact secret-looking values from excerpts before they are stored/returned."""
    out = text_value or ""
    for pattern, replacement in _SECRET_REDACTIONS:
        out = pattern.sub(replacement, out)
    return out


def _read_excerpt(path: Path, max_excerpt: int) -> Optional[str]:
    try:
        if path.stat().st_size > TEXT_READ_MAX_BYTES:
            return None
        with open(path, "rb") as fh:
            raw = fh.read(min(TEXT_READ_MAX_BYTES, max_excerpt * 4))
        if b"\x00" in raw[:1024]:
            return None
        text_value = raw.decode("utf-8", errors="ignore")
        return redact_secrets(text_value)[:max_excerpt] or None
    except OSError:
        return None


def scan_root(
    db: Session,
    root: WorkspaceRoot,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_excerpt: int = DEFAULT_MAX_EXCERPT,
    hash_max_bytes: int = DEFAULT_HASH_MAX_BYTES,
    force: bool = False,
) -> dict:
    """Walk one authorized root and update its artifact index incrementally (v0.7.0).

    Unchanged files (same size + mtime within 1s) are reused without re-reading; new/changed
    files are re-hashed and re-extracted; deleted files are removed. Never runs project code.
    """
    import uuid as _uuid

    started = time.time()
    base = canonical_path(root.path)
    if not base.exists() or not base.is_dir():
        raise ValueError(f"root path no longer exists: {base}")

    exclude_globs = list(root.exclude_globs or [])
    existing = {}
    if not force:
        for row in db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == root.id).all():
            existing[row.rel_path] = row

    stats = {"files": 0, "bytes": 0, "dirs": 0, "skipped_excluded": 0, "skipped_secret": 0,
             "truncated": False, "errors": 0, "duration_ms": 0,
             "reused": 0, "new": 0, "updated": 0, "removed": 0}
    seen: set[str] = set()
    new_rows: list[dict] = []
    updates: list[dict] = []
    fts_rows: list[dict] = []
    pending_dirs: list[Path] = [base]
    now = _now()

    while pending_dirs:
        if stats["files"] >= max_files or stats["bytes"] >= max_bytes:
            stats["truncated"] = True
            break
        current = pending_dirs.pop()
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name.lower())
        except OSError:
            stats["errors"] += 1
            continue
        for entry in entries:
            name = entry.name
            rel = Path(entry.path).relative_to(base).as_posix()
            if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat) for pat in exclude_globs):
                stats["skipped_excluded"] += 1
                continue
            try:
                if entry.is_symlink():
                    stats["skipped_excluded"] += 1
                    continue
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                stats["errors"] += 1
                continue
            if is_dir:
                if name in EXCLUDED_DIRS or name.startswith(".") or name.endswith(".egg-info"):
                    stats["skipped_excluded"] += 1
                    continue
                stats["dirs"] += 1
                pending_dirs.append(Path(entry.path))
                continue
            if _is_excluded_file(name):
                stats["skipped_secret"] += 1
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                stats["errors"] += 1
                continue
            if stats["files"] >= max_files or stats["bytes"] + st.st_size > max_bytes:
                stats["truncated"] = True
                break
            stats["files"] += 1
            stats["bytes"] += int(st.st_size)
            mtime_dt = datetime.utcfromtimestamp(st.st_mtime)
            prev = existing.get(rel)
            if (prev is not None and not force and int(prev.size or 0) == int(st.st_size)
                    and prev.mtime is not None and abs((prev.mtime - mtime_dt).total_seconds()) < 1):
                stats["reused"] += 1
                seen.add(rel)
                fts_rows.append({"rp": rel, "ex": prev.content_excerpt or "", "rid": str(root.id), "aid": str(prev.id)})
                continue
            language, category = _classify(rel, name)
            digest = None
            if st.st_size <= hash_max_bytes:
                try:
                    h = hashlib.sha256()
                    with open(entry.path, "rb") as fh:
                        for chunk in iter(lambda: fh.read(65536), b""):
                            h.update(chunk)
                    digest = h.hexdigest()
                except OSError:
                    stats["errors"] += 1
            excerpt = _read_excerpt(Path(entry.path), max_excerpt) if category in {"code", "docs", "config", "test"} else None
            seen.add(rel)
            if prev is not None:
                stats["updated"] += 1
                updates.append({"id": prev.id, "size": int(st.st_size), "mtime": mtime_dt, "sha256": digest,
                                "language": language, "category": category, "content_excerpt": excerpt,
                                "indexed_at": now})
                art_id = prev.id
            else:
                stats["new"] += 1
                art_id = _uuid.uuid4()
                new_rows.append({"id": art_id, "root_id": root.id, "rel_path": rel, "kind": "file",
                                 "size": int(st.st_size), "mtime": mtime_dt, "sha256": digest,
                                 "language": language, "category": category, "content_excerpt": excerpt,
                                 "indexed_at": now})
            fts_rows.append({"rp": rel, "ex": excerpt or "", "rid": str(root.id), "aid": str(art_id)})

    removed_paths = [rp for rp in existing if rp not in seen]
    for i in range(0, len(removed_paths), 500):
        db.query(WorkspaceArtifact).filter(
            WorkspaceArtifact.root_id == root.id,
            WorkspaceArtifact.rel_path.in_(removed_paths[i:i + 500]),
        ).delete(synchronize_session=False)
    stats["removed"] = len(removed_paths)

    if updates:
        db.bulk_update_mappings(WorkspaceArtifact, updates)
    if new_rows:
        db.bulk_insert_mappings(WorkspaceArtifact, new_rows)
    db.flush()
    _fts_rebuild_rows(db, str(root.id), fts_rows)

    stats["duration_ms"] = int((time.time() - started) * 1000)
    stats["stack"] = detect_stack(base)
    root.stats = stats
    root.last_scanned_at = now
    db.commit()
    return stats


def detect_stack(path: Path, *, max_depth: int = 2, max_projects: int = 30) -> dict:
    """Detect stack from the root and nested manifests (monorepos). Read-only; no code executed."""
    root = Path(path)
    markers: list[dict] = []
    projects: list[dict] = []
    pending: list[tuple[Path, int]] = [(root, 0)]
    visited = 0
    while pending and visited < max_projects * 8:
        current, depth = pending.pop(0)
        visited += 1
        try:
            entries = sorted(current.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            continue
        names = {x.name for x in entries if x.is_file()}
        dir_markers = []
        rel_dir = "." if current == root else current.relative_to(root).as_posix()
        for marker, stack in STACK_MARKERS.items():
            if marker in names:
                dir_markers.append({"dir": rel_dir, "marker": marker, "stack": stack})
        if dir_markers:
            markers.extend(dir_markers[:12])
            projects.append({"dir": rel_dir, "stacks": sorted({m["stack"] for m in dir_markers})})
            if len(projects) >= max_projects:
                break
        if depth < max_depth:
            for entry in entries:
                if entry.name.startswith(".") or entry.name in EXCLUDED_DIRS:
                    continue
                try:
                    if entry.is_dir() and not entry.is_symlink():
                        pending.append((entry, depth + 1))
                except OSError:
                    continue
    stacks = sorted({m["stack"] for m in markers})
    return {
        "markers": markers[:30],
        "stacks": stacks,
        "projects": projects[:max_projects],
        "nested_projects": len([p for p in projects if p["dir"] != "."]),
    }


def _git(cwd: Path, *args: str, timeout: int = 4) -> Optional[str]:
    try:
        proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()
    except Exception:  # noqa: BLE001 - discovery must never crash on missing git
        return None


def git_facts(path: Path) -> dict:
    git_dir = _git(path, "rev-parse", "--git-dir")
    if git_dir is None:
        return {"is_repo": False}
    # A repo with no commits yet still has a branch (symbolic-ref), so use it as fallback.
    branch = _git(path, "rev-parse", "--abbrev-ref", "HEAD") or _git(path, "symbolic-ref", "--short", "HEAD") or ""
    head = _git(path, "rev-parse", "--short", "HEAD") or None
    log = _git(path, "log", "-1", "--format=%cI%x1f%s")
    dirty = _git(path, "status", "--porcelain")
    last_date, _, subject = (log or "").partition("\x1f")
    return {
        "is_repo": True,
        "branch": branch,
        "head": head,
        "last_commit_at": last_date or None,
        "last_commit_subject": subject or None,
        "dirty_files": len([line for line in (dirty or "").splitlines() if line.strip()]),
    }


def project_inventory(db: Session, root_ref: Optional[str] = None) -> dict:
    if root_ref:
        root = find_root(db, root_ref)
        if root is None:
            raise ValueError(f"workspace root not found: {root_ref}")
        roots = [root]
    else:
        roots = db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).all()

    result = {"roots": [], "totals": {"files": 0, "bytes": 0}, "by_category": {}, "by_language": {}, "top_dirs": {}}
    for root in roots:
        rows = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == root.id).all()
        cats: dict[str, int] = {}
        langs: dict[str, int] = {}
        tops: dict[str, int] = {}
        size = 0
        for a in rows:
            cats[a.category or "other"] = cats.get(a.category or "other", 0) + 1
            if a.language:
                langs[a.language] = langs.get(a.language, 0) + 1
            top = a.rel_path.split("/", 1)[0] if "/" in a.rel_path else "."
            tops[top] = tops.get(top, 0) + 1
            size += int(a.size or 0)
        result["roots"].append({
            **_root_dict(db, root, artifacts=len(rows)),
            "by_category": cats,
            "by_language": langs,
            "truncated": bool((root.stats or {}).get("truncated")),
        })
        result["totals"]["files"] += len(rows)
        result["totals"]["bytes"] += size
        for k, v in cats.items():
            result["by_category"][k] = result["by_category"].get(k, 0) + v
        for k, v in langs.items():
            result["by_language"][k] = result["by_language"].get(k, 0) + v
        for k, v in sorted(tops.items(), key=lambda kv: -kv[1])[:12]:
            result["top_dirs"][k] = result["top_dirs"].get(k, 0) + v
    result["by_language"] = dict(sorted(result["by_language"].items(), key=lambda kv: -kv[1]))
    result["top_dirs"] = dict(sorted(result["top_dirs"].items(), key=lambda kv: -kv[1])[:12])
    return result


# ---------------------------------------------------------------------------
# local lexical search (SQLite FTS5 when available, LIKE fallback otherwise)
# ---------------------------------------------------------------------------

_FTS_STATE: dict[str, bool] = {}


def _is_sqlite(db: Session) -> bool:
    try:
        return db.get_bind().dialect.name == "sqlite"
    except Exception:  # noqa: BLE001
        return False


def _fts_available(db: Session) -> bool:
    key = "fts"
    if key in _FTS_STATE:
        return _FTS_STATE[key]
    available = False
    if _is_sqlite(db):
        try:
            db.execute(text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS workspace_fts USING fts5("
                "rel_path, excerpt, root_id UNINDEXED, artifact_id UNINDEXED, tokenize='unicode61')"
            ))
            db.commit()
            available = True
        except Exception:  # noqa: BLE001 - FTS5 not compiled in sqlite build
            db.rollback()
            available = False
    _FTS_STATE[key] = available
    return available


def _fts_delete_root(db: Session, root_id: str) -> None:
    if not _fts_available(db):
        return
    try:
        db.execute(text("DELETE FROM workspace_fts WHERE root_id = :rid"), {"rid": root_id})
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


def _fts_rebuild_rows(db: Session, root_id: str, rows: list[dict]) -> None:
    """Batch (re)build of the FTS rows for one root (executemany)."""
    if not _fts_available(db):
        return
    try:
        db.execute(text("DELETE FROM workspace_fts WHERE root_id = :rid"), {"rid": root_id})
        if rows:
            db.execute(text("INSERT INTO workspace_fts (rel_path, excerpt, root_id, artifact_id) "
                            "VALUES (:rp, :ex, :rid, :aid)"), rows)
        db.commit()
    except Exception:  # noqa: BLE001 - search falls back to LIKE
        db.rollback()


def _fts_rebuild_root(db: Session, root_id: str, artifacts: list[WorkspaceArtifact]) -> None:
    if not _fts_available(db):
        return
    try:
        db.execute(text("DELETE FROM workspace_fts WHERE root_id = :rid"), {"rid": root_id})
        for a in artifacts:
            db.execute(
                text("INSERT INTO workspace_fts (rel_path, excerpt, root_id, artifact_id) VALUES (:rp, :ex, :rid, :aid)"),
                {"rp": a.rel_path, "ex": a.content_excerpt or "", "rid": root_id, "aid": str(a.id)},
            )
        db.commit()
    except Exception:  # noqa: BLE001 - search falls back to LIKE
        db.rollback()


def _fts_query(tokens: list[str]) -> str:
    return " AND ".join('"' + t.replace('"', "") + '"' for t in tokens if t)


def _snippet(text_value: str, tokens: list[str], width: int = 80) -> str:
    low = (text_value or "").lower()
    pos = -1
    for tok in tokens:
        pos = low.find(tok)
        if pos >= 0:
            break
    if pos < 0:
        return (text_value or "")[:width * 2].strip()
    start = max(0, pos - width // 2)
    return ("…" if start else "") + (text_value or "")[start:start + width * 2].strip().replace("\n", " ")


def search(
    db: Session,
    query: str,
    *,
    project: Optional[str] = None,
    root_ref: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = 10,
) -> dict:
    """Lexical local search over indexed artifacts of ACTIVE roots only."""
    query = (query or "").strip()
    if not query:
        raise ValueError("query is required")
    tokens = [t for t in re.split(r"\s+", query.lower()) if t][:8]
    limit = max(1, min(int(limit or 10), 50))

    root_ids: Optional[set[str]] = None
    if root_ref:
        root = find_root(db, root_ref)
        if root is None:
            raise ValueError(f"workspace root not found: {root_ref}")
        root_ids = {str(root.id)}
    if project:
        wanted = _normalized(project)
        ids = set()
        for r in db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).all():
            proj = db.query(Project).filter(Project.id == r.project_id).first() if r.project_id else None
            if proj and wanted and (wanted in _normalized(proj.name) or wanted in _normalized(r.label)):
                ids.add(str(r.id))
        root_ids = ids if root_ids is None else (root_ids & ids)
        if not root_ids:
            return {"query": query, "backend": "none", "count": 0, "results": []}

    fts_used = False
    rows: list[tuple[WorkspaceArtifact, WorkspaceRoot]] = []
    if _fts_available(db):
        try:
            sql = [
                "SELECT a.id AS aid, a.root_id AS rid, a.rel_path AS rel, a.category AS cat,",
                " a.language AS lang, a.size AS size, a.mtime AS mtime, a.sha256 AS sha,",
                " a.content_excerpt AS excerpt",
                " FROM workspace_fts f JOIN workspace_artifacts a ON a.id = f.artifact_id",
                " JOIN workspace_roots r ON r.id = a.root_id",
                " WHERE workspace_fts MATCH :q AND r.active = 1",
            ]
            params: dict[str, Any] = {"q": _fts_query(tokens), "lim": limit}
            if root_ids is not None:
                sql.append(" AND a.root_id IN :rids")
            if category:
                sql.append(" AND a.category = :cat")
                params["cat"] = category
            sql.append(" ORDER BY rank LIMIT :lim")
            stmt = text("".join(sql))
            if root_ids is not None:
                stmt = stmt.bindparams(bindparam_rids(root_ids))
            res = db.execute(stmt, params).mappings().all()
            fts_used = True
            found_ids = [str(r["aid"]) for r in res]
            if found_ids:
                arts = {str(a.id): a for a in db.query(WorkspaceArtifact).filter(
                    WorkspaceArtifact.id.in_([r["aid"] for r in res])).all()}
                for r in res:
                    art = arts.get(str(r["aid"]))
                    if art is not None:
                        rows.append((art, None))
        except Exception:  # noqa: BLE001 - fall back to LIKE
            db.rollback()
            rows = []
            fts_used = False

    if not fts_used or not rows:
        like_terms = [f"%{t}%" for t in tokens]
        q = db.query(WorkspaceArtifact).join(WorkspaceRoot, WorkspaceRoot.id == WorkspaceArtifact.root_id)
        q = q.filter(WorkspaceRoot.active.is_(True))
        if root_ids is not None:
            q = q.filter(WorkspaceArtifact.root_id.in_([r for r in root_ids]))
        if category:
            q = q.filter(WorkspaceArtifact.category == category)
        from sqlalchemy import or_

        # AND across tokens (each token must appear in path or excerpt): no false positives.
        for t in like_terms:
            q = q.filter(or_(WorkspaceArtifact.rel_path.ilike(t), WorkspaceArtifact.content_excerpt.ilike(t)))
        rows = [(a, None) for a in q.order_by(WorkspaceArtifact.rel_path.asc()).limit(limit).all()]

    roots_by_id = {}
    if rows:
        ids = {a.root_id for a, _ in rows}
        roots_by_id = {str(r.id): r for r in db.query(WorkspaceRoot).filter(WorkspaceRoot.id.in_(ids)).all()}
    results = []
    seen = set()
    for art, _ in rows:
        if str(art.id) in seen:
            continue
        seen.add(str(art.id))
        root = roots_by_id.get(str(art.root_id))
        if root is None or not root.active:
            continue
        results.append({
            "root_id": str(root.id),
            "root_label": root.label,
            "rel_path": art.rel_path,
            "uri": Path(root.path, art.rel_path).as_posix(),
            "category": art.category,
            "language": art.language,
            "size": int(art.size or 0),
            "mtime": _iso(art.mtime),
            "sha256": art.sha256,
            "snippet": _snippet(art.content_excerpt or "", tokens),
            "source": "workspace_artifact",
        })
        if len(results) >= limit:
            break
    return {"query": query, "backend": "fts5" if fts_used and results else "like", "count": len(results), "results": results}


def bindparam_rids(root_ids: set[str]):
    from sqlalchemy import bindparam

    return bindparam("rids", expanding=True)


# ---------------------------------------------------------------------------
# doctor / summary
# ---------------------------------------------------------------------------

def recent_artifacts(db: Session, *, limit: int = 10, root_ref: Optional[str] = None) -> dict:
    """Most recently modified indexed files across ACTIVE roots (files.recent shell intent)."""
    limit = max(1, min(int(limit or 10), 50))
    q = (
        db.query(WorkspaceArtifact, WorkspaceRoot)
        .join(WorkspaceRoot, WorkspaceRoot.id == WorkspaceArtifact.root_id)
        .filter(WorkspaceRoot.active.is_(True))
    )
    if root_ref:
        root = find_root(db, root_ref)
        if root is None:
            raise ValueError(f"workspace root not found: {root_ref}")
        q = q.filter(WorkspaceArtifact.root_id == root.id)
    rows = q.order_by(WorkspaceArtifact.mtime.desc()).limit(limit).all()
    items = [
        {
            "root_label": root.label,
            "rel_path": art.rel_path,
            "uri": Path(root.path, art.rel_path).as_posix(),
            "category": art.category,
            "language": art.language,
            "size": int(art.size or 0),
            "mtime": _iso(art.mtime),
            "sha256": art.sha256,
        }
        for art, root in rows
    ]
    return {"count": len(items), "items": items, "source": "workspace_artifacts (active roots)"}


def workspace_doctor(db: Session, ref: Optional[str] = None) -> dict:
    """Deterministic diagnosis of registered roots. Read-only."""
    roots = []
    if ref:
        root = find_root(db, ref)
        if root is None:
            raise ValueError(f"workspace root not found: {ref}")
        roots = [root]
    else:
        roots = db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).all()

    reports = []
    overall = "READY"
    for root in roots:
        path = canonical_path(root.path)
        checks = []

        def add(name: str, ok: bool, detail: str, state: str | None = None):
            checks.append({"name": name, "state": state or ("ready" if ok else "blocked"), "detail": detail})

        exists = path.is_dir()
        add("path", exists, str(path) if exists else f"missing: {path}")
        if exists:
            readable = os.access(path, os.R_OK | os.X_OK)
            add("readable", readable, "read access ok" if readable else "no read permission")
            facts = git_facts(path) if readable else {"is_repo": False}
            if facts.get("is_repo"):
                add("git", True, f"branch {facts.get('branch')} @ {facts.get('head')} · dirty={facts.get('dirty_files')}")
            else:
                add("git", False, "not a git repository", state="degraded")
            meta = (path / ".conciencia" / "project.yaml").is_file()
            add("metadata", meta, ".conciencia/project.yaml present" if meta else "no .conciencia metadata (optional; run `conciencia init`)",
                state="ready")  # optional metadata: recommendation, never a critical degradation
            stack = detect_stack(path)
            add("stack", bool(stack["stacks"]), ", ".join(stack["stacks"]) or "no stack markers detected",
                state="ready" if stack["stacks"] else "degraded")
            count = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == root.id).count()
            add("index", count > 0, f"{count} artifacts indexed" if count else "index empty: run `conciencia workspace scan`",
                state="ready" if count else "not_initialized")
            project = db.query(Project).filter(Project.id == root.project_id).first() if root.project_id else None
            if project:
                add("project", True, f"project '{project.name}'")
            elif root.kind == "folder":
                add("project", True, "folder root (no project link required)")
            else:
                add("project", False, "no project linked", state="degraded")
        root_state = "READY"
        if any(c["state"] == "blocked" for c in checks):
            root_state = "BLOCKED"
        elif any(c["state"] in {"degraded", "not_initialized"} for c in checks):
            root_state = "DEGRADED"
        if root_state == "BLOCKED":
            overall = "BLOCKED"
        elif root_state == "DEGRADED" and overall == "READY":
            overall = "DEGRADED"
        reports.append({"root": _root_dict(db, root), "state": root_state, "checks": checks})

    if not roots:
        overall = "NOT_INITIALIZED"
    return {"state": overall, "roots": reports,
            "next_steps": ["conciencia workspace add <path>"] if not roots else []}


def workspace_summary(db: Session, ref: Optional[str] = None, *, mission_limit: int = 5) -> dict:
    """Summary that separates observed facts, inferences and unavailable data."""
    from app.models.deliverable import Deliverable
    from app.models.mission import Mission
    from app.models.signal import Evidence, Signal

    roots = []
    inferred: list[str] = []
    unavailable: list[str] = []
    sources: list[dict] = []

    if ref:
        root = find_root(db, ref)
        if root is None:
            raise ValueError(f"workspace root not found: {ref}")
        selected = [root]
    else:
        selected = db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).all()

    for root in selected:
        path = canonical_path(root.path)
        artifact_count = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == root.id).count()
        row = {
            "id": str(root.id), "label": root.label, "path": root.path, "kind": root.kind,
            "indexed_artifacts": artifact_count,
            "last_scanned_at": _iso(root.last_scanned_at),
            "stacks": (root.stats or {}).get("stack", {}).get("stacks", []),
        }
        facts = git_facts(path) if path.is_dir() else {"is_repo": False}
        if facts.get("is_repo"):
            row["git"] = {k: facts.get(k) for k in ("branch", "head", "last_commit_at", "last_commit_subject", "dirty_files")}
            sources.append({"kind": "git", "ref": f"{root.path}@{facts.get('head')}"})
        else:
            row["git"] = None
            unavailable.append(f"git facts unavailable for '{root.label}' (not a git repository)")
        if artifact_count == 0:
            unavailable.append(f"artifact index empty for '{root.label}' (run `conciencia workspace scan`)")
        if row["stacks"]:
            inferred.append(f"'{root.label}' stack inferred from marker files: {', '.join(row['stacks'])}")
        sources.append({"kind": "filesystem", "ref": root.path})
        roots.append(row)

    missions = db.query(Mission).order_by(Mission.created_at.desc()).limit(50).all()
    by_status: dict[str, int] = {}
    for m in missions:
        by_status[m.status] = by_status.get(m.status, 0) + 1
    pending_statuses = {"draft", "planned", "ready", "running", "waiting_approval"}
    pending_missions = [m for m in missions if m.status in pending_statuses]
    recent = [{"id": str(m.id), "name": m.name, "status": m.status, "type": m.type,
               "outcome_summary": (m.outcome or {}).get("summary") if isinstance(m.outcome, dict) else None}
              for m in missions[:mission_limit]]
    sources.append({"kind": "database", "ref": "missions"})

    deliverables = db.query(Deliverable).count()
    signals = db.query(Signal).count()
    evidence = db.query(Evidence).count()

    return {
        "observed": {
            "roots": roots,
            "missions": {"total": len(missions), "by_status": by_status, "recent": recent,
                         "pending": len(pending_missions)},
            "deliverables": deliverables,
            "signals": signals,
            "evidence": evidence,
            "counts": {"roots": len(roots), "artifacts": sum(r["indexed_artifacts"] for r in roots)},
        },
        "inferred": inferred,
        "unavailable": unavailable,
        "sources": sources,
    }
