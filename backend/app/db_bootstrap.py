"""Unified, idempotent database bootstrap for Conciencia Platform.

One mechanism shared by the CLI (``conciencia setup --local``), the API
(``app.main`` lifespan) and Docker entrypoints.

Migration strategy (explicit, no hidden magic):

* PostgreSQL (production / self-hosted): Alembic revisions are authoritative.
  This module never touches ``alembic_version``; ``bootstrap_schema`` only
  creates missing tables (``create_all``) and adds missing columns additively
  (``sync_schema``) -- the same behaviour the API had before this change.
* SQLite (local CLI profile): schema is materialized from SQLAlchemy metadata
  (``create_all`` + additive ``sync_schema``). Alembic revisions are NOT
  stamped: the existing revisions are PostgreSQL-specific, so marking them as
  applied would be dishonest. Migrations for SQLite are therefore "recreate
  from metadata"; data is never dropped.

Properties guaranteed by :func:`bootstrap_database`:

* idempotent (safe to re-run; never deletes rows or drops tables),
* no HTTP server, no scheduler, no worker, no external integration,
* no API keys required (configures the deterministic ``simulated`` provider),
* actionable result dict and explicit failure details.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, inspect, text

# Tables required for a usable local workspace. If any is missing the database
# is NOT_READY (DX-006/DX-007: doctor must never query missing tables).
REQUIRED_TABLES = (
    "settings",
    "users",
    "agents",
    "projects",
    "tasks",
    "missions",
    "mission_runs",
    "workflows",
    "workflow_runs",
    "leads",
    "audit_events",
)

BOOTSTRAP_MARKER_KEY = "CONCIENCIA_BOOTSTRAP"

# States shared by doctor / status / health (see docs/releases/v0.6.1/DX_AUDIT.md)
STATE_READY = "READY"
STATE_DEGRADED = "DEGRADED"
STATE_NOT_INITIALIZED = "NOT_INITIALIZED"
STATE_BLOCKED = "BLOCKED"


def _register_all_models() -> None:
    """Import every model module so Base.metadata is complete."""
    import app.models  # noqa: F401  (package __init__ imports all models)
    # Models not re-exported by app.models.__init__ (kept for completeness)
    for module in (
        "app.models.context_pack",
        "app.models.cost_record",
        "app.models.decision",
        "app.models.policy",
    ):
        try:
            __import__(module)
        except Exception:  # noqa: BLE001 - optional model module
            pass


def _engine_from_url(url: str):
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs.pop("pool_pre_ping", None)
    else:
        kwargs.update({"pool_size": 10, "max_overflow": 20, "pool_recycle": 3600})
    return create_engine(url, **kwargs)


def bootstrap_schema(engine) -> dict:
    """Create missing tables + add missing columns. Never drops/alters data."""
    from app.database import Base
    from app.db_sync import sync_schema

    _register_all_models()
    before = set(inspect(engine).get_table_names())
    Base.metadata.create_all(bind=engine)
    after = set(inspect(engine).get_table_names())
    created = sorted(after - before)
    sync_ok = True
    sync_error = None
    try:
        sync_schema(engine, Base)
    except Exception as exc:  # noqa: BLE001 - sync_schema already swallows per-statement
        sync_ok = False
        sync_error = f"{type(exc).__name__}: {exc}"
    return {
        "created_tables": created,
        "table_count": len(after),
        "sync_schema_ok": sync_ok,
        "sync_schema_error": sync_error,
    }


def schema_status(db) -> dict:
    """Read-only schema inspection. Never raises, never mutates."""
    report = {
        "connected": False,
        "state": STATE_BLOCKED,
        "tables_present": [],
        "missing_tables": list(REQUIRED_TABLES),
        "reason": "",
        "action": None,
    }
    try:
        db.execute(text("SELECT 1"))
        report["connected"] = True
    except Exception as exc:  # noqa: BLE001
        report["reason"] = f"database unreachable: {type(exc).__name__}"
        report["action"] = "Check DATABASE_URL / run: conciencia setup --local"
        return report

    try:
        inspector = inspect(db.get_bind())
        tables = set(inspector.get_table_names())
    except Exception as exc:  # noqa: BLE001
        report["reason"] = f"schema inspection failed: {type(exc).__name__}"
        report["action"] = "Run: conciencia setup --local"
        return report

    present = sorted(t for t in REQUIRED_TABLES if t in tables)
    missing = [t for t in REQUIRED_TABLES if t not in tables]
    report["tables_present"] = present
    report["missing_tables"] = missing

    if not tables:
        report["state"] = STATE_NOT_INITIALIZED
        report["reason"] = "database is empty (no tables)"
        report["action"] = "conciencia setup --local"
    elif missing:
        report["state"] = STATE_NOT_INITIALIZED if len(present) == 0 else STATE_BLOCKED
        report["reason"] = f"missing tables: {', '.join(missing[:6])}" + (
            " ..." if len(missing) > 6 else ""
        )
        report["action"] = "conciencia setup --local"
    else:
        report["state"] = STATE_READY
        report["reason"] = "schema complete"
    return report


def _set_setting_if_absent(db, key: str, value: str) -> bool:
    """Create a Setting only when the key does not exist yet."""
    from app.models.setting import Setting

    row = db.query(Setting).filter(Setting.key == key).first()
    if row is not None:
        return False
    db.add(Setting(key=key, value=value))
    return True


def _ensure_simulated_provider(db) -> list[str]:
    """Configure the deterministic simulated provider without API keys.

    Only fills values that are absent: an explicit user configuration is
    never overwritten. If a real provider is already configured nothing is
    changed.
    """
    from app.models.setting import Setting

    changed = []
    current_provider = db.query(Setting).filter(Setting.key == "LLM_PROVIDER").first()
    env_provider = (os.getenv("LLM_PROVIDER") or "").strip().lower()
    has_real_provider = bool(env_provider) or bool(current_provider and current_provider.value)
    if has_real_provider and (env_provider or current_provider.value or "").strip().lower() != "simulated":
        return changed

    if _set_setting_if_absent(db, "LLM_PROVIDER", "simulated"):
        changed.append("LLM_PROVIDER=simulated")
    if _set_setting_if_absent(db, "LLM_MODEL", "simulated-deterministic"):
        changed.append("LLM_MODEL=simulated-deterministic")
    return changed


def _ensure_local_admin(db, *, create: bool) -> dict:
    """Create a local approver identity if the users table is empty.

    No static password is ever used: the password is random (or provided via
    CONCIENCIA_LOCAL_ADMIN_PASSWORD). Never touches an existing user.
    """
    from app.models.user import User

    # Hash with passlib directly: the local profile must not require the web
    # extras (fastapi / python-jose). Same bcrypt scheme as app.services.auth.
    from passlib.context import CryptContext

    hash_password = CryptContext(schemes=["bcrypt"], deprecated="auto").hash

    if not create:
        return {"created": False, "skipped": True}
    if db.query(User).count() > 0:
        return {"created": False, "skipped": False, "reason": "users already exist"}

    import secrets

    username = (os.getenv("CONCIENCIA_LOCAL_ADMIN_USER") or "admin").strip() or "admin"
    password = (os.getenv("CONCIENCIA_LOCAL_ADMIN_PASSWORD") or "").strip() or secrets.token_urlsafe(16)
    user = User(
        email=os.getenv("CONCIENCIA_LOCAL_ADMIN_EMAIL", "admin@conciencia.local"),
        username=username,
        hashed_password=hash_password(password),
        display_name="Local Admin",
        role="ceo",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return {
        "created": True,
        "username": username,
        "role": "ceo",
        "password": password,
        "password_generated": not bool((os.getenv("CONCIENCIA_LOCAL_ADMIN_PASSWORD") or "").strip()),
    }


def bootstrap_database(
    url: Optional[str] = None,
    *,
    base_dir: Optional[str | Path] = None,
    seed_agents: bool = True,
    simulated_runtime: bool = True,
    create_local_admin: bool = True,
) -> dict:
    """Run the full idempotent bootstrap against ``url`` (or the resolved URL).

    Returns a report dict with ``ok``, ``steps``, ``warnings`` and details.
    Raises nothing for expected configuration problems: they are reported in
    ``ok=False`` + ``error`` (actionable message).
    """
    from app.paths import resolve_database_url

    effective_url, source = (
        (url, "explicit") if url else resolve_database_url(base_dir=base_dir)
    )

    report: dict = {
        "ok": False,
        "url": effective_url,
        "source": source,
        "is_sqlite": effective_url.startswith("sqlite"),
        "db_path": None,
        "steps": [],
        "warnings": [],
        "created_admin": None,
    }

    if report["is_sqlite"]:
        from app.paths import sqlite_path_from_url

        db_path = sqlite_path_from_url(effective_url)
        if db_path is not None:
            try:
                db_path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                report["error"] = f"cannot create data directory {db_path.parent}: {exc}"
                return report
            report["db_path"] = str(db_path)

    try:
        engine = _engine_from_url(effective_url)
        schema_report = bootstrap_schema(engine)
        report["steps"].append({"name": "schema", **schema_report})
        if not schema_report["sync_schema_ok"]:
            report["warnings"].append(f"sync_schema issue: {schema_report['sync_schema_error']}")

        from sqlalchemy.orm import sessionmaker

        Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = Session()
        try:
            # marker (idempotency evidence) - only written when absent/outdated
            from app.models.setting import Setting

            marker = db.query(Setting).filter(Setting.key == BOOTSTRAP_MARKER_KEY).first()
            if marker is None:
                db.add(Setting(key=BOOTSTRAP_MARKER_KEY, value="sqlite-metadata-v1" if report["is_sqlite"] else "postgres-metadata-v1"))
                db.commit()
                report["steps"].append({"name": "marker", "written": True})
            else:
                report["steps"].append({"name": "marker", "written": False})

            if simulated_runtime:
                changed = _ensure_simulated_provider(db)
                db.commit()
                report["steps"].append({"name": "simulated_runtime", "changed": changed})

            if seed_agents:
                from app.services.builtin_agents import seed_builtin_agents

                seed_report = seed_builtin_agents(db)
                report["steps"].append({"name": "agents", **seed_report})

            admin_report = _ensure_local_admin(db, create=create_local_admin)
            db.commit()
            report["steps"].append({"name": "local_admin", "created": admin_report.get("created", False)})
            if admin_report.get("created"):
                report["created_admin"] = admin_report

            status = schema_status(db)
            report["schema_state"] = status["state"]
            report["ok"] = status["state"] == STATE_READY
        finally:
            db.close()
        engine.dispose()
    except Exception as exc:  # noqa: BLE001 - bootstrap reports actionable errors
        report["error"] = f"{type(exc).__name__}: {exc}"
        return report

    return report
