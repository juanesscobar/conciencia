"""CP-002 G0 — Governance verification harness: common helpers.

Isolated harness: disposable PostgreSQL database + synthetic data + mocked external
tools. Source code under test is pinned to a git worktree at the requested commit
(GOV_SRC env var -> path to the worktree root; app code is imported from
GOV_SRC/backend).

Safety: refuses to run unless DATABASE_URL points to a database whose name starts with
"mc_gov_" (disposable harness DB). No paid/external calls: adapters are mocked.
"""
from __future__ import annotations

import importlib
import os
import pkgutil
import sys
import uuid
from pathlib import Path


def bootstrap_imports() -> None:
    src = os.environ.get("GOV_SRC")
    if not src:
        raise SystemExit("GOV_SRC env var must point to the source worktree root (e.g. .../src-23bfbe7)")
    backend = str(Path(src) / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("SECRET_KEY", "synthetic-harness-secret")
    os.environ.setdefault("ACCESS_TOKEN_EXPIRE_MINUTES", "60")


def assert_harness_db() -> None:
    url = os.environ.get("DATABASE_URL", "")
    dbname = url.rsplit("/", 1)[-1].split("?")[0] if "/" in url else ""
    if not url.startswith("postgresql") or not dbname.startswith("mc_gov_"):
        raise SystemExit(f"refusing to run: DATABASE_URL must target disposable 'mc_gov_*' PostgreSQL DB (got {dbname!r})")


bootstrap_imports()
assert_harness_db()

from app.database import Base, engine, SessionLocal  # noqa: E402


def import_all_models() -> None:
    """Import every module that defines tables under app.models and app.modules.*.models."""
    import app.models as models_pkg
    import app.modules as modules_pkg

    for m in pkgutil.iter_modules(models_pkg.__path__, models_pkg.__name__ + "."):
        importlib.import_module(m.name)
    for m in pkgutil.iter_modules(modules_pkg.__path__, modules_pkg.__name__ + "."):
        if m.ispkg:
            try:
                importlib.import_module(m.name + ".models")
            except Exception:
                pass


def reset_schema() -> None:
    """Drop and recreate the public schema (drops enum types too) then create all tables.

    Defensive: terminates any other connection to the disposable harness DB first so an
    orphaned session from a previous scenario cannot block DROP SCHEMA.
    """
    import_all_models()
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )
        conn.exec_driver_sql("DROP SCHEMA IF EXISTS public CASCADE")
        conn.exec_driver_sql("CREATE SCHEMA public")
    Base.metadata.create_all(bind=engine)


def patch_generic_adapter(dispatch_fn) -> None:
    """Replace the generic adapter dispatch for this process (mock external tool)."""
    from app.adapters.registry import get_adapter

    adapter = get_adapter("generic")
    adapter.dispatch_task = dispatch_fn


# ---------------------------------------------------------------------------
# Synthetic fixtures
# ---------------------------------------------------------------------------

def make_user(db, username: str, role: str = "admin"):
    from app.models.user import User
    from app.services.auth import hash_password

    u = User(
        email=f"{username}@synthetic.test",
        username=username,
        hashed_password=hash_password("harness-pass-123"),
        display_name=username,
        role=role,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def make_project(db, name: str = "Synthetic Project"):
    from app.models.project import Project

    p = Project(name=name)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def make_agent(db, name: str = "GovHarnessAgent"):
    from app.models.agent import Agent, AgentProvider, AgentRole, AgentRuntime, AgentStatus

    a = Agent(
        name=name,
        role=AgentRole.RD,
        runtime=AgentRuntime.GENERIC,
        provider=AgentProvider.DEEPSEEK,
        status=AgentStatus.IDLE,
        capabilities=[],
        config={},
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


def make_workflow(db, definition: list, name: str = "gov-harness-wf"):
    from app.models.workflow import Workflow

    wf = Workflow(name=name, definition=definition)
    db.add(wf)
    db.commit()
    db.refresh(wf)
    return wf


def make_mission(db, *, workflow_id=None, budget=None, status="planned", name="gov-harness-mission",
                 approval_policy=None):
    from app.models.mission import Mission

    m = Mission(
        name=name,
        objective="synthetic governance harness mission",
        type="research",
        status=status,
        workflow_id=workflow_id,
        budget=budget or {},
        approval_policy=approval_policy or {},
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def auth_token(user) -> str:
    from app.services.auth import create_access_token

    return create_access_token(user.id)


def make_dispatch(output: str = "ok", sleep: float = 0.0, calls: list | None = None,
                  on_call=None, cost: float = 0.01):
    """Build a mock dispatch_task callable returning a synthetic DispatchResult."""
    from app.adapters.base import DispatchResult

    def dispatch(identity, task, context=None):
        if calls is not None:
            calls.append({"task": task, "agent": getattr(identity, "name", None),
                          "context": (context or "")[:80]})
        if on_call:
            on_call(task)
        if sleep:
            import time as _t
            _t.sleep(sleep)
        return DispatchResult(
            ok=True, status="completed", output=output, runtime="generic", provider="deepseek",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                   "cost_estimate_usd": cost},
            duration_ms=5, simulated=True,
        )

    return dispatch


def new_session():
    return SessionLocal()


def new_id() -> str:
    return str(uuid.uuid4())
