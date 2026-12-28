"""WebMCP API — Fase K: interactuar con apps web WebMCP-enabled desde Conciencia.

POST /api/v1/webmcp/run    ejecuta un script de acciones contra una app
GET  /api/v1/webmcp/demo   info de la demo app (y cómo correrla)
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.auth import get_current_user
from app.services.webmcp import client as wm
from app.models.user import User

router = APIRouter(prefix="/api/v1/webmcp", tags=["webmcp"], dependencies=[Depends(get_current_user)])


class WebMCPRun(BaseModel):
    url: str = Field(..., description="Base URL de la app WebMCP-enabled")
    actions: List[Dict[str, Any]] = Field(..., min_items=1)


@router.post("/run")
def webmcp_run(req: WebMCPRun, db: Session = Depends(get_db),
               current_user: User = Depends(get_current_user)):
    """Ejecuta acciones contra una app WebMCP-enabled y devuelve la evidencia.

    G4: direct execution is governed — policy-authorized ActionAuthorization +
    durable ExecutionIntent (outbox) + atomic consume/claim/fencing/outcome.
    Setting governance.direct_execution_policy=blocked rejects this path.
    """
    from app.services import authorization_service, execution_service

    descriptor = authorization_service.build_action_descriptor(
        action_type="webmcp_action",
        tool_identity=f"webmcp:{req.url}",
        target_resource=f"webmcp:{req.url}",
        parameters={"url": req.url, "actions": req.actions},
        workflow_id=None,
        step_index=None,
    )

    def _dispatch(_intent):
        try:
            evidence = wm.run_script(req.url, req.actions)
        except wm.WebMCPError as e:
            return {"ok": False, "error": str(e), "confirmed_failure": True,
                    "outcome": {"status": "failed", "confirmed_failure": True}}
        failed = [a for a in (evidence.get("action_log") or []) if not a.get("ok")]
        return {
            "ok": True,
            "result": evidence,
            "outcome": {
                "status": "completed" if not failed else "failed",
                "actions_count": evidence.get("actions_count"),
                "failed_actions": len(failed),
            },
        }

    try:
        result = execution_service.run_direct_action(
            db,
            actor=current_user,
            descriptor=descriptor,
            dispatch_fn=_dispatch,
            spending_ceiling_usd=0.0,
            correlation_id=f"webmcp:{req.url[:40]}",
        )
    except authorization_service.AuthorizationError as e:
        raise HTTPException(status_code=403, detail=f"direct_execution_blocked: {e}")
    except execution_service.ExecutionError as e:
        raise HTTPException(status_code=409, detail=str(e))

    intent = result["intent"]
    if intent.state == "failed_confirmed":
        raise HTTPException(status_code=400, detail=intent.error or "webmcp error")
    dispatch_result = result.get("dispatch_result") or {}
    evidence = dispatch_result.get("result")
    if evidence is None:
        raise HTTPException(status_code=502, detail="webmcp execution outcome unknown")
    return evidence


@router.get("/demo")
def demo_info():
    """Cómo correr la demo app WebMCP-enabled para pruebas."""
    return {
        "description": "WebMCP Demo App: app web WebMCP-enabled de prueba (formulario + contador).",
        "run": "python -m app.services.webmcp.demo_runner --port 8765",
        "url": "http://127.0.0.1:8765",
        "example_actions": [
            {"type": "input", "selector": "#name", "value": "Juan"},
            {"type": "input", "selector": "#email", "value": "juan@correo.com"},
            {"type": "submit", "selector": "form"},
            {"type": "click", "selector": "#increment"},
        ],
    }
