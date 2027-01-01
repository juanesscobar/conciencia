"""WebMCP — tool/adapter de Conciencia para apps web WebMCP-enabled (Fase K)."""

from app.services.webmcp.client import (  # noqa: F401
    WebMCPError, get_context, act, snapshot, run_script,
)
from app.services.webmcp.evidence import promote_step_evidence  # noqa: F401

# `demo_app` requires the `web` extra (fastapi). Import it lazily so the core
# CLI install (no fastapi) can import this package for evidence promotion.
_DEMO_APP_EXPORTS = {"create_demo_app", "render_snapshot"}


def __getattr__(name: str):
    if name in _DEMO_APP_EXPORTS:
        from app.services.webmcp import demo_app
        return getattr(demo_app, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
