"""Cross-platform configuration and path resolution for Conciencia Platform.

Windows, Linux and macOS are supported. Paths containing spaces and non-ASCII
characters are handled (all resolution goes through ``pathlib``).

Configuration precedence for the database (highest first):

1. Explicit argument (CLI flag such as ``--db`` / function argument).
2. Environment variable ``DATABASE_URL``.
3. Environment variable ``CONCIENCIA_LOCAL_MODE=1`` (+ optional
   ``CONCIENCIA_LOCAL_DB``) -> local SQLite database.
4. ``$CONCIENCIA_HOME/config.json`` with ``{"mode": "local"}``.
5. Default: the PostgreSQL ``DATABASE_URL`` from ``app.config``.

Relative SQLite URLs are resolved against ``CONCIENCIA_WORKSPACE`` when set,
otherwise against the current working directory at call time. They are never
resolved against the package installation directory (that produced the
``backend/backend/missioncontrol.db`` bug reported as DX-004).
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Optional, Tuple

APP_DIR_NAME = ".conciencia"
_DEFAULT_LOCAL_DB_NAME = "conciencia.db"
_WIN_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")


def conciencia_home() -> Path:
    """Directory that holds per-user Conciencia data and configuration."""
    raw = (os.getenv("CONCIENCIA_HOME") or "").strip()
    base = Path(raw).expanduser() if raw else (Path.home() / APP_DIR_NAME)
    return base


def data_dir() -> Path:
    """Per-user data directory (independent from the repository)."""
    path = conciencia_home() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_local_db_path() -> Path:
    """Default SQLite database path for local CLI / demo usage."""
    raw = (os.getenv("CONCIENCIA_LOCAL_DB") or "").strip()
    if raw:
        candidate = _expand(raw)
        if candidate.is_absolute() or _WIN_ABS_RE.match(raw):
            return candidate
        return (workspace_root() / candidate).resolve()
    return (data_dir() / _DEFAULT_LOCAL_DB_NAME).resolve()


def workspace_root(explicit: Optional[str] = None) -> Path:
    """Workspace base directory used to resolve relative paths."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = (os.getenv("CONCIENCIA_WORKSPACE") or "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return Path.cwd().resolve()


def home_config() -> dict:
    """Read ``$CONCIENCIA_HOME/config.json`` (empty dict when absent/invalid)."""
    path = conciencia_home() / "config.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_home_config(data: dict) -> Path:
    """Persist ``$CONCIENCIA_HOME/config.json`` merging with existing values."""
    path = conciencia_home() / "config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = {**home_config(), **data}
    path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _expand(raw: str) -> Path:
    return Path(raw).expanduser()


def _is_absolute_db_path(raw: str) -> bool:
    if raw.startswith("/") or _WIN_ABS_RE.match(raw):
        return True
    try:
        return Path(raw).is_absolute()
    except (OSError, ValueError):  # pragma: no cover - defensive
        return False


def normalize_database_url(url: str, base_dir: Optional[str | Path] = None) -> str:
    """Normalize a database URL.

    - SQLite relative paths become absolute, resolved against ``base_dir``
      (or :func:`workspace_root`).
    - Windows drive paths are emitted in forward-slash form which SQLAlchemy
      understands on every platform.
    - Non-SQLite URLs are returned unchanged.
    """
    url = (url or "").strip()
    if not url.startswith("sqlite"):
        return url
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        # sqlite:// (in-memory / URI form) - leave untouched
        return url

    raw = url[len(prefix):]
    if raw in {":memory:", ""} or raw.startswith("file:"):
        return url

    normalized_raw = raw.replace("\\", "/")
    if _is_absolute_db_path(normalized_raw):
        return f"sqlite:///{normalized_raw}"

    base = Path(base_dir).expanduser().resolve() if base_dir else workspace_root()
    resolved = (base / raw).resolve()
    return f"sqlite:///{resolved.as_posix()}"


def sqlite_path_from_url(url: str) -> Optional[Path]:
    """Return the filesystem path of a SQLite URL (None for memory/other)."""
    if not url.startswith("sqlite:///"):
        return None
    raw = url[len("sqlite:///"):]
    if raw in {":memory:", ""} or raw.startswith("file:"):
        return None
    return Path(raw)


def local_mode_requested() -> bool:
    flag = (os.getenv("CONCIENCIA_LOCAL_MODE") or "").strip().lower()
    if flag in {"1", "true", "yes", "on", "local", "demo", "sqlite"}:
        return True
    return str(home_config().get("mode") or "").strip().lower() in {"local", "demo", "sqlite"}


def local_database_url(base_dir: Optional[str | Path] = None) -> str:
    """SQLite URL for the local profile (``conciencia setup --local``)."""
    raw = (os.getenv("CONCIENCIA_LOCAL_DB") or "").strip()
    if raw:
        url = normalize_database_url(f"sqlite:///{raw}", base_dir)
        return url
    return f"sqlite:///{default_local_db_path().as_posix()}"


def resolve_database_url(
    explicit: Optional[str] = None,
    base_dir: Optional[str | Path] = None,
) -> Tuple[str, str]:
    """Resolve the effective database URL and where it came from.

    Returns ``(url, source)`` where ``source`` is one of ``explicit``,
    ``env:DATABASE_URL``, ``env:CONCIENCIA_LOCAL_MODE``, ``config:local`` or
    ``default``.
    """
    if explicit:
        return normalize_database_url(explicit, base_dir), "explicit"

    env_url = (os.getenv("DATABASE_URL") or "").strip()
    if env_url:
        return normalize_database_url(env_url, base_dir), "env:DATABASE_URL"

    flag = (os.getenv("CONCIENCIA_LOCAL_MODE") or "").strip().lower()
    if flag in {"1", "true", "yes", "on", "local", "demo", "sqlite"}:
        return local_database_url(base_dir), "env:CONCIENCIA_LOCAL_MODE"

    if str(home_config().get("mode") or "").strip().lower() in {"local", "demo", "sqlite"}:
        return local_database_url(base_dir), "config:local"

    from app.config import DATABASE_URL as _default_url

    return _default_url, "default"


def platform_label() -> str:
    """Human readable platform label (used in doctor/benchmark output)."""
    return f"{sys.platform} ({os.name})"
