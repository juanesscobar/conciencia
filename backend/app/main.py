from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import uvicorn
from app.routers import projects, tasks, activities
from app.routers import github as github_router
from app.routers import metrics
from app.routers import auth as auth_router
from app.routers import agents as agents_router
from app.routers import memories as memories_router
from app.routers import settings as settings_router
from app.routers import system as system_router
from app.routers import reports as reports_router
from app.routers import sprints as sprints_router
from app.routers import audit as audit_router
from app.routers import workflows as workflows_router
from app.modules.jobscout.router import router as jobscout_router
from app.modules.leadhunter.router import router as leadhunter_router, intake_router as leadhunter_intake_router
from app.modules.cia.router import router as cia_router
from app.routers.commercial import router as commercial_router
from app.routers.tracking import router as tracking_router
from app.routers.action_center import router as action_center_router
from app.routers import authorizations as authorizations_router
from app.modules.leadhunter.scheduler import start_scheduler, stop_scheduler
from app.modules.whatsapp.router import router as whatsapp_router
from app.modules.email.router import router as email_router
from app.modules.email import models as email_models  # noqa: F401 (registra EmailAccount en Base.metadata)
from app.routers.mcp import router as mcp_router
from app.routers.costs import router as costs_router
from app.routers.policies import router as policies_router
from app.routers.traces import router as traces_router
from app.models.cost_record import CostRecord  # noqa: F401 (tabla cost_records)
from app.models.policy import Policy  # noqa: F401 (tabla policies)
from app.models.decision import Decision  # noqa: F401 (tabla decisions)
from app.models.context_pack import ContextPack  # noqa: F401 (tabla context_packs)
from app.routers.decisions import router as decisions_router
from app.routers.context_packs import router as context_packs_router
from app.routers.assistant import router as assistant_router
from app.routers.missions import router as missions_router
from app.routers.ask import router as ask_router
from app.routers.teams import router as teams_router
from app.routers.harnesses import router as harnesses_router
from app.routers.signals import router as signals_router
from app.routers.webmcp import router as webmcp_router
from app.routers.economics import router as economics_router
from app.config import get_cors_origins, ENVIRONMENT
from app.services.system_logger import setup_logging
from app.database import Base, engine

from app import models  # noqa: F401  (registra todos los modelos en Base.metadata)
from app.db_bootstrap import bootstrap_schema


def _bootstrap_schema() -> None:
    # Crea tablas faltantes automáticamente al arrancar la app.
    # Unified bootstrap shared with `conciencia setup --local` (additive, idempotent).
    # Never drops data and never touches Alembic revisions.
    bootstrap_schema(engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _bootstrap_schema()
    start_scheduler()
    yield
    stop_scheduler()


def _app_version() -> str:
    """Package version from installed metadata (single source of truth)."""
    try:
        from importlib.metadata import version as _dist_version

        return _dist_version("conciencia-platform")
    except Exception:  # noqa: BLE001 - source checkout without install metadata
        return "0.7.0b1"


APP_VERSION = _app_version()

app = FastAPI(
    title="Conciencia",
    description="Mission Orchestration Control Plane — open control plane for autonomous technological work",
    version=APP_VERSION,
    lifespan=lifespan,
)

# Logging del sistema
setup_logging()

origins = get_cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(projects.router)
app.include_router(tasks.router)
app.include_router(activities.router)
app.include_router(metrics.router)
app.include_router(github_router.router)
app.include_router(agents_router.router)
app.include_router(memories_router.router)
app.include_router(settings_router.router)
app.include_router(system_router.router)
app.include_router(reports_router.router)
app.include_router(sprints_router.router)
app.include_router(audit_router.router)
app.include_router(workflows_router.router)
app.include_router(jobscout_router)
app.include_router(leadhunter_router)
app.include_router(leadhunter_intake_router)
app.include_router(cia_router)
app.include_router(whatsapp_router)
app.include_router(email_router)
app.include_router(mcp_router)
app.include_router(costs_router)
app.include_router(policies_router)
app.include_router(traces_router)
app.include_router(decisions_router)
app.include_router(context_packs_router)
app.include_router(assistant_router)
app.include_router(missions_router)
app.include_router(ask_router)
app.include_router(teams_router)
app.include_router(harnesses_router)
app.include_router(signals_router)
app.include_router(webmcp_router)
app.include_router(economics_router)
app.include_router(commercial_router)
app.include_router(tracking_router)
app.include_router(action_center_router)
app.include_router(authorizations_router.router)


@app.middleware("http")
async def log_requests(request, call_next):
    """Loguea cada request HTTP en el buffer del sistema."""
    import time
    from app.services.system_logger import add_log
    start = time.time()
    response = await call_next(request)
    duration_ms = int((time.time() - start) * 1000)
    if request.url.path.startswith("/api"):
        add_log(
            "INFO",
            "http",
            f"{request.method} {request.url.path} → {response.status_code} ({duration_ms}ms)",
        )
    return response


@app.get("/")
async def root():
    return {
        "name": "Mission Control",
        "version": "2.0.0-alpha",
        "status": "operational",
        "ceo": "Iron Toto",
        "environment": ENVIRONMENT
    }


@app.get("/health")
async def health():
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
