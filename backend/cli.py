"""CLI `conciencia` — misma lógica de dominio que UI/API (spec §19/§41).

Usa los MISMOS services que la Web (search.py, discovery.py, ranking.py, geo.py)
— cero backend duplicado. Ejecutá:

    cd backend
    .venv\\Scripts\\conciencia --help
    .venv\\Scripts\\conciencia search "empresas logísticas" --country PY
    .venv\\Scripts\\conciencia leads export --format csv --out leads.csv
    .venv\\Scripts\\conciencia lead score <id>

En tests se puede apuntar a otra DB con DATABASE_URL.
"""

import csv
import io
import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# El CLI puede correr desde cualquier CWD: garantizamos que `app` resuelva
# (válido para `python cli.py` y para el entry point `conciencia`).
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.database import SessionLocal
from app.models.project import Project
from app.modules.leadhunter.models import Lead, LeadStatus
from app.modules.leadhunter.search import SearchEngine, SearchQuery
from app.modules.leadhunter.ranking import (
    lead_score, opportunity_score, data_quality_score, explain,
    get_ranking_weights, enrich_lead_dict,
)
from app.modules.leadhunter.service import compute_score
from app.modules.leadhunter.enrich import enrich_from_website
from app.modules.leadhunter.discovery import run_discovery, add_event
from app.services import mission_service
from app.models.mission import Mission, MissionRun, MISSION_TYPES

app = typer.Typer(
    name="conciencia",
    help="Conciencia Platform — Mission Orchestration Control Plane CLI (misma lógica que UI/API).",
    no_args_is_help=False,
    invoke_without_command=True,
)
leads_app = typer.Typer(help="Leads: listar, exportar, inspeccionar.")
lead_app = typer.Typer(help="Lead individual: inspect, enrich, score.")
config_app = typer.Typer(help="Configuración persistente (Settings).")
mission_app = typer.Typer(help="Missions: crear, planear, ejecutar, inspeccionar.")
run_app = typer.Typer(help="Runs: listar e inspeccionar ejecuciones de missions.")
agent_app = typer.Typer(help="Agente individual: inspect, run.")
workflow_app = typer.Typer(help="Workflows: listar, inspeccionar y ejecutar.", invoke_without_command=True)
team_app = typer.Typer(help="Teams: agrupar agentes especializados (Fase F).")
harness_app = typer.Typer(help="Harnesses: contratos versionados de ejecución (Fase G).")
signal_app = typer.Typer(help="Signals: hallazgos trazables con evidencia (Fase I).")
context_app = typer.Typer(help="Context packs: retrieval eficiente de contexto (Fase J).")
webmcp_app = typer.Typer(help="WebMCP: interactuar con apps web WebMCP-enabled (Fase K).")
economics_app = typer.Typer(help="Economics: economía de misiones inspeccionable (Fase L).")
runtime_app = typer.Typer(help="Runtimes: listar, inspeccionar y diagnosticar.")
project_app = typer.Typer(help="Projects: listar e inspeccionar proyectos del workspace.")
work_app = typer.Typer(help="Work: actividad, timeline, búsqueda y resúmenes.")
report_app = typer.Typer(help="Reports: crear, listar, inspeccionar y exportar.")
connection_app = typer.Typer(help="Connections: inspeccionar sistemas externos.", invoke_without_command=True)
app.add_typer(leads_app, name="leads")
app.add_typer(lead_app, name="lead")
app.add_typer(project_app, name="project")
workspace_app = typer.Typer(help="Workspace: roots autorizados, inventario, busqueda local y diagnostico (Intelligent Workspace P0).")
app.add_typer(workspace_app, name="workspace")
mcp_app = typer.Typer(help="Conciencia MCP server (stdio, read-only) - P1.")
app.add_typer(mcp_app, name="mcp")
app.add_typer(work_app, name="work")
app.add_typer(report_app, name="report")
app.add_typer(connection_app, name="connection")
app.add_typer(config_app, name="config")
app.add_typer(mission_app, name="mission")
app.add_typer(run_app, name="run")
app.add_typer(agent_app, name="agent")
app.add_typer(workflow_app, name="workflow")
app.add_typer(team_app, name="team")
app.add_typer(harness_app, name="harness")
app.add_typer(signal_app, name="signal")
app.add_typer(context_app, name="context")
app.add_typer(webmcp_app, name="webmcp")
app.add_typer(economics_app, name="economics")
app.add_typer(runtime_app, name="runtime")

console = Console()

CLI_VERSION = "0.7.0b1"
_LANG_OVERRIDE: Optional[str] = None


def _lang() -> str:
    """CLI language: --lang > CONCIENCIA_LANG > legacy default (es)."""
    value = _LANG_OVERRIDE or os.getenv("CONCIENCIA_LANG") or "es"
    return str(value).strip().lower()


def _t(en: str, es: str) -> str:
    """Pick English or Spanish text for the active CLI language."""
    return es if _lang().startswith("es") else en

CONFIG_KEY_MAP = {
    "search.country": "SEARCH_DEFAULT_COUNTRY",
    "search.region": "SEARCH_DEFAULT_REGION",
    "search.city": "SEARCH_DEFAULT_CITY",
    "search.scope": "SEARCH_SCOPE",
    "leadhunter.cron": "LEADHUNTER_CRON",
    "leadhunter.bbox": "LEADHUNTER_BBOX",
    "embeddings.enabled": "EMBEDDING_ENABLED",
    "embeddings.model": "EMBEDDING_MODEL",
    "embeddings.provider": "EMBEDDING_PROVIDER",
    "embeddings.backend": "EMBEDDING_BACKEND",
    "ranking.weights": "RANKING_WEIGHTS",
}

MODULES = [
    ("core", "Núcleo reutilizable: config, permisos, audit, eventos", "active"),
    ("leadhunter", "Prospección + pipeline CRM + búsqueda (NL/semántica)", "active"),
    ("crm", "Clientes y seguimiento", "planned"),
    ("erp", "Facturación, inventario, finanzas", "planned"),
    ("logistics", "Operación logística", "planned"),
    ("software-engineering", "Workspace de ingeniería (repos, tareas, agentes)", "planned"),
]

# Claves cuyo valor es secreto → se enmascaran en `conciencia config get`
_SECRET_KEY_RE = re.compile(r"(KEY|SECRET|PASSWORD|PASS|TOKEN)", re.IGNORECASE)


# master-prompt-cli §8: short IDs tipo M-6998bc52 → UUID canónico
_SHORT_PREFIX = {
    "M": "mission", "R": "run", "W": "workflow", "T": "team",
    "H": "harness", "S": "signal", "A": "agent",
}
_ACTIVE_STATUSES = ("draft", "planned", "ready", "running", "paused", "waiting_approval")


def _resolve_uuid(db, raw: str, kind: str):
    """Resuelve un id corto (M-6998bc52) o UUID completo a su UUID canónico.

    kind: mission|run|workflow|team|harness|signal|agent (usa el prefijo).
    Devuelve el str(UUID) o lanza ValueError con mensaje amigable.
    """
    import uuid as _uuid
    from app.models.mission import Mission, MissionRun
    from app.models.team import Team
    from app.models.harness import Harness
    from app.models.signal import Signal
    from app.models.workflow import Workflow
    from app.models.agent import Agent

    models = {
        "mission": Mission, "run": MissionRun, "workflow": Workflow,
        "team": Team, "harness": Harness, "signal": Signal, "agent": Agent,
    }
    model = models[kind]
    raw = (raw or "").strip()
    if not raw:
        raise ValueError(f"Falta el ID de {kind}. Ej: conciencia {kind} inspect M-6998bc52")

    # full UUID directo
    try:
        return str(_uuid.UUID(raw))
    except ValueError:
        pass

    # prefijo + corto: M-6998bc52 o M-<uuid completo>
    if len(raw) > 2 and raw[1] == "-" and raw[0].upper() in _SHORT_PREFIX:
        if _SHORT_PREFIX[raw[0].upper()] != kind:
            raise ValueError(f"Prefijo '{raw[0]}' es de {_SHORT_PREFIX[raw[0].upper()]}, no de {kind}")
        token = raw[2:].replace("-", "")
        try:
            return str(_uuid.UUID(token))
        except ValueError:
            token8 = token[:8].lower()
            hits = [m for m in db.query(model).all() if str(m.id).startswith(token8)]
            if len(hits) == 1:
                return str(hits[0].id)
            if not hits:
                raise ValueError(f"No existe {kind} con id corto '{raw}'. Probá: conciencia {kind} list")
            raise ValueError(f"El id corto '{raw}' es ambiguo ({len(hits)} coincidencias). Usá el UUID completo.")

    # corto sin prefijo NO se acepta (evita ambigüedad entre tipos)
    raise ValueError(f"ID inválido '{raw}'. Usá el UUID completo o el corto con prefijo, ej: M-6998bc52")


def _active_mission_or_pick(db):
    """§7 contexto: misión activa única, o lista de candidatas si hay varias/ninguna."""
    from app.models.mission import Mission

    actives = db.query(Mission).filter(Mission.status.in_(_ACTIVE_STATUSES)).order_by(Mission.created_at.desc()).all()
    if len(actives) == 1:
        return actives[0], None
    if not actives:
        return None, "No hay misiones activas. Creá una con: conciencia mission create \"objetivo\""
    recent = actives[:3]
    lines = "\n".join(f"  • {m.status}: {m.name} ({str(m.id)[:8]})" for m in recent)
    return None, f"Hay {len(actives)} misiones activas; elegí una explícitamente:\n{lines}\nEj: conciencia mission inspect {str(recent[0].id)[:8]}"


def _short_id(kind: str, full_id: str) -> str:
    """M-6998bc52 a partir del UUID canónico (para next-actions copiables)."""
    prefix = next((p for p, k in _SHORT_PREFIX.items() if k == kind), "X")
    return f"{prefix}-{full_id[:8]}"


def _mission_ref(mission: Mission) -> str:
    return _short_id("mission", str(mission.id))


def _run_ref(run: MissionRun) -> str:
    return _short_id("run", str(run.id))


def _pending_approval_steps(db, mission: Mission) -> list[dict]:
    """Pending approval gates for a mission (canonical approval_service source)."""
    from app.services import approval_service

    rows: list[dict] = []
    for gate in approval_service.pending_gates(db, limit=200):
        if gate.get("mission_id") != str(mission.id):
            continue
        rows.append({
            "mission_id": str(mission.id),
            "mission_ref": _mission_ref(mission),
            "mission_name": mission.name,
            "workflow_name": gate.get("workflow_name"),
            "workflow_run_id": gate["workflow_run_id"],
            "workflow_run_ref": gate.get("workflow_run_ref"),
            "run_id": gate.get("mission_run_id"),
            "run_ref": gate.get("mission_run_ref"),
            "step_index": gate["step_index"],
            "step_name": gate["step_name"],
        })
    return rows


def _all_pending_approvals(db) -> list[dict]:
    """Every pending gate, from the same canonical service used by the web queues."""
    from app.services import approval_service

    rows: list[dict] = []
    for gate in approval_service.pending_gates(db, limit=200):
        rows.append({
            "mission_id": gate.get("mission_id"),
            "mission_ref": gate.get("mission_ref"),
            "mission_name": gate.get("mission_name") or gate.get("workflow_name") or "Workflow",
            "workflow_name": gate.get("workflow_name"),
            "workflow_run_id": gate["workflow_run_id"],
            "workflow_run_ref": gate.get("workflow_run_ref"),
            "run_id": gate.get("mission_run_id"),
            "run_ref": gate.get("mission_run_ref") or ("W-" + str(gate.get("workflow_run_ref") or gate["workflow_run_id"][:8])),
            "step_index": gate["step_index"],
            "step_name": gate["step_name"],
        })
    return rows


def _gate_ref(row: dict) -> str:
    """Reference usable in the next `conciencia approve` command."""
    if row.get("mission_ref"):
        return row["mission_ref"]
    return "W-" + str(row.get("workflow_run_ref") or str(row.get("workflow_run_id", ""))[:8])


def _render_approval_rows(rows: list[dict]) -> None:
    if not rows:
        console.print(_t("No pending approvals.", "Sin aprobaciones pendientes."), style="green")
        return
    table = Table(title=_t(f"Pending approvals ({len(rows)})", f"Aprobaciones pendientes ({len(rows)})"))
    for col in ("Mission", "Nombre", "Step", "Approval", "Run"):
        table.add_column(col, style="cyan" if col in {"Mission", "Step"} else None)
    for row in rows:
        table.add_row(
            _gate_ref(row),
            str(row.get("mission_name") or "")[:48],
            str(row["step_index"]),
            row["step_name"],
            str(row.get("run_ref") or row.get("workflow_run_ref") or ""),
        )
    console.print(table)
    console.print("")
    console.print("Next:")
    first = rows[0]
    if len(rows) == 1 and first.get("mission_ref"):
        console.print(f"  conciencia approve {_gate_ref(first)}")
    else:
        console.print(f"  conciencia approve {_gate_ref(first)} {first['step_index']}")
    console.print("  conciencia reject <mission|gate> <step>")


def _resolve_project(db, raw: Optional[str], cwd: Optional[str] = None):
    """Resuelve proyecto por UUID, nombre o contexto actual del workspace."""
    from sqlalchemy import func
    import uuid as _uuid

    def normalized_name(value: str) -> str:
        # Workspace metadata commonly uses a repository slug while Projects
        # uses a display name (for example, mission-control / Mission Control).
        return re.sub(r"[^a-z0-9]+", "", value.lower())

    def lookup(token: str):
        try:
            return db.query(Project).filter(Project.id == _uuid.UUID(token)).first()
        except Exception:
            pass
        project = db.query(Project).filter(func.lower(Project.name) == token.lower()).first()
        if project:
            return project
        normalized = normalized_name(token)
        matches = [project for project in db.query(Project).all()
                   if normalized_name(project.name) == normalized]
        if len(matches) == 1:
            return matches[0]
        if len(token) >= 8:
            prefix = token[:8].lower()
            matches = [p for p in db.query(Project).all() if str(p.id).startswith(prefix)]
            if len(matches) == 1:
                return matches[0]
        return None

    if raw:
        return lookup(raw.strip())

    current = _detect_project_context(cwd).get("project")
    if current:
        name = current.get("name")
        if name:
            project = lookup(name)
            if project:
                return project

    projects = db.query(Project).order_by(Project.updated_at.desc()).all()
    if len(projects) == 1:
        return projects[0]
    return None


def _mask_secret(key: str, value: str) -> str:
    """Enmascara valores de claves secretas (API keys, passwords, tokens).

    Devuelve los primeros 4 caracteres + '…' (nunca el valor completo).
    Las claves NO secretas se devuelven intactas.
    """
    if value and _SECRET_KEY_RE.search(key):
        return (value[:4] + "…" + f" ({len(value)} chars)") if len(value) > 4 else "•••"
    return value


def _cli_database_url(url: str) -> str:
    """Normalize a database URL. Relative SQLite paths resolve against the CWD.

    DX-004: relative SQLite URLs are resolved against the working directory (or
    CONCIENCIA_WORKSPACE), never against the package installation directory, so
    `sqlite:///./backend/missioncontrol.db` no longer becomes
    `backend/backend/missioncontrol.db`.
    """
    from app.paths import normalize_database_url

    return normalize_database_url(url)


def _make_session():
    """Sesión propia del CLI: respeta DATABASE_URL (para tests/deploy)."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        url = _cli_database_url(url)
        kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
        engine = create_engine(url, **kw)
        return sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    return SessionLocal()


def _detect_project_context(cwd: Optional[str] = None) -> dict:
    """Detecta el proyecto actual y el stack sin duplicar lógica entre init/root."""
    import subprocess
    from pathlib import Path

    from app.services.workspace_service import discover_current_project

    root = Path(cwd or Path.cwd()).resolve()
    current_project = discover_current_project(root)
    info = {
        "path": str(root),
        "initialized": bool(current_project),
        "project": current_project,
        "git": False,
        "branch": None,
        "remotes": [],
        "stack": [],
        "detected": [],
    }

    if (root / ".git").exists():
        info["git"] = True
        try:
            branch = subprocess.run(
                ["git", "-C", str(root), "branch", "--show-current"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            info["branch"] = branch.stdout.strip() or None
            rem = subprocess.run(
                ["git", "-C", str(root), "remote", "-v"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            info["remotes"] = [l.split()[1] for l in rem.stdout.splitlines() if l.split()]
        except Exception:
            pass

    markers = {
        "Python": ["pyproject.toml", "requirements.txt", "setup.py", "Pipfile"],
        "Node.js": ["package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"],
        "FastAPI": ["app/main.py"],
        "React": ["frontend/package.json", "vite.config.ts", "vite.config.js"],
        "Docker": ["Dockerfile", "docker-compose.yml", "compose.yaml"],
        "PostgreSQL": ["docker-compose.yml", "docker-compose.dev.yml"],
        "CI": [".github/workflows", ".gitlab-ci.yml"],
        "Tests": ["tests/", "pytest.ini", "pyproject.toml"],
    }
    for name, files in markers.items():
        present = [f for f in files if (root / f).exists()]
        if present:
            info["stack"].append(name)
            info["detected"].append(f"{name}: {', '.join(present)}")

    return info


def _print_onboarding(info: dict) -> None:
    """Renderiza un first-run útil cuando el proyecto no está inicializado."""
    table = Table(title="CONCIENCIA")
    table.add_column("Campo", style="cyan")
    table.add_column("Valor")
    table.add_row("Mission Control", "Mission Control for Autonomous Work")
    table.add_row("Current directory", info["path"])
    table.add_row("Git repository", "✓" if info["git"] else "○")
    table.add_row("Python", "✓" if "Python" in info["stack"] else "○")
    table.add_row("FastAPI", "✓" if "FastAPI" in info["stack"] else "○")
    table.add_row("Docker", "✓" if "Docker" in info["stack"] else "○")
    table.add_row("pytest", "✓" if "Tests" in info["stack"] else "○")
    project = info.get("project")
    table.add_row("Conciencia project", project["name"] if project else "Not initialized")
    console.print(table)
    console.print("\nActions")
    console.print("  - Initialize this project")
    console.print("  - Inspect without initializing")
    console.print("  - Connect to existing workspace")
    console.print("  - Run doctor")
    console.print("  - Exit")


def _json(obj) -> None:
    typer.echo(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def _agent_health(db, agent) -> dict:
    """Explain agent and runtime readiness without exposing agent config secrets."""
    from app.services.capability_readiness import runtime_readiness

    runtime = agent.runtime.value if hasattr(agent.runtime, "value") else str(agent.runtime)
    provider = agent.provider.value if hasattr(agent.provider, "value") else str(agent.provider)
    runtime_health = runtime_readiness(
        db,
        runtime,
        provider=provider if runtime == "generic" else None,
        model=agent.model if runtime == "generic" else None,
    )
    agent_status = agent.status.value if hasattr(agent.status, "value") else str(agent.status)
    health = agent.health_status or "unknown"
    if agent_status == "error":
        reason = "agent status is error; no persisted diagnostic is available"
    elif agent.availability != "available":
        reason = f"agent availability is {agent.availability}"
    elif not runtime_health["registered"] or not runtime_health["enabled"]:
        reason = f"runtime {runtime} is disabled or not configured"
    elif not runtime_health["ready"]:
        reason = f"runtime {runtime} unavailable: {runtime_health['reason']}"
    elif health == "unknown":
        reason = "agent has not reported a heartbeat"
    else:
        reason = f"agent health is {health}"
    return {
        "health_status": health,
        "availability": agent.availability,
        "last_heartbeat": agent.last_heartbeat,
        "health_reason": reason,
        "runtime_ready": runtime_health["ready"],
        "runtime_reason": runtime_health["reason"],
    }


@app.callback()
def root_dashboard(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", help="Show the CLI version and exit.", is_eager=True),
    lang: Optional[str] = typer.Option(None, "--lang", help="Output language for core commands: en | es (or CONCIENCIA_LANG)."),
) -> None:
    """Show an operational summary when conciencia is invoked without a command."""
    global _LANG_OVERRIDE
    if lang:
        _LANG_OVERRIDE = lang
    if version:
        console.print(f"conciencia {CLI_VERSION}")
        raise typer.Exit()
    if ctx.invoked_subcommand is not None:
        return
    db = _make_session()
    try:
        info = _detect_project_context()
        from app.services.workspace_service import workspace_home

        home = workspace_home(db, cwd=os.getcwd())
        _render_workspace_home(home, info)
        return
        table = Table(title=f"Conciencia · {home['workspace']}")
        table.add_column("Estado", style="cyan")
        table.add_column("Valor")
        current = home["current_project"]
        table.add_row("Proyecto actual", current["name"] if current else "ninguno")
        table.add_row("Misiones activas", str(home["active_missions"]))
        table.add_row("Aprobaciones pendientes", str(home["pending_approvals"]))
        table.add_row("Ejecución", home["execution"]["overall"])
        console.print(table)
        if home["recent_projects"]:
            console.print("\nProyectos recientes:")
            for project in home["recent_projects"]:
                console.print(f"  {project['status']:<10} {project['name']}")
        if home["recent_missions"]:
            console.print("\nMisiones recientes:")
            for mission in home["recent_missions"]:
                console.print(f"  {mission['id'][:8]}  {mission['status']:<18} {mission['name']}")
        console.print("\nAcciones: ask | mission list | approvals | runtime | onboard | doctor")
    except Exception as exc:  # noqa: BLE001 - dashboard must not hide the CLI
        console.print(f"Dashboard no disponible: {exc}", style="yellow")
        console.print(ctx.get_help())
    finally:
        db.close()


def _repository_dirty(cwd: str) -> bool:
    """Fast local git state for display only; failures mean unknown/clean."""
    import subprocess
    try:
        result = subprocess.run(["git", "-C", cwd, "status", "--porcelain"], capture_output=True, text=True, timeout=2)
        return bool(result.stdout.strip())
    except OSError:
        return False


def _home_section(title: str, lines: list[str]) -> None:
    console.print(f"\n[bold]{title}[/bold]")
    for line in lines or ["None"]:
        console.print(line)


def _workforce_line(row: dict) -> str:
    state = "ready" if row["ready"] else ("detected · disabled" if row["detected"] and not row["enabled"] else row["state"])
    if row.get("ready") and row.get("adapter_available") is False:
        state = "ready · preflight only (no adapter)"
    provider = f"{row['provider']} · " if row.get("provider") else ""
    return f"{row['label']:<12} {provider}{state}"


def _render_workspace_home(home: dict, info: dict) -> None:
    """Compact operational Home; intentionally excludes IDs, evidence and logs."""
    console.print("[bold cyan]CONCIENCIA[/bold cyan]")
    console.print("Workspace status")
    console.print("\n[bold]CURRENT CONTEXT[/bold]")
    current = home["current"]
    if current["kind"] == "global":
        console.print("Global workspace")
    else:
        state = "dirty" if _repository_dirty(os.getcwd()) else "clean"
        console.print(f"{current['name']} · branch: {info.get('branch') or 'no branch'} · {state}")
    _home_section("PROJECTS", [f"{row['name']} · {row['status']} · {row['description'][:70]}" for row in home["projects"]])
    _home_section("AI WORKFORCE", [_workforce_line(row) for row in home["workforce"]])
    _home_section("ACTIVE WORK", [f"{row['status']:<16} {row['kind']}: {row['name'][:72]}" for row in home["active_work"][:5]])
    _home_section("NEEDS ATTENTION", [f"{row['severity']}: {row['reason']}" for row in home["recommendations"][:5]])
    _home_section("RECENT WORK", [f"{row['type']}: {row['title'][:78]}" for row in home["recent_work"][:5]])
    _home_section("CONNECTIONS", [f"{row['name']}: {row['status']}" for row in home["connections"][:5]])
    _home_section("RECOMMENDED", [f"{row['recommended_action']} -> {row['command']}" for row in home["recommendations"][:5]])
    console.print("\n[bold]QUICK ACTIONS[/bold]")
    console.print("Ask  conciencia ask   Work  conciencia work   Projects  conciencia project")
    console.print("Missions  conciencia mission   Runtimes  conciencia runtime   Approvals  conciencia approvals")
    console.print("Connections  conciencia connection")


def _lead_rows(db, leads: List[Lead], sq: Optional[SearchQuery] = None) -> list:
    """Leads enriquecidos (Fase 4) para salida JSON/CSV."""
    out = []
    for lead in leads:
        d = enrich_lead_dict(lead, db=db, sq=sq)
        out.append(d)
    return out


@connection_app.callback(invoke_without_command=True)
def connection_root(ctx: typer.Context, json_out: bool = typer.Option(False, "--json")) -> None:
    """List configured boundaries and contract-required integrations."""
    if ctx.invoked_subcommand is None:
        connection_list(json_out=json_out)


@connection_app.command("list")
def connection_list(json_out: bool = typer.Option(False, "--json")) -> None:
    """List connections without exposing credential material."""
    from app.services.connection_service import list_connections

    db = _make_session()
    try:
        rows = list_connections(db)
        if json_out:
            _json(rows)
            return
        console.print("CONNECTIONS")
        for row in rows:
            console.print(f"{row['name']:<12} {row['type']:<10} {row['status']}")
    finally:
        db.close()


@connection_app.command("inspect")
def connection_inspect(name: str = typer.Argument(...), json_out: bool = typer.Option(False, "--json")) -> None:
    """Inspect a connection boundary; references are safe but secrets are omitted."""
    from app.services.connection_service import inspect_connection

    db = _make_session()
    try:
        row = inspect_connection(db, name)
        if not row:
            console.print(f"Connection not found: {name}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(row)
            return
        console.print(f"{row['name']}: {row['status']}")
        console.print(f"Type: {row['type']}")
        console.print(f"Capabilities: {', '.join(row['capabilities']) or 'none'}")
        if row.get("reason"):
            console.print(f"Reason: {row['reason']}")
    finally:
        db.close()


@connection_app.command("doctor")
def connection_doctor(name: str = typer.Argument(...), json_out: bool = typer.Option(False, "--json")) -> None:
    """Validate the declared connector boundary without making external calls."""
    from app.services.connection_service import doctor_connection

    db = _make_session()
    try:
        row = doctor_connection(db, name)
        if not row:
            console.print(f"Connection not found: {name}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(row)
            return
        console.print(f"{row['name']}: {row['state']}")
        if row.get("action"):
            console.print(f"Action: {row['action']}")
    finally:
        db.close()


@app.command("health")
def health(json_out: bool = typer.Option(False, "--json")):
    """Estado del sistema: DB, esquema, conteos, embeddings.

    Never queries tables that do not exist: an uninitialized database reports
    NOT_INITIALIZED with the next step instead of a traceback (DX-007).
    """
    from app.db_bootstrap import schema_status, STATE_READY

    db = _make_session()
    try:
        schema = schema_status(db)
        if schema["state"] != STATE_READY:
            if json_out:
                _json({
                    "state": schema["state"],
                    "connected": schema["connected"],
                    "reason": schema["reason"],
                    "next_step": schema.get("action"),
                })
                return
            table = Table(title="Conciencia health")
            table.add_column("Componente", style="cyan")
            table.add_column("Estado")
            table.add_row("Base de datos", "conectada" if schema["connected"] else "sin conexion")
            table.add_row("Esquema", schema["state"])
            console.print(table)
            console.print(f"\n[yellow]{schema['reason']}[/yellow]")
            if schema.get("action"):
                console.print(f"Siguiente paso: [bold]{schema['action']}[/bold]")
            return

        from app.modules.leadhunter.embeddings import embeddings_enabled, embedding_model, get_backend
        from app.services.workspace_semantic import workspace_semantic_status
        leads = db.query(Lead).count()
        agents = 0
        try:
            from app.models.agent import Agent
            agents = db.query(Agent).count()
        except Exception:
            pass
        semantic = workspace_semantic_status(db)
        if json_out:
            _json({
                "state": "READY",
                "database": "ok",
                "leads": leads,
                "agents": agents,
                "embeddings": "enabled" if embeddings_enabled() else "disabled",
                "embedding_model": embedding_model(),
                "workspace_semantic": semantic,
            })
            return
        table = Table(title="Conciencia health")
        table.add_column("Componente", style="cyan")
        table.add_column("Estado", style="green")
        table.add_row("Base de datos", "ok")
        table.add_row("Leads", str(leads))
        table.add_row("Agentes", str(agents))
        table.add_row("Embeddings", f"{'enabled' if embeddings_enabled() else 'disabled'} · {embedding_model()}")
        table.add_row("Workspace semantic", f"{semantic['state']} · {semantic['backend']} · {semantic['indexed']}")
        console.print(table)
    finally:
        db.close()


@project_app.callback(invoke_without_command=True)
def project_root(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Alias legible para `conciencia project list`."""
    if ctx.invoked_subcommand is None:
        project_list(json_out=json_out)


def _project_git_meta(db, project):
    """Git metadata for a project linked to an active workspace root (IW-005)."""
    try:
        from pathlib import Path as _Path

        from app.services import workspace_registry

        root = db.query(workspace_registry.WorkspaceRoot).filter(
            workspace_registry.WorkspaceRoot.project_id == project.id,
            workspace_registry.WorkspaceRoot.active.is_(True),
        ).first()
        if root is None:
            return None
        facts = workspace_registry.git_facts(_Path(root.path))
        if not facts.get("is_repo"):
            return {"is_repo": False}
        try:
            from app.services import workspace_intelligence as _wi

            _urls = _wi.git_remote_urls(_Path(root.path))
            _remote = _wi.normalize_remote(_urls[0]) if _urls else None
        except Exception:  # noqa: BLE001
            _remote = None
        return {"is_repo": True, "branch": facts.get("branch"), "head": facts.get("head"),
                "dirty_files": facts.get("dirty_files"), "last_commit_at": facts.get("last_commit_at"),
                "remote": _remote}
    except Exception:  # noqa: BLE001 - git metadata is best effort
        return None


@project_app.command("list")
def project_list(json_out: bool = typer.Option(False, "--json")):
    """Lista proyectos del workspace con el proyecto actual resaltado."""
    db = _make_session()
    try:
        home = None
        try:
            from app.services.workspace_service import discover_current_project

            home = discover_current_project()
        except Exception:
            home = None
        current_name = (home or {}).get("name")
        projects = db.query(Project).order_by(Project.updated_at.desc()).all()
        rows = []
        for project in projects:
            _git_meta = _project_git_meta(db, project)
            if not project.github_repo and _git_meta and _git_meta.get("remote"):
                project.github_repo = _git_meta["remote"]
            rows.append({
                "id": str(project.id),
                "name": project.name,
                "status": project.status.value if hasattr(project.status, "value") else str(project.status),
                "priority": project.priority.value if hasattr(project.priority, "value") else str(project.priority),
                "category": project.category.value if hasattr(project.category, "value") else str(project.category),
                "github_repo": project.github_repo,
                "tech_stack": project.tech_stack or [],
                "git": _git_meta,
                "current": bool(current_name and project.name.lower() == current_name.lower()),
            })
        if json_out:
            _json(rows)
            return
        if not rows:
            console.print("Sin proyectos.", style="yellow")
            console.print("Creá uno desde la API o inicializá el workspace con: conciencia init")
            return
        table = Table(title=f"Projects ({len(rows)})")
        for col in ("Current", "Name", "Status", "Priority", "Category", "Repo"):
            table.add_column(col, style="cyan" if col in {"Current", "Name"} else None)
        for row in rows:
            mark = "●" if row["current"] else "○"
            table.add_row(mark, row["name"], row["status"], row["priority"], row["category"], row["github_repo"] or "-")
        console.print(table)
        if current_name:
            console.print(f"\nCurrent workspace project: {current_name}")
    finally:
        db.close()


@project_app.command("inspect")
def project_inspect(
    project_id: Optional[str] = typer.Argument(None, help="UUID, nombre, id corto o vacío para usar el contexto actual"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de un proyecto del workspace."""
    db = _make_session()
    try:
        project = _resolve_project(db, project_id)
        if not project:
            if project_id:
                console.print(f"Proyecto no encontrado: {project_id}", style="red")
                raise typer.Exit(1)
            console.print("No pude resolver un proyecto actual. Usá: conciencia project list", style="yellow")
            raise typer.Exit(1)

        from app.models.mission import Mission
        from app.models.task import Task

        missions_count = db.query(Mission).filter(Mission.project_id == project.id).count()
        tasks_count = db.query(Task).filter(Task.project_id == project.id).count()
        payload = {
            "id": str(project.id),
            "name": project.name,
            "description": project.description,
            "status": project.status.value if hasattr(project.status, "value") else str(project.status),
            "priority": project.priority.value if hasattr(project.priority, "value") else str(project.priority),
            "category": project.category.value if hasattr(project.category, "value") else str(project.category),
            "github_repo": project.github_repo,
            "tech_stack": project.tech_stack or [],
            "created_at": project.created_at,
            "updated_at": project.updated_at,
            "missions_count": missions_count,
            "tasks_count": tasks_count,
        }
        if json_out:
            _json(payload)
            return
        table = Table(title=f"Project: {project.name}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for key in ("id", "status", "priority", "category", "github_repo", "missions_count", "tasks_count"):
            table.add_row(key, str(payload[key] or "-"))
        table.add_row("tech_stack", ", ".join(payload["tech_stack"]) or "-")
        if project.description:
            table.add_row("description", project.description)
        console.print(table)
    finally:
        db.close()


def _current_project_id(db, cwd: Optional[str] = None) -> Optional[uuid.UUID]:
    """Resolve the active project from workspace context when possible."""
    project = _resolve_project(db, None, cwd=cwd)
    return project.id if project else None


def _work_scope(db, project: Optional[str], cwd: Optional[str]) -> Optional[uuid.UUID]:
    """Resolve an explicit Work filter; no filter means workspace-wide history."""
    if not project:
        return None
    if project.strip().lower() == "current":
        return _current_project_id(db, cwd=cwd)
    resolved = _resolve_project(db, project, cwd=cwd)
    return resolved.id if resolved else None


def _extract_since_from_text(text: str) -> Optional[str]:
    """Parse a few common natural-language date phrases used for summaries."""
    from datetime import date as _date

    if not text:
        return None
    lower = text.lower()
    iso = re.search(r"(\d{4}-\d{2}-\d{2})", lower)
    if iso:
        return iso.group(1)
    explicit = re.search(r"(\d{1,2}[./]\d{1,2}[./]\d{2,4})", lower)
    if explicit:
        try:
            from app.services.report_dates import parse_report_date
            return parse_report_date(explicit.group(1)).isoformat()
        except ValueError:
            return None
    month_map = {
        "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
        "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
        "noviembre": 11, "diciembre": 12,
    }
    m = re.search(r"(?:desde(?: el)?|a partir de(?: el)?)\s+(\d{1,2})\s+de\s+([a-záéíóúñ]+)", lower)
    if not m:
        return None
    day = int(m.group(1))
    month = month_map.get(m.group(2))
    if not month:
        return None
    year = datetime.now(timezone.utc).year
    try:
        return _date(year, month, day).isoformat()
    except ValueError:
        return None


def _render_work_rows(rows: list[dict], title: str = "Work timeline") -> None:
    if not rows:
        console.print("Sin actividad relevante.", style="yellow")
        return
    table = Table(title=title)
    for col in ("Time", "Type", "Title", "Source", "Project"):
        table.add_column(col, style="cyan" if col in {"Time", "Title"} else None)
    for row in rows:
        table.add_row(
            (row.get("timestamp") or "")[:19],
            row.get("type", "-"),
            row.get("title", "-")[:60],
            f"{row.get('source_type', '-')}: {row.get('source_ref', '-')[:12]}",
            row.get("project_id") or "-",
        )
    console.print(table)


@work_app.callback(invoke_without_command=True)
def work_root(
    ctx: typer.Context,
    since: Optional[str] = typer.Option(None, "--since", help="Fecha inicio ISO o natural simple"),
    until: Optional[str] = typer.Option(None, "--until", help="Fecha fin ISO o natural simple"),
    project: Optional[str] = typer.Option(None, "--project", help="Proyecto UUID, nombre o contexto"),
    limit: int = typer.Option(12, "--limit", help="Máximo de items mostrados"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Overview por defecto del trabajo del workspace."""
    if ctx.invoked_subcommand is not None:
        return
    if since is None:
        since = (datetime.now(timezone.utc).date() - timedelta(days=7)).isoformat()
    work_summarize_cmd(since=since, until=until, project=project, limit=limit, json_out=json_out)


@work_app.command("timeline")
def work_timeline_cmd(
    since: Optional[str] = typer.Option(None, "--since"),
    until: Optional[str] = typer.Option(None, "--until"),
    project: Optional[str] = typer.Option(None, "--project"),
    limit: int = typer.Option(25, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra la línea temporal de actividad de trabajo."""
    from app.services.work_service import collect_work_items

    db = _make_session()
    try:
        scope = _work_scope(db, project, cwd=os.getcwd())
        rows = collect_work_items(db, since=since, until=until, project_id=scope, cwd=os.getcwd())[:limit]
        payload = [row.to_dict() for row in rows]
        if json_out:
            _json(payload)
            return
        _render_work_rows(payload, title="Work timeline")
    finally:
        db.close()


@work_app.command("search")
def work_search_cmd(
    query: str = typer.Argument(..., help="Texto a buscar en trabajo histórico"),
    since: Optional[str] = typer.Option(None, "--since"),
    until: Optional[str] = typer.Option(None, "--until"),
    project: Optional[str] = typer.Option(None, "--project"),
    limit: int = typer.Option(20, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Busca trabajo histórico con relevancia textual y temporal."""
    from app.services.workspace_semantic import retrieve_workspace

    db = _make_session()
    try:
        scope = _work_scope(db, project, cwd=os.getcwd())
        result = retrieve_workspace(
            db,
            query=query,
            since=since,
            until=until,
            project_id=scope,
            limit=limit,
            cwd=os.getcwd(),
        )
        rows = result["items"]
        if json_out:
            _json({"retrieval": result["retrieval"], "embedding_backend": result["embedding_backend"], "lexical_baseline": result["lexical_baseline"], "items": rows})
            return
        if not rows:
            console.print(f'No hubo coincidencias para "{query}".', style="yellow")
            console.print("Probá con otra frase o quitá filtros de fecha/proyecto.")
            return
        table = Table(title=f'Work search ({result["retrieval"]}): "{query}"')
        for col in ("Score", "Time", "Type", "Title", "Source"):
            table.add_column(col, style="cyan" if col in {"Score", "Title"} else None)
        for row in rows:
            table.add_row(
                str(row.get("score", row.get("lexical_score", 0))),
                (row.get("timestamp") or "")[:19],
                row.get("type", "-"),
                row.get("title", "-")[:55],
                f"{row.get('source_type', '-')}: {row.get('source_ref', '-')[:12]}",
            )
        console.print(table)
    finally:
        db.close()


def _deliverable_payload(deliverable) -> dict:
    """Normalize a deliverable/report row for CLI output."""
    return {
        "id": str(deliverable.id),
        "project_id": str(deliverable.project_id) if deliverable.project_id else None,
        "title": deliverable.title,
        "description": deliverable.description,
        "type": getattr(deliverable.type, "value", str(deliverable.type)),
        "status": getattr(deliverable.status, "value", str(deliverable.status)),
        "url": deliverable.url,
        "external_id": deliverable.external_id,
        "created_at": deliverable.created_at.isoformat() if deliverable.created_at else None,
        "updated_at": deliverable.updated_at.isoformat() if getattr(deliverable, "updated_at", None) else None,
    }


def _next_export_path(directory: Path, stem: str, extension: str) -> Path:
    """Never overwrite an export generated by a prior report command."""
    candidate = directory / f"{stem}.{extension}"
    index = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{index}.{extension}"
        index += 1
    return candidate


def _export_professional_report(report: dict, report_id: str, report_dir: Path, format: str) -> Path:
    from app.services import report_renderer

    normalized = {"markdown": "md", "md": "md", "txt": "txt", "json": "json", "pdf": "pdf"}.get(format.casefold())
    if not normalized:
        raise ValueError("Unsupported report format. Use txt, md, json, or pdf.")
    exports = report_dir / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    path = _next_export_path(exports, report_id, normalized)
    if normalized == "md":
        path.write_text(report_renderer.render_markdown(report), encoding="utf-8")
    elif normalized == "txt":
        path.write_text(report_renderer.render_txt(report), encoding="utf-8")
    elif normalized == "json":
        path.write_text(report_renderer.render_json(report), encoding="utf-8")
    else:
        report_renderer.render_pdf(report, path)
    return path


@work_app.command("summarize")
def work_summarize_cmd(
    since: Optional[str] = typer.Option(None, "--since", help="Fecha inicio ISO o natural simple"),
    until: Optional[str] = typer.Option(None, "--until", help="Fecha fin ISO o natural simple"),
    project: Optional[str] = typer.Option(None, "--project", help="Proyecto UUID, nombre o contexto"),
    limit: int = typer.Option(25, "--limit", help="Máximo de actividades base consideradas"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Resume el trabajo del workspace con evidencia y cobertura."""
    from app.services.work_service import collect_work_items, summarize_work, summarize_work_text

    db = _make_session()
    try:
        scope = _work_scope(db, project, cwd=os.getcwd())
        since_value = _extract_since_from_text(since) or since
        summary = summarize_work(db, since=since_value, until=until, project_id=scope, cwd=os.getcwd())
        rows = collect_work_items(db, since=since_value, until=until, project_id=scope, cwd=os.getcwd())[:limit]
        if json_out:
            _json({"summary": summary, "items": [row.to_dict() for row in rows]})
            return
        console.print(summarize_work_text(summary))
        if rows:
            console.print("")
            _render_work_rows([row.to_dict() for row in rows], title="Representative items")
    finally:
        db.close()


@work_app.command("inspect")
def work_inspect_cmd(
    item_id: str = typer.Argument(..., help="WorkItem id o prefijo"),
    project: Optional[str] = typer.Option(None, "--project"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Inspecciona un WorkItem individual."""
    from app.services.work_service import collect_work_items

    db = _make_session()
    try:
        scope = _work_scope(db, project, cwd=os.getcwd())
        items = collect_work_items(db, project_id=scope, cwd=os.getcwd())
        match = next((item for item in items if item.id == item_id or item.id.startswith(item_id)), None)
        if not match:
            console.print(f"WorkItem no encontrado: {item_id}", style="red")
            raise typer.Exit(1)
        payload = match.to_dict()
        if json_out:
            _json(payload)
            return
        table = Table(title=f"WorkItem: {match.title}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for key in ("id", "type", "source_type", "source_ref", "project_id", "timestamp"):
            table.add_row(key, str(payload.get(key) or "-"))
        table.add_row("summary", str(payload.get("summary") or "-"))
        table.add_row("metadata", json.dumps(payload.get("metadata") or {}, ensure_ascii=False))
        console.print(table)
    finally:
        db.close()


def _report_rows(db, project: Optional[str] = None) -> list:
    """Canonical report list query shared by the root alias and `report list`."""
    from app.models.deliverable import Deliverable

    scope = _work_scope(db, project, cwd=os.getcwd())
    query = db.query(Deliverable).filter(Deliverable.type == "report").order_by(Deliverable.created_at.desc())
    return query.filter(Deliverable.project_id == scope).all() if scope else query.all()


def _render_report_list(db, project: Optional[str], json_out: bool) -> None:
    payload = [_deliverable_payload(row) for row in _report_rows(db, project)]
    if json_out:
        _json(payload)
        return
    if not payload:
        console.print("Sin reportes.", style="yellow")
        return
    table = Table(title=f"Reports ({len(payload)})")
    for col in ("ID", "Title", "Status", "Project", "Created"):
        table.add_column(col, style="cyan" if col == "Title" else None)
    for row in payload:
        table.add_row(str(row["id"])[:8], row["title"], row["status"], (row["project_id"] or "-")[:8], (row["created_at"] or "")[:19])
    console.print(table)


def resolve_report_ref(db, ref: str):
    """Resolve latest, full UUID, or a unique UUID prefix without guessing."""
    from app.models.deliverable import Deliverable

    raw = (ref or "").strip()
    reports = db.query(Deliverable).filter(Deliverable.type == "report", Deliverable.status == "final").order_by(Deliverable.created_at.desc()).all()
    if raw.casefold() == "latest":
        if reports:
            return reports[0]
        raise ValueError("Report not found: latest")
    try:
        wanted = uuid.UUID(raw)
    except ValueError:
        matches = [report for report in reports if str(report.id).casefold().startswith(raw.casefold())]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(f"Ambiguous report reference: {raw}")
        raise ValueError(f"Report not found: {raw}")
    report = next((row for row in reports if row.id == wanted), None)
    if not report:
        raise ValueError(f"Report not found: {raw}")
    return report


@report_app.callback(invoke_without_command=True)
def report_root(ctx: typer.Context, json_out: bool = typer.Option(False, "--json")) -> None:
    """Alias legible para `conciencia report list`."""
    if ctx.invoked_subcommand is None:
        db = _make_session()
        try:
            _render_report_list(db, project=None, json_out=json_out)
        finally:
            db.close()


@report_app.command("list")
def report_list(project: Optional[str] = typer.Option(None, "--project"), json_out: bool = typer.Option(False, "--json")):
    """Lista reportes persistidos como deliverables."""
    db = _make_session()
    try:
        _render_report_list(db, project=project, json_out=json_out)
    finally:
        db.close()


@report_app.command("create")
def report_create(
    from_work: bool = typer.Option(True, "--from-work/--no-from-work", help="Construye el report desde el work summary"),
    since: Optional[str] = typer.Option(None, "--since"),
    until: Optional[str] = typer.Option(None, "--until"),
    project: Optional[str] = typer.Option(None, "--project"),
    title: Optional[str] = typer.Option(None, "--title"),
    format: str = typer.Option("markdown", "--format"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un reporte persistente desde el work summary."""
    from pathlib import Path

    from app.models.deliverable import Deliverable, DeliverableStatus, DeliverableType
    from app.services.work_service import summarize_work, summarize_work_text

    db = _make_session()
    try:
        if not from_work:
            console.print("report create actualmente soporta solo --from-work.", style="yellow")
            raise typer.Exit(1)
        # An explicit project creates a project report. No project means the
        # whole workspace; never infer the current directory as a scope.
        scope = _work_scope(db, project, cwd=os.getcwd()) if project else None
        if project and not scope:
            console.print(f"Project not found: {project}", style="red")
            raise typer.Exit(1)
        if scope is None:
            from sqlalchemy import inspect as sqlalchemy_inspect
            columns = {column["name"]: column for column in sqlalchemy_inspect(db.get_bind()).get_columns("deliverables")}
            if columns.get("project_id", {}).get("nullable") is False:
                console.print("Workspace reports require the workspace-reports database migration. Run: alembic upgrade heads", style="red")
                raise typer.Exit(1)
        from app.services import report_renderer
        from app.services.report_service import build_professional_report, to_external_payload

        professional = build_professional_report(
            db, project_id=scope, since=since, until=until, cwd=os.getcwd(), title=title,
        )
        report_dir = Path(".conciencia") / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        db_report = Deliverable(
            project_id=scope,
            title=professional["title"],
            description=report_renderer.render_markdown(professional),
            type=DeliverableType.REPORT,
            status=DeliverableStatus.FINAL,
            external_id=f"professional-work:{professional['period_from']}:{professional['period_to']}",
        )
        db.add(db_report)
        db.commit()
        db.refresh(db_report)
        canonical_path = report_dir / f"{db_report.id}.json"
        canonical_path.write_text(report_renderer.render_json(professional), encoding="utf-8")
        db_report.url = str(canonical_path)
        db.commit()
        export_path = _export_professional_report(professional, str(db_report.id), report_dir, format)
        payload = {"report": _deliverable_payload(db_report), "professional_report": professional, "external_payload": to_external_payload(professional), "canonical_path": str(canonical_path), "export_path": str(export_path)}
        if json_out:
            _json(payload)
        else:
            console.print(f"Report created: {professional['title']}")
            console.print(f"Canonical: {canonical_path}")
            console.print(f"Export: {export_path}")
        return

        summary = summarize_work(db, since=since, until=until, project_id=scope, cwd=os.getcwd())
        report_title = title or f"Work summary {summary.get('period', {}).get('since') or 'workspace'}"
        payload_text = summarize_work_text(summary)
        report_dir = Path(".conciencia") / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        db_report = Deliverable(
            project_id=scope,
            title=report_title,
            description=payload_text,
            type=DeliverableType.REPORT,
            status=DeliverableStatus.FINAL,
            url=str(report_dir / "latest.md"),
            external_id=f"work:{datetime.now(timezone.utc).isoformat()}",
        )
        db.add(db_report)
        db.commit()
        db.refresh(db_report)
        report_path = report_dir / f"{db_report.id}.md"
        if format == "json":
            report_path = report_dir / f"{db_report.id}.json"
            report_path.write_text(json.dumps({"report": _deliverable_payload(db_report), "summary": summary}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        else:
            report_path.write_text(payload_text, encoding="utf-8")
        db_report.url = str(report_path)
        db.commit()
        if json_out:
            _json({"report": _deliverable_payload(db_report), "summary": summary, "path": str(report_path)})
            return
        console.print(f"✓ Report created: {db_report.title}")
        console.print(f"  ID: {db_report.id}")
        console.print(f"  Path: {report_path}")
        console.print("  Next:")
        console.print(f"    conciencia report inspect {db_report.id}")
    finally:
        db.close()


@report_app.command("today")
def report_today(
    project: Optional[str] = typer.Option(None, "--project"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Create a report from today's recorded work."""
    report_create(since="today", until=None, project=project, title=None, format="markdown", json_out=json_out)


@report_app.command("week")
def report_week(
    project: Optional[str] = typer.Option(None, "--project"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Create a report from the last seven days of recorded work."""
    report_create(since=(datetime.now(timezone.utc).date() - timedelta(days=7)).isoformat(), until=None, project=project, title=None, format="markdown", json_out=json_out)


@report_app.command("export")
def report_export(
    report_ref: str = typer.Argument("latest", help="latest, UUID, or unique UUID prefix"),
    format: str = typer.Option("txt", "--format"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Export a canonical professional report without overwriting files."""
    db = _make_session()
    try:
        try:
            report = resolve_report_ref(db, report_ref)
        except ValueError as exc:
            console.print(str(exc), style="red")
            raise typer.Exit(1)
        if not report.url:
            console.print(f"Report not found: {report_ref}", style="red")
            raise typer.Exit(1)
        canonical_path = Path(report.url)
        if not canonical_path.is_file():
            console.print("Latest report has no canonical professional representation. Create a new report first.", style="yellow")
            raise typer.Exit(1)
        try:
            professional = json.loads(canonical_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            console.print("Latest report is not a canonical professional report. Create a new report first.", style="yellow")
            raise typer.Exit(1)
        path = _export_professional_report(professional, str(report.id), canonical_path.parent, format)
        payload = {"title": professional["title"], "format": format, "path": str(path)}
        if json_out:
            _json(payload)
        else:
            console.print(f"Export created: {path}")
    finally:
        db.close()


@report_app.command("inspect")
def report_inspect(
    report_id: str = typer.Argument(..., help="latest, UUID, or unique UUID prefix"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Inspecta un reporte persistido."""
    db = _make_session()
    try:
        try:
            report = resolve_report_ref(db, report_id)
        except ValueError as exc:
            console.print(str(exc), style="red")
            raise typer.Exit(1)
        payload = {
            "id": str(report.id),
            "project_id": str(report.project_id) if report.project_id else None,
            "title": report.title,
            "description": report.description,
            "status": getattr(report.status, "value", str(report.status)),
            "url": report.url,
            "external_id": report.external_id,
            "created_at": report.created_at.isoformat() if report.created_at else None,
        }
        if json_out:
            _json(payload)
            return
        table = Table(title=f"Report: {report.title}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for key in ("id", "project_id", "status", "url", "external_id", "created_at"):
            table.add_row(key, str(payload.get(key) or "-"))
        console.print(table)
        if report.description:
            console.print("\n" + report.description)
    finally:
        db.close()


def _search(db, text: Optional[str], country: Optional[str], region: Optional[str],
            city: Optional[str], category: Optional[str], industry: Optional[str],
            segment: Optional[str], online: Optional[str], min_score: Optional[int],
            sort: str, limit: int) -> SearchQuery:
    sq = SearchQuery(
        query=text or None,
        country=country,
        region=region,
        city=city,
        category=category,
        industry=industry,
        segment=segment,
        online=online,
        min_score=min_score,
        sort=sort,
        page_size=min(200, limit),
        page=1,
    )
    return sq


@app.command("search")
def search(
    query: str = typer.Argument("", help="Texto libre (opcional si usás filtros)"),
    country: Optional[str] = typer.Option(None, "--country", "-c", help="País (default PY)"),
    region: Optional[str] = typer.Option(None, "--region", "-r", help="Región/ciudad"),
    city: Optional[str] = typer.Option(None, "--city", help="Ciudad específica"),
    category: Optional[str] = typer.Option(None, "--category", help="Categoría canónica"),
    industry: Optional[str] = typer.Option(None, "--industry", help="Industria libre"),
    segment: Optional[str] = typer.Option(None, "--segment", help="pyme|mediana|corporativo"),
    online: Optional[str] = typer.Option(None, "--online", help="website|email|phone|any"),
    min_score: Optional[int] = typer.Option(None, "--min-score", help="Score mínimo"),
    sort: str = typer.Option("score", "--sort", help="newest|oldest|score|company"),
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=200),
    json_out: bool = typer.Option(False, "--json", help="Salida JSON"),
):
    """Busca leads (misma lógica que POST /api/v1/leads/search)."""
    db = _make_session()
    try:
        sq = _search(db, query, country, region, city, category, industry, segment, online, min_score, sort, limit)
        res = SearchEngine().execute(db, sq)
        lead_objs = [db.get(Lead, item.id) for item in res.items]
        lead_objs = [l for l in lead_objs if l is not None]
        if json_out:
            _json({"total": res.total, "items": _lead_rows(db, lead_objs, sq)})
            return
        if not res.items:
            # §23 empty state que enseña: filtros + sugerencias accionables
            total_local = db.query(Lead).count()
            filters = {
                "country": country, "region": region, "city": city,
                "category": category, "industry": industry, "segment": segment,
                "online": online, "min_score": min_score,
            }
            activos = " · ".join(f"{k}: {v}" for k, v in filters.items() if v) or "ninguno"
            console.print("Sin resultados.", style="yellow")
            console.print(f"\nHay [bold]{total_local}[/bold] leads en total; tu búsqueda no coincidió con los filtros:")
            console.print(f"  {activos}")
            console.print("\nProbá:")
            if online:
                console.print(f"  • quitar --online {online} (filtra por canal de contacto)")
            if query:
                console.print(f"  • buscar con menos términos: conciencia search \"{query.split()[0] if query.split() else query}\" --country PY")
            console.print("  • correr una caza nueva: conciencia hunt --industry <sector> --country PY")
            console.print("  • ver qué hay: conciencia leads list --limit 10")
            return
        rows = _lead_rows(db, lead_objs, sq)
        table = Table(title=f"Leads ({res.total} total)")
        for col in ("Empresa", "Región", "Sector", "Score", "Oport.", "Calidad"):
            table.add_column(col, style="cyan" if col == "Empresa" else None)
        for r in rows:
            table.add_row(
                r["company"], r.get("region") or "—", r.get("industry") or "—",
                str(r.get("score")), str(r.get("opportunity_score") or "—"), str(r.get("data_quality") or "—"),
            )
        console.print(table)
    finally:
        db.close()


@leads_app.command("list")
def leads_list(
    status: Optional[str] = typer.Option(None, "--status", help="new|contacted|qualified|proposal|won|lost"),
    source: Optional[str] = typer.Option(None, "--source", help="manual|conciencia|overpass|..." ),
    region: Optional[str] = typer.Option(None, "--region"),
    industry: Optional[str] = typer.Option(None, "--industry"),
    sort: str = typer.Option("newest", "--sort"),
    limit: int = typer.Option(50, "--limit", "-n", min=1, max=200),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista leads (igual que GET /api/v1/leads/)."""
    db = _make_session()
    try:
        q = db.query(Lead)
        if status:
            q = q.filter(Lead.status == LeadStatus(status))
        if source:
            q = q.filter(Lead.source == source)
        if region:
            q = q.filter(Lead.region.ilike(f"%{region}%"))
        if industry:
            q = q.filter(Lead.industry.ilike(f"%{industry}%"))
        order = {"oldest": Lead.created_at.asc(), "company": Lead.company.asc(),
                 "score": Lead.score.desc()}.get(sort, Lead.created_at.desc())
        leads = q.order_by(order).limit(limit).all()
        if json_out:
            _json({"total": len(leads), "items": _lead_rows(db, leads)})
            return
        if not leads:
            console.print("Sin leads.", style="yellow")
            return
        table = Table(title=f"Leads ({len(leads)})")
        for col in ("Empresa", "Región", "Sector", "Score", "Status"):
            table.add_column(col, style="cyan" if col == "Empresa" else None)
        for l in leads:
            table.add_row(l.company, l.region or "—", l.industry or "—", str(l.score), l.status.value if hasattr(l.status, "value") else str(l.status))
        console.print(table)
    finally:
        db.close()


@leads_app.command("export")
def leads_export(
    fmt: str = typer.Option("csv", "--format", "-f", help="csv|json"),
    out: str = typer.Option("-", "--out", "-o", help="Archivo de salida ('-' = stdout)"),
    limit: int = typer.Option(5000, "--limit", "-n", min=1, max=100000),
    status: Optional[str] = typer.Option(None, "--status"),
):
    """Exporta leads a CSV/JSON (spec §38)."""
    db = _make_session()
    try:
        q = db.query(Lead).order_by(Lead.created_at.desc())
        if status:
            q = q.filter(Lead.status == LeadStatus(status))
        leads = q.limit(limit).all()
        rows = _lead_rows(db, leads)
        payload = ""
        if fmt == "json":
            payload = json.dumps(rows, ensure_ascii=False, indent=2, default=str)
        else:
            buf = io.StringIO()
            fieldnames = ["id", "company", "contact_name", "email", "phone", "website",
                          "source", "industry", "segment", "region", "status", "score",
                          "opportunity_score", "data_quality", "created_at"]
            writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
            payload = buf.getvalue()
        if out == "-":
            console.print(payload)
        else:
            with open(out, "w", encoding="utf-8", newline="") as f:
                f.write(payload)
            console.print(f"{len(leads)} leads exportados a {out}", style="green")
    finally:
        db.close()


def _get_lead(db, lead_id: str) -> Lead:
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        console.print(f"Lead no encontrado: {lead_id}", style="red")
        raise typer.Exit(1)
    return lead


@lead_app.command("inspect")
def lead_inspect(
    lead_id: str = typer.Argument(..., help="ID del lead"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle completo de un lead (con scores Fase 4)."""
    db = _make_session()
    try:
        lead = _get_lead(db, lead_id)
        d = enrich_lead_dict(lead, db=db)
        if json_out:
            _json(d)
            return
        table = Table(title=lead.company)
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for k in ("id", "contact_name", "email", "phone", "website", "source", "industry",
                  "segment", "region", "status", "score", "opportunity_score", "data_quality"):
            table.add_row(k, str(d.get(k) or "—"))
        console.print(table)
        if d.get("reasons"):
            console.print("\n[cyan]¿Por qué este lead?[/cyan]")
            for r in d["reasons"]:
                console.print(f"  ▸ {r}")
    finally:
        db.close()


@lead_app.command("score")
def lead_score_cmd(
    lead_id: str = typer.Argument(...),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra los scores separados del lead (spec §16)."""
    db = _make_session()
    try:
        lead = _get_lead(db, lead_id)
        weights = get_ranking_weights(db)
        d = {
            "id": lead.id,
            "company": lead.company,
            "lead_score": lead_score(lead, weights),
            "opportunity_score": opportunity_score(lead, weights),
            "data_quality": data_quality_score(lead),
            "persisted_score": lead.score,
            "reasons": explain(lead, None, weights),
        }
        if json_out:
            _json(d)
            return
        for k in ("lead_score", "opportunity_score", "data_quality", "persisted_score"):
            console.print(f"[cyan]{k}[/cyan]: {d[k]}")
        console.print("\n[cyan]Razones:[/cyan]")
        for r in d["reasons"]:
            console.print(f"  ▸ {r}")
    finally:
        db.close()


@lead_app.command("enrich")
def lead_enrich(lead_id: str = typer.Argument(...)):
    """Enriquece desde el website del lead (email/tel)."""
    db = _make_session()
    try:
        lead = _get_lead(db, lead_id)
        result = enrich_from_website(lead)
        if result.get("changed"):
            lead.score = compute_score(
                company=lead.company or "", industry=lead.industry or "",
                source=lead.source or "manual", email=lead.email or "",
                phone=lead.phone or "", notes=lead.notes or "", metadata=lead.meta,
            )
            db.add(add_event(db, lead.id, "enriched", f"Enriquecido desde website: email={result.get('email')} tel={result.get('phone')}"))
            db.commit()
            console.print(f"✅ Enriquecido: email={result.get('email')} tel={result.get('phone')}", style="green")
        else:
            console.print(f"Sin cambios ({result.get('reason', 'ya completo')})", style="yellow")
    finally:
        db.close()


@app.command("hunt")
def hunt(
    source: Optional[str] = typer.Option("overpass", "--source", "-s", help="Fuente (overpass, ...)"),
    limit: Optional[int] = typer.Option(None, "--limit", "-n", help="Máx por fuente"),
    region: Optional[str] = typer.Option(None, "--region", "-r", help="Acotar a región"),
    industry: Optional[str] = typer.Option(None, "--industry", help="Acotar a sector"),
    segment: Optional[str] = typer.Option(None, "--segment", help="pyme|mediana|corporativo"),
):
    """Corre una caza de leads (misma lógica que POST /leads/hunt/run)."""
    db = _make_session()
    try:
        filters = {k: v for k, v in {"industry": industry, "segment": segment, "region": region}.items() if v}
        summary = run_discovery(db, source=source, limit=limit, filters=filters)
        table = Table(title=f"Hunt {source}")
        for col in ("Fuente", "Encontrados", "Nuevos", "Duplicados", "Estado"):
            table.add_column(col, style="cyan")
        for r in summary.get("results", []):
            table.add_row(r["source"], str(r.get("found", 0)), str(r.get("added", 0)),
                          str(r.get("duplicates", 0)), r.get("status", "?"))
        console.print(table)
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@config_app.callback(invoke_without_command=True)
def config_root(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Default seguro para `conciencia config`: muestra settings redacted."""
    if ctx.invoked_subcommand is None:
        config_get(key=None, json_out=json_out)


@config_app.command("get")
def config_get(
    key: Optional[str] = typer.Argument(None, help="Clave corta (search.country) — vacío lista todas"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lee Settings persistentes (tabla settings + env)."""
    db = _make_session()
    try:
        from app.models.setting import Setting
        if key:
            real = CONFIG_KEY_MAP.get(key, key.upper())
            row = db.query(Setting).filter(Setting.key == real).first()
            value = row.value if row else os.getenv(real, "")
            value = _mask_secret(real, value)  # nunca imprimir secrets completos
            if json_out:
                _json({key: value})
            else:
                console.print(f"[cyan]{key}[/cyan] = {value or '∅'}")
            return
        rows = db.query(Setting).order_by(Setting.key).all()
        if json_out:
            _json({r.key: _mask_secret(r.key, r.value) for r in rows})
            return
        table = Table(title="Settings")
        table.add_column("Key", style="cyan")
        table.add_column("Value")
        for r in rows:
            value = _mask_secret(r.key, r.value)
            table.add_row(r.key, value if len(value) < 60 else value[:57] + "...")
        console.print(table)
    finally:
        db.close()


@config_app.command("set")
def config_set(key: str = typer.Argument(...), value: str = typer.Argument(...)):
    """Persiste un setting (ej: `config set search.country BR`)."""
    db = _make_session()
    try:
        from app.models.setting import Setting
        real = CONFIG_KEY_MAP.get(key, key.upper())
        row = db.query(Setting).filter(Setting.key == real).first()
        if row:
            row.value = value
        else:
            db.add(Setting(key=real, value=value))
        db.commit()
        os.environ[real] = value
        console.print(f"✅ {key} ({real}) = {_mask_secret(real, value)}", style="green")
    finally:
        db.close()


@app.command("agents")
@agent_app.command("list")
def agent_list(json_out: bool = typer.Option(False, "--json")):
    """Lista agentes registrados (tabla agents)."""
    db = _make_session()
    try:
        from app.models.agent import Agent
        agents = db.query(Agent).order_by(Agent.name).all()
        if json_out:
            _json([{"id": str(a.id), "name": a.name, "emoji": a.emoji,
                    "role": a.role.value if hasattr(a.role, "value") else str(a.role),
                    "status": a.status.value if hasattr(a.status, "value") else str(a.status)}
                   for a in agents])
            return
        if not agents:
            console.print("Sin agentes registrados.", style="yellow")
            return
        table = Table(title=f"Agentes ({len(agents)})")
        for col in ("Emoji", "Nombre", "Rol", "Estado"):
            table.add_column(col, style="cyan" if col == "Nombre" else None)
        for a in agents:
            table.add_row(a.emoji or "", a.name,
                          a.role.value if hasattr(a.role, "value") else str(a.role),
                          a.status.value if hasattr(a.status, "value") else str(a.status))
        console.print(table)
    finally:
        db.close()


@app.command("modules")
def module_list(json_out: bool = typer.Option(False, "--json")):
    """Lista módulos del sistema (spec §21)."""
    if json_out:
        _json([{"id": m[0], "description": m[1], "status": m[2]} for m in MODULES])
        return
    table = Table(title="Módulos")
    table.add_column("Módulo", style="cyan")
    table.add_column("Descripción")
    table.add_column("Estado")
    for mid, desc, st in MODULES:
        table.add_row(mid, desc, st)
    console.print(table)


MAP_ART = r'''
╔══════════════════════════════════════════════════════════════════════════════╗
║                CONCIENCIA PLATFORM · MAPA CONCEPTUAL (CLI)                  ║
╚══════════════════════════════════════════════════════════════════════════════╝

  1) CAZAR LEADS ────────────────────────────────────────────────────────────
     conciencia hunt ────────► Overpass/OSM (sin API key, bbox configurable)
     leads import ───────────► CSV/JSON manual
                    │ dedupe: nombre normalizado · dominio · teléfono
                    ▼
     ┌─────────────────────┐        ┌─────────────────────┐
     │      DB LEADS       │◄───────│ jobs async + cron   │
     │ (Postgres / SQLite) │        │ (APScheduler, lunes │
     └─────────┬───────────┘        │  09:00 PY)          │
               │                    └─────────────────────┘
               ▼
  2) BUSCAR / RANKEAR ───────────────────────────────────────────────────────
     conciencia search ────► NLU: texto libre + filtros (país/industria/…)
     búsqueda semántica ────► embeddings (simulados o reales, vía UI/API)
                    │
                    ▼
     ┌─────────────────────────────────────────────┐
     │ SCORE INTELLIGENCE (4 scores explicables)   │
     │ · Search Relevance  (match de búsqueda)     │
     │ · Lead Score        (calidad del lead)      │
     │ · Opportunity Score (potencial comercial)   │
     │ · Data Quality      (completitud)           │
     │ + "why this match" (razones)                │
     └─────────────────────────────────────────────┘
               │
               ▼
  3) ENRIQUECER ─────────────────────────────────────────────────────────────
     conciencia lead enrich <id> ──► website → email/tel reales (anti-junk)
     conciencia lead enrich/agent  ─► agentes IA research/classify/contacts
               │
               ▼
  4) PIPELINE CRM ───────────────────────────────────────────────────────────
     new → contacted → qualified → proposal → won / lost
               │
               ▼
  5) PROPONER / EXPORTAR ────────────────────────────────────────────────────
     proposal generate ──► PDF ──► email / WhatsApp
     leads export ──► CSV / JSON

  OPERACIÓN:
     conciencia health  ──► estado DB / leads / agentes / embeddings
     conciencia agents  ──► 11 agentes (SOUL.md) + runtimes multi-proveedor
     conciencia config  ──► settings persistentes (ranking, bbox, cron, …)
     conciencia modules ──► catálogo de módulos (core, leadhunter, crm, …)

  TIP: agregá --json a casi cualquier comando para salida máquina-parseable.
'''


@app.command("map")
def platform_map():
    """Mapa conceptual del flujo de la plataforma (ASCII, CLI-friendly)."""
    console.print(MAP_ART)


# ---------------------------------------------------------------------------
# Missions (Fase B del master prompt: Mission = unidad central de trabajo)
# ---------------------------------------------------------------------------

@mission_app.callback(invoke_without_command=True)
def mission_root(
    ctx: typer.Context,
    status: Optional[str] = typer.Option(None, "--status"),
    type: Optional[str] = typer.Option(None, "--type"),
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=100),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Default seguro para `conciencia mission`: lista misiones recientes."""
    if ctx.invoked_subcommand is None:
        mission_list(status=status, type=type, limit=limit, json_out=json_out)


@mission_app.command("create")
def mission_create(
    name: str = typer.Argument(..., help="Nombre de la misión"),
    objective: str = typer.Argument(..., help="Objetivo"),
    type: str = typer.Option("research", "--type", "-t", help="Tipo: " + ", ".join(MISSION_TYPES)),
    runtime: str = typer.Option("generic", "--runtime", help="Runtime: generic|claude_code|codex|opencode|openclaw|mcp"),
    agents: Optional[str] = typer.Option(None, "--agents", help="IDs de agentes separados por coma"),
    team: Optional[str] = typer.Option(None, "--team", help="ID del team (Fase F): runtime default + miembros"),
    harness: Optional[str] = typer.Option(None, "--harness", help="ID del harness activo (Fase G): contrato de ejecución"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea una misión (draft)."""
    db = _make_session()
    try:
        m = mission_service.create_mission(
            db,
            name=name,
            objective=objective,
            type=type,
            runtime=runtime,
            agent_ids=[a.strip() for a in agents.split(",") if a.strip()] if agents else None,
            team_id=team,
            harness_id=harness,
        )
        if json_out:
            _json(m.to_dict())
        else:
            console.print(f"✅ Misión creada: [cyan]{m.name}[/cyan] ({m.id})")
            console.print(f"   Tipo: {m.type} · Status: {m.status} · Runtime: {m.runtime}" + (f" · Team: {m.team_id}" if m.team_id else "") + (f" · Harness: {m.harness_id}" if m.harness_id else ""))
            console.print(f"   Siguiente: conciencia mission plan {m.id}")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@mission_app.command("list")
def mission_list(
    status: Optional[str] = typer.Option(None, "--status"),
    type: Optional[str] = typer.Option(None, "--type"),
    limit: int = typer.Option(20, "--limit", "-n", min=1, max=100),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista misiones."""
    db = _make_session()
    try:
        missions = mission_service.list_missions(db, status=status, type=type, limit=limit)
        if json_out:
            _json([m.to_dict() for m in missions])
            return
        if not missions:
            console.print("Sin misiones. Creá una con: conciencia mission create", style="yellow")
            return
        table = Table(title=f"Missions ({len(missions)})")
        for col in ("ID", "Nombre", "Tipo", "Status", "Runtime"):
            table.add_column(col, style="cyan" if col == "Nombre" else None)
        for m in missions:
            table.add_row(_mission_ref(m), m.name, m.type, m.status, m.runtime)
        console.print(table)
    finally:
        db.close()


@mission_app.command("inspect")
def mission_inspect(
    mission_id: Optional[str] = typer.Argument(None, help="ID de la misión (UUID o corto M-6998bc52); vacío usa la única misión activa"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de una misión."""
    db = _make_session()
    try:
        if not mission_id:
            mission, hint = _active_mission_or_pick(db)
            if mission is None:
                console.print(hint, style="yellow")
                raise typer.Exit(1)
            mission_id = str(mission.id)
        m = db.query(Mission).filter(Mission.id == uuid.UUID(_resolve_uuid(db, mission_id, "mission"))).first()
        if not m:
            console.print(f"Misión no encontrada: {mission_id}. Probá: conciencia mission list", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(m.to_dict())
            return
        table = Table(title=m.name)
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for k, v in m.to_dict().items():
            table.add_row(k, str(v))
        console.print(table)
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@mission_app.command("plan")
def mission_plan(
    mission_id: str = typer.Argument(..., help="ID de la misión (UUID o corto M-6998bc52)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Genera el workflow por defecto para el tipo de misión."""
    db = _make_session()
    try:
        mid = _resolve_uuid(db, mission_id, "mission")
        m = db.query(Mission).filter(Mission.id == uuid.UUID(mid)).first()
        if not m:
            console.print(f"Misión no encontrada: {mission_id}. Probá: conciencia mission list", style="red")
            raise typer.Exit(1)
        m = mission_service.plan_mission(db, m)
        console.print(f"✅ Misión planeada: workflow [cyan]{m.workflow_id}[/cyan] · status={m.status}")
        console.print(f"   Siguiente: conciencia mission run {_short_id('mission', str(m.id))}")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@mission_app.command("run")
def mission_run(
    mission_id: str = typer.Argument(..., help="ID de la misión (UUID o corto M-6998bc52)"),
    json_out: bool = typer.Option(False, "--json"),
    rerun: bool = typer.Option(False, "--rerun", help="Rerun explícito autorizado de una misión completada"),
    actor: Optional[str] = typer.Option(None, "--actor", help="Usuario aprobador (requerido para --rerun); o env CONCIENCIA_ACTOR"),
    idempotency_key: Optional[str] = typer.Option(None, "--idempotency-key", help="Idempotency-Key para idempotencia por request"),
):
    """Ejecuta la misión (crea MissionRun + corre el workflow)."""
    from app.services import approval_service

    db = _make_session()
    try:
        mid = _resolve_uuid(db, mission_id, "mission")
        m = db.query(Mission).filter(Mission.id == uuid.UUID(mid)).first()
        if not m:
            console.print(f"Misión no encontrada: {mission_id}. Probá: conciencia mission list", style="red")
            raise typer.Exit(1)
        actor_name = actor or os.getenv("CONCIENCIA_ACTOR")
        actor_obj = None
        if actor_name:
            try:
                actor_obj = approval_service.actor_from_username(db, actor_name)
            except approval_service.AuthorizationError as e:
                console.print(f"Error: {e}", style="red")
                raise typer.Exit(1)
        elif rerun:
            console.print("Error: --actor (o CONCIENCIA_ACTOR) es requerido para --rerun", style="red")
            raise typer.Exit(1)
        try:
            run = mission_service.run_mission(
                db, m, rerun=rerun, actor=actor_obj, idempotency_key=idempotency_key
            )
        except (ValueError, approval_service.AuthorizationError) as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(run.to_dict())
            return
        console.print(f"🏃 Misión ejecutada: {m.name}")
        console.print(f"   Run: {run.id} · Status: {run.status}")
        console.print(f"   Costo: {run.cost_usd.get('total', 0)}")
        if run.status == "waiting_approval":
            console.print("   ⏳ Esperando aprobación: conciencia approvals")
        elif run.status == "failed" and run.error:
            console.print(f"   ❌ Error: {run.error}", style="red")
    finally:
        db.close()


@run_app.command("list")
def run_list(
    mission_id: Optional[str] = typer.Option(None, "--mission", "-m"),
    limit: int = typer.Option(20, "--limit", "-n"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista runs de missions."""
    db = _make_session()
    try:
        q = db.query(MissionRun).order_by(MissionRun.started_at.desc())
        if mission_id:
            q = q.filter(MissionRun.mission_id == uuid.UUID(str(mission_id)))
        runs = q.limit(limit).all()
        if json_out:
            _json([r.to_dict() for r in runs])
            return
        if not runs:
            console.print("Sin runs.", style="yellow")
            return
        table = Table(title=f"Mission Runs ({len(runs)})")
        for col in ("ID", "Mission", "Status", "Costo", "Iniciado"):
            table.add_column(col, style="cyan")
        for r in runs:
            table.add_row(str(r.id)[:8], str(r.mission_id)[:8], r.status, str(r.cost_usd.get("total", 0)), (r.started_at or "").strftime("%m-%d %H:%M") if r.started_at else "")
        console.print(table)
    finally:
        db.close()


@run_app.command("inspect")
def run_inspect(
    run_id: str = typer.Argument(..., help="ID del run"),
    steps: bool = typer.Option(False, "--steps", "-s", help="Mostrar desglose por step (Fase H: observabilidad)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de un run (logs, costos, tokens, error).

    Con --steps muestra el desglose por step: status, agente, runtime,
    tokens, costo y duración (Fase H).
    """
    db = _make_session()
    try:
        rid = _resolve_uuid(db, run_id, "run")
        r = db.query(MissionRun).filter(MissionRun.id == uuid.UUID(rid)).first()
        if not r:
            console.print(f"Run no encontrado: {run_id}. Probá: conciencia run list", style="red")
            raise typer.Exit(1)
        if json_out:
            out = r.to_dict()
            if r.workflow_run_id:
                from app.models.workflow import WorkflowRun
                wr = db.query(WorkflowRun).filter(WorkflowRun.id == r.workflow_run_id).first()
                if wr:
                    out["step_results"] = wr.step_results or []
                    out["events"] = wr.events or []
            _json(out)
            return
        table = Table(title=f"Run {r.id}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        d = r.to_dict()
        d.pop("logs", None)
        for k, v in d.items():
            table.add_row(k, str(v))
        console.print(table)

        if r.workflow_run_id:
            from app.models.workflow import WorkflowRun
            wr = db.query(WorkflowRun).filter(WorkflowRun.id == r.workflow_run_id).first()
            if wr and wr.step_results:
                console.print(f"\n[bold cyan]Steps ({len(wr.step_results)}):[/bold cyan]")
                stable = Table(title="Desglose por step")
                for col in ("Step", "Status", "Agente", "Runtime", "Tokens", "Costo", "ms"):
                    stable.add_column(col, style="cyan")
                for s in wr.step_results:
                    tok = (s.get("tokens") or {}).get("total", "-")
                    stable.add_row(
                        s.get("step_name", "?"),
                        s.get("status", "?"),
                        s.get("agent_name") or (f"⚡ {len(s.get('children') or [])} children" if s.get("parallel") else "-"),
                        s.get("runtime") or "-",
                        str(tok),
                        str(s.get("cost") or 0),
                        str(s.get("duration_ms") or "-"),
                    )
                console.print(stable)

        if steps and r.logs:
            console.print(f"\n[bold cyan]Timeline ({len(r.logs)} eventos):[/bold cyan]")
            for lg in r.logs:
                lvl = "red" if lg.get("level") == "error" else None
                console.print(f"  {lg.get('ts', '')[:23]} {lg.get('message', '')}", style=lvl, markup=False)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fase E — Mission Planning: conciencia ask (master prompt §9/§E)
# ---------------------------------------------------------------------------

@run_app.command("logs")
def run_logs(
    run_id: str = typer.Argument(..., help="ID del run"),
    limit: int = typer.Option(50, "--limit", "-n", min=1, max=500),
    json_out: bool = typer.Option(False, "--json"),
):
    """Show the persisted event timeline for a mission run."""
    db = _make_session()
    try:
        try:
            parsed_id = uuid.UUID(str(run_id))
        except ValueError:
            console.print(f"Run no encontrado: {run_id}", style="red")
            raise typer.Exit(1)
        run = db.query(MissionRun).filter(MissionRun.id == parsed_id).first()
        if not run:
            console.print(f"Run no encontrado: {run_id}", style="red")
            raise typer.Exit(1)
        logs = (run.logs or [])[-limit:]
        if json_out:
            _json(logs)
            return
        if not logs:
            console.print("Sin logs.", style="yellow")
            return
        for entry in logs:
            style = "red" if entry.get("level") == "error" else None
            console.print(
                f"{entry.get('ts', '')[:23]} {entry.get('level', 'info'):<5} {entry.get('message', '')}",
                style=style,
                markup=False,
            )
    finally:
        db.close()


def _render_command_rows(rows: list[dict], title: str = "Commands") -> None:
    if not rows:
        return
    table = Table(title=title)
    for col in ("Command", "Category", "Description"):
        table.add_column(col, style="cyan" if col == "Command" else None)
    for row in rows:
        table.add_row(row["command"], row["category"], row["description"][:70])
    console.print(table)


def _navigator_search(db, query: str, limit: int = 8) -> dict:
    from app.services.command_registry import search_commands
    from app.services.workspace_semantic import retrieve_workspace

    workspace = retrieve_workspace(db, query=query, cwd=os.getcwd(), limit=limit)
    return {
        "query": query,
        "commands": search_commands(query),
        "retrieval": workspace["retrieval"],
        "embedding_backend": workspace["embedding_backend"],
        "items": workspace["items"],
    }


def _shell_agent_boundary(raw: str) -> dict:
    """Parse '@runtime task'. Delegates to the deterministic router (IW-001/002)."""
    from app.services import shell_router

    return shell_router.route_prefix_runtime(raw)


@app.command("actions")
def actions_cmd(
    query: Optional[str] = typer.Argument(None, help="Filtro opcional"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista acciones conocidas para CLI, shell y futura Web CLI."""
    from app.services.command_registry import list_commands, search_commands

    rows = search_commands(query) if query else list_commands()
    if json_out:
        _json(rows)
        return
    _render_command_rows(rows)


@app.command("nav")
def nav_cmd(
    query: str = typer.Argument(..., help="Buscar en workspace y comandos"),
    limit: int = typer.Option(8, "--limit", "-n", min=1, max=30),
    json_out: bool = typer.Option(False, "--json"),
):
    """Navegador deterministico del workspace."""
    db = _make_session()
    try:
        result = _navigator_search(db, query, limit=limit)
        if json_out:
            _json(result)
            return
        _render_command_rows(result["commands"], title=f'Command matches: "{query}"')
        console.print(f'Workspace retrieval ({result["retrieval"]})')
        if result["embedding_backend"] == "lexical":
            console.print("Embeddings unavailable; using lexical retrieval.", style="yellow")
        if result["items"]:
            _render_work_rows(result["items"], title="Workspace matches")
        else:
            console.print("Sin coincidencias relevantes.", style="yellow")
    finally:
        db.close()


def _call_safely(fn, **overrides):
    """Invoke a Typer-decorated handler with concrete values.

    Typer handlers declare defaults as OptionInfo/ArgumentInfo objects; calling them directly
    leaves those objects in parameters (e.g. int(limit) -> TypeError, bool(yes) -> True).
    """
    import inspect as _inspect

    from typer.models import ArgumentInfo, OptionInfo

    kwargs = {}
    for name, param in _inspect.signature(fn).parameters.items():
        if name in overrides:
            kwargs[name] = overrides[name]
        elif isinstance(param.default, (OptionInfo, ArgumentInfo)):
            kwargs[name] = param.default.default
    return fn(**kwargs)


def _shell_dispatch(result: dict, json_out: bool) -> None:
    """Dispatch a router contract to canonical CLI handlers via _call_safely (no OptionInfo leaks)."""
    kind = result.get("kind")
    intent = result.get("intent")
    if kind in {"ambiguous", "unsupported", "requires_ai", "requires_authorization", "empty"}:
        console.print(result.get("message") or "No pude interpretar la entrada.", style="yellow")
        for suggestion in (result.get("suggestions") or [])[:5]:
            console.print(f"  - {suggestion}")
        return
    if intent == "help":
        _call_safely(actions_cmd, query=None, json_out=json_out)
    elif intent == "search.files":
        _call_safely(nav_cmd, query=(result.get("args") or {}).get("query", ""), json_out=json_out)
    elif intent == "ask.mission":
        _call_safely(ask_cmd, text=(result.get("args") or {}).get("query", ""), yes=False, json_out=json_out)
    elif intent == "runtime.route":
        payload = {"route": "agent_boundary", "runtime": (result.get("args") or {}).get("runtime"),
                   "task": (result.get("args") or {}).get("task", ""), "status": "proposed",
                   "message": result.get("message"), "next": result.get("command")}
        if json_out:
            _json(payload)
        else:
            console.print(payload["message"])
            console.print(f"Next: {payload['next']}")
    elif intent == "attention.list":
        _call_safely(approvals_list, json_out=json_out)
    elif intent == "projects.list":
        _call_safely(project_list, json_out=json_out)
    elif intent == "workspace.summary":
        _call_safely(workspace_summary_cmd, ref=None, json_out=json_out)
    elif intent == "projects.diagnose":
        _call_safely(workspace_doctor_cmd, ref=None, json_out=json_out)
    elif intent == "agents.status":
        _call_safely(runtime_list, json_out=json_out)
    elif intent == "missions.pending":
        _call_safely(mission_list, json_out=json_out)
    elif intent == "files.recent":
        _call_safely(workspace_recent_cmd, json_out=json_out)
    else:
        command = result.get("command")
        console.print(f"Next: {command}" if command else "No handler for this intent yet.")


@app.command("shell")
def shell_cmd(json_out: bool = typer.Option(False, "--json")):
    """Shell liviano: / busca, > pregunta, @ runtime, ! atencion, ? ayuda + intents ES/EN/PT."""
    if not sys.stdin.isatty():
        console.print("conciencia shell requiere TTY interactiva. Usa nav/ask/approvals para scripts.", style="yellow")
        raise typer.Exit(1)
    from app.services import shell_router

    console.print("CONCIENCIA")
    console.print("/ search  > ask  @ runtime  ! attention  ? help  q quit")
    while True:
        try:
            raw = typer.prompt("conciencia")
        except Exception:  # noqa: BLE001 - EOF / Ctrl-C / Abort
            return
        if not raw or not raw.strip():
            continue
        if raw.strip().lower() in shell_router.QUIT_WORDS:
            return
        result = shell_router.route_input(raw)
        try:
            _shell_dispatch(result, json_out)
        except typer.Exit:
            continue
        except Exception as exc:  # noqa: BLE001 - the shell never closes on an error
            console.print(f"Error: {type(exc).__name__}: {exc}", style="red")


@app.command("ask")
def ask_cmd(
    text: Optional[str] = typer.Argument(None, help="Texto natural: qué querés lograr"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Confirmar y crear sin preguntar"),
    json_out: bool = typer.Option(False, "--json", help="Mostrar la propuesta como JSON (no crea nada)"),
):
    """Texto natural → propuesta de misión. Confirma antes de crear."""
    from app.services import ask_service

    db = _make_session()
    try:
        if not text:
            text = typer.prompt("Qué querés lograr").strip()
        if not text:
            raise ValueError("El objetivo no puede estar vacío")
        route = ask_service.route_request(text)
        if route["route"] in {"status_query", "recommendation_query", "runtime_query"}:
            from app.services.workspace_service import workspace_home

            home = workspace_home(db, cwd=os.getcwd())
            if route["route"] == "status_query":
                payload = {"route": route, "current": home["current"], "active_work": home["active_work"], "recent_work": home["recent_work"]}
                lines = [f"Current: {home['current']['name']}"] + [f"{row['status']}: {row['name']}" for row in home["active_work"][:5]]
            elif route["route"] == "recommendation_query":
                payload = {"route": route, "recommendations": home["recommendations"]}
                lines = [f"{row['severity']}: {row['reason']} -> {row['command']}" for row in home["recommendations"]]
            else:
                payload = {"route": route, "workforce": home["workforce"]}
                lines = [_workforce_line(row) for row in home["workforce"]]
            if json_out:
                _json(payload)
            else:
                console.print("\n".join(lines or ["No operational items found."]))
            return
        if route["route"] == "report_request":
            command = "conciencia report create --since today"
            payload = {"route": route, "action": "report_proposal", "command": command, "mutates": True}
            if json_out:
                _json(payload)
            else:
                console.print("Report proposal: summarize today's work before creating a persisted report.")
                console.print(f"Next: {command}")
            return
        if route["route"] == "external_action_request":
            from app.services.connection_service import inspect_connection

            linteam = inspect_connection(db, "linteam")
            payload = {"route": route, "connection": linteam, "state": "blocked", "reason": "LINTEAM connection not configured.", "mutates": False}
            if json_out:
                _json(payload)
            else:
                console.print("Blocked: LINTEAM connection not configured.", style="yellow")
                console.print("No external action was created.")
            return
        if route["route"] in {"workspace_summary", "workspace_query"}:
            from app.services import work_service
            from app.services.workspace_semantic import retrieve_workspace

            since_value = _extract_since_from_text(text)
            if route["route"] == "workspace_summary" and not since_value:
                since_value = (datetime.now(timezone.utc).date() - timedelta(days=30)).isoformat()
            # Questions about past work search the workspace by default, so
            # unscoped historical evidence remains visible.
            scope = None
            if route["route"] == "workspace_query":
                result = retrieve_workspace(
                    db,
                    query=text,
                    since=since_value,
                    project_id=scope,
                    cwd=os.getcwd(),
                    limit=12,
                )
                items = result["items"]
                if json_out:
                    _json({"route": route, "retrieval": result["retrieval"], "embedding_backend": result["embedding_backend"], "items": items})
                else:
                    console.print(f'Workspace retrieval ({result["retrieval"]}) · {route["reason"]}')
                    if not items:
                        console.print("Sin coincidencias relevantes.", style="yellow")
                    else:
                        _render_work_rows(items, title="Workspace retrieval")
                return

            summary = work_service.summarize_work(
                db,
                since=since_value,
                project_id=scope,
                cwd=os.getcwd(),
            )
            items = work_service.collect_work_items(
                db,
                since=since_value,
                project_id=scope,
                cwd=os.getcwd(),
            )[:12]
            if json_out:
                _json({"route": route, "summary": summary, "items": [row.to_dict() for row in items]})
            else:
                console.print(f'Workspace summary · {route["reason"]}')
                console.print(work_service.summarize_work_text(summary))
                if items:
                    console.print("")
                    _render_work_rows([row.to_dict() for row in items], title="Evidence trail")
            return
        proposal = ask_service.build_proposal(db, text)
        if json_out:
            _json(proposal)
            return

        console.print(f"[bold cyan]📋 Propuesta de misión[/bold cyan] — tipo: {proposal['mission_type']}")
        console.print(f"   Nombre: {proposal['name']}")
        console.print(f"   Runtime: {proposal['runtime']}")
        intent = proposal["intent"]
        alternative = f" · alternativa: {intent['alternative']}" if intent.get("alternative") else ""
        console.print(f"   Confianza de intent: {intent['confidence']:.0%}{alternative}")
        readiness = proposal["readiness"]
        console.print(f"   Workflow resoluble: {readiness['workflow']['resolvable']} ({readiness['workflow']['reason']})")
        execution_state = "READY" if readiness["runtime"]["ready"] else "BLOCKED"
        console.print(f"   Execution readiness: {execution_state} ({readiness['runtime']['reason']})")
        if readiness["runtime"].get("action"):
            console.print(f"   Acción requerida: {readiness['runtime']['action']}")
        cost = proposal["cost_estimate"]
        console.print(f"   Costo est.: ${cost['cost_usd']} · {cost['tokens_total']} tokens ({cost['model']})")
        if proposal.get("team"):
            t = proposal["team"]
            console.print(f"   👥 Team sugerido: {t['name']} ({t['coverage']}% match · {t['members_count']} miembros · runtime {t['default_runtime']})")
        if proposal["agents"]:
            console.print("   Agentes sugeridos:")
            for a in proposal["agents"]:
                console.print(f"     • {a['name']} ({a['role']}) — {a['coverage']}% match · score {a['score']} · {a['runtime']}/{a['model']}")
        else:
            console.print("   Agentes sugeridos: ninguno con match (revisá capabilities)", style="yellow")
        console.print("   Workflow:")
        for i, s in enumerate(proposal["workflow"]):
            gate = " 🔒 aprobación" if s["approval"] else ""
            par = " ⚡ paralelo" if s.get("parallel") else ""
            console.print(f"     {i}: {s['name']}{gate}{par}")
        console.print("   Criterios de éxito:")
        for c in proposal["success_criteria"]:
            console.print(f"     • {c}")

        if not yes and not typer.confirm("\n¿Crear la misión?", default=False):
            console.print("Cancelado.", style="yellow")
            raise typer.Exit(0)

        m = ask_service.create_from_proposal(db, proposal)
        short = _short_id("mission", str(m.id))
        console.print(f"✅ Misión creada: [cyan]{m.name}[/cyan] ({short})")
        console.print(f"   Tipo: {m.type} · Status: {m.status} · Runtime: {m.runtime}")
        console.print("   Next:")
        console.print(f"     conciencia mission plan {short}")
        console.print(f"     conciencia mission inspect {short}")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@app.command("approvals")
def approvals_list(json_out: bool = typer.Option(False, "--json")):
    """Lista misiones esperando aprobación."""
    db = _make_session()
    try:
        rows = _all_pending_approvals(db)
        if json_out:
            _json(rows)
            return
        _render_approval_rows(rows)
    finally:
        db.close()


@app.command("approve")
def approve(
    mission_id: str = typer.Argument(..., help="Mission ref (M-xxxxxxxx / UUID) or workflow-run ref (W-xxxxxxxx)"),
    step_index: Optional[int] = typer.Argument(None, help="Step index; optional when only one gate is pending"),
    reject: bool = typer.Option(False, "--reject", help="Reject instead of approve"),
    actor: Optional[str] = typer.Option(None, "--actor", help="Username del aprobador (rol admin/owner/ceo); o env CONCIENCIA_ACTOR"),
    idempotency_key: Optional[str] = typer.Option(None, "--idempotency-key", help="Idempotency-Key para requests duplicados"),
):
    """Approve or reject a pending human-approval gate (mission or workflow run)."""
    from app.services import approval_service

    db = _make_session()
    try:
        raw = str(mission_id).strip()
        mission = None
        if not raw.upper().startswith("W-"):
            try:
                mid = _resolve_uuid(db, raw, "mission")
            except typer.Exit:
                mid = None
            if mid:
                mission = db.query(Mission).filter(Mission.id == uuid.UUID(mid)).first()

        if mission is not None:
            pending = _pending_approval_steps(db, mission)
            if not pending:
                console.print(_t("This mission has no pending approvals. Run: conciencia approvals",
                                 "Esta mision no tiene approvals pendientes."), style="yellow")
                raise typer.Exit(1)
            if step_index is None:
                if len(pending) == 1:
                    # Validate the approver identity BEFORE the interactive confirmation
                    # prompt (fail closed; never ask "Approve?" for an unauthorized actor).
                    actor_name = actor or os.getenv("CONCIENCIA_ACTOR")
                    if not actor_name:
                        console.print("Error: --actor (o CONCIENCIA_ACTOR) es requerido para aprobar/rechazar (identidad del aprobador)", style="red")
                        raise typer.Exit(1)
                    try:
                        approval_service.actor_from_username(db, actor_name)
                    except approval_service.AuthorizationError as e:
                        console.print(f"Error: {e}", style="red")
                        raise typer.Exit(1)
                    step_index = int(pending[0]["step_index"])
                    console.print("Mission")
                    console.print(mission.name)
                    console.print("")
                    console.print("Approval")
                    console.print(f"Step {step_index} - {pending[0]['step_name']}")
                    if reject:
                        console.print("Rejecting explicit --reject request.")
                    elif sys.stdin.isatty() and not typer.confirm("Approve?", default=True):
                        console.print("Cancelado.", style="yellow")
                        raise typer.Exit(0)
                else:
                    console.print(f"Esta mision tiene {len(pending)} approvals pendientes:", style="yellow")
                    _render_approval_rows(pending)
                    console.print(f"Run: conciencia approve {_mission_ref(mission)} {pending[0]['step_index']}")
                    raise typer.Exit(1)
            gate = next((p for p in pending if int(p["step_index"]) == int(step_index)), pending[0])
            wf_run_id = gate["workflow_run_id"]
            gate_label = _gate_ref(gate)
        else:
            ref = raw[2:] if raw.upper().startswith("W-") else raw
            gates = approval_service.pending_gates(db, limit=200)
            matches = [g for g in gates
                       if g["workflow_run_id"] == ref or g["workflow_run_id"].startswith(ref)]
            if not matches:
                console.print(_t(f"No pending gate matches '{mission_id}'. Run: conciencia approvals",
                                 f"No hay un gate pendiente que coincida con '{mission_id}'. Proba: conciencia approvals"),
                              style="red")
                raise typer.Exit(1)
            gate = matches[0]
            wf_run_id = gate["workflow_run_id"]
            gate_label = "W-" + str(gate.get("workflow_run_ref") or wf_run_id[:8])
            if step_index is None:
                if len(matches) == 1:
                    step_index = int(gate["step_index"])
                else:
                    console.print(f"Hay {len(matches)} gates para ese ref; pasá el step index.", style="yellow")
                    _render_approval_rows(matches)
                    raise typer.Exit(1)

        actor_name = actor or os.getenv("CONCIENCIA_ACTOR")
        if not actor_name:
            console.print("Error: --actor (o CONCIENCIA_ACTOR) es requerido para aprobar/rechazar (identidad del aprobador)", style="red")
            raise typer.Exit(1)
        try:
            actor_obj = approval_service.actor_from_username(db, actor_name)
        except approval_service.AuthorizationError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        wf_run = approval_service.approve_gate(
            db, wf_run_id, int(step_index), approved=not reject,
            actor=actor_obj, idempotency_key=idempotency_key,
        )
        action = _t("Rejected", "Rechazado") if reject else _t("Approved", "Aprobado")
        console.print(f"{action} step {step_index} de gate {gate_label}")
        console.print(f"   Run status: {wf_run.status}")
        if wf_run.status == "waiting_approval":
            console.print(_t("   Next step is waiting for approval", "   Siguiente step esperando aprobacion"))
        elif wf_run.status == "completed":
            console.print(_t("   Mission completed", "   Mision completada"))
    except (ValueError, approval_service.AuthorizationError) as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@app.command("reject")
def reject(
    mission_id: str = typer.Argument(..., help="Mission ref (M-xxxxxxxx / UUID) or workflow-run ref (W-xxxxxxxx)"),
    step_index: int = typer.Argument(..., help="Step index to reject"),
    actor: Optional[str] = typer.Option(None, "--actor", help="Username del aprobador (rol admin/owner/ceo); o env CONCIENCIA_ACTOR"),
    idempotency_key: Optional[str] = typer.Option(None, "--idempotency-key", help="Idempotency-Key para requests duplicados"),
):
    """Reject a pending approval gate (alias of approve --reject)."""
    approve(mission_id=mission_id, step_index=step_index, reject=True, actor=actor, idempotency_key=idempotency_key)


@app.command("status")
def status_cmd(json_out: bool = typer.Option(False, "--json")):
    """Resumen general (missions por estado, approvals pendientes, agents, knowledge).

    master-prompt-cli §25: overview accionable de mission control.
    """
    db = _make_session()
    try:
        from app.db_bootstrap import schema_status, STATE_READY

        _schema = schema_status(db)
        if _schema["state"] != STATE_READY:
            if json_out:
                _json({
                    "state": _schema["state"],
                    "reason": _schema["reason"],
                    "next_step": _schema.get("action"),
                })
                return
            console.print("[bold cyan]Conciencia status[/bold cyan]")
            console.print(f"{_schema['state']}: {_schema['reason']}")
            if _schema.get("action"):
                console.print(f"Siguiente paso: [bold]{_schema['action']}[/bold]")
            return

        from app.models.agent import Agent
        from app.modules.leadhunter.models import Lead
        from app.services.capability_readiness import execution_overview
        from app.modules.leadhunter.embeddings import embeddings_enabled, embedding_model

        missions = db.query(Mission).count()
        runs = db.query(MissionRun).count()
        leads = db.query(Lead).count()
        agents = db.query(Agent).count()
        awaiting = db.query(Mission).filter(Mission.status == "waiting_approval").count()
        running = db.query(Mission).filter(Mission.status == "running").count()
        planned = db.query(Mission).filter(Mission.status.in_(["planned", "ready"])).count()
        completed = db.query(Mission).filter(Mission.status == "completed").count()
        failed = db.query(Mission).filter(Mission.status == "failed").count()
        runtimes = execution_overview(db)
        emb_state = "enabled" if embeddings_enabled() else "disabled"
        emb_model = embedding_model()

        if json_out:
            _json({
                "missions": missions,
                "missions_by_status": {"running": running, "planned": planned,
                                       "waiting_approval": awaiting,
                                       "completed": completed, "failed": failed},
                "runs": runs,
                "agents": agents,
                "leads": leads,
                "approvals_pending": awaiting,
                "execution": runtimes.get("overall"),
                "runtimes_ready": len([r for r in runtimes.get("runtimes", []) if r.get("ready")]),
                "runtimes_total": len(runtimes.get("runtimes", [])),
                "embeddings": emb_state,
            })
            return

        console.print("[bold cyan]Conciencia status[/bold cyan]")
        table = Table(title="Misiones")
        table.add_column("Estado", style="cyan")
        table.add_column("Cantidad")
        for label, n in (("running", running), ("planned/ready", planned),
                         ("waiting_approval", awaiting), ("completed", completed),
                         ("failed", failed)):
            table.add_row(label, str(n))
        console.print(table)

        extra = Table(title="Sistema")
        extra.add_column("Componente", style="cyan")
        extra.add_column("Estado")
        extra.add_row("Total misiones", str(missions))
        extra.add_row("Runs", str(runs))
        extra.add_row("Agentes", str(agents))
        extra.add_row("Leads (knowledge)", str(leads))
        rt = runtimes.get("runtimes", [])
        extra.add_row("Runtimes", f"{len([r for r in rt if r.get('ready')])} / {len(rt)} listos")
        extra.add_row("Embeddings", emb_state + (f" ({emb_model})" if emb_state == "enabled" else ""))
        console.print(extra)

        if awaiting:
            console.print(f"\n[yellow]⚠ {awaiting} misión(es) espera(n) tu aprobación: conciencia approvals[/yellow]")
        else:
            console.print("\nSin aprobaciones pendientes.", style="green")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fase C — CLI Foundation: init, doctor, agent inspect/run, workflow, runtime/tool/model
# ---------------------------------------------------------------------------

def _init_local_sqlite(root, conf_dir):
    """Create/refresh a local SQLite workspace (schema + built-in agents).

    Delegates to the unified, idempotent bootstrap (``app.db_bootstrap``):
    in-process (no subprocess), no HTTP server, no scheduler, no API keys,
    never touches the PostgreSQL configuration and never deletes data.
    """
    from app.db_bootstrap import bootstrap_database

    db_name = (os.getenv("CONCIENCIA_LOCAL_DB") or "conciencia-local.db").strip() or "conciencia-local.db"
    db_path = Path(db_name).expanduser()
    if not db_path.is_absolute():
        db_path = (Path(root) / db_path).resolve()
    url = "sqlite:///" + db_path.as_posix()
    report = bootstrap_database(
        url, base_dir=root, seed_agents=True, simulated_runtime=True, create_local_admin=True
    )
    ok = bool(report.get("ok"))
    try:
        (conf_dir / "local.env").write_text(
            "# Local SQLite demo mode (explicit)\n"
            f"DATABASE_URL={url}\n"
            "# PowerShell:  $env:DATABASE_URL='" + url + "'   (or  $env:CONCIENCIA_LOCAL_MODE='1')\n",
            encoding="utf-8",
        )
    except OSError:
        pass
    detail = ""
    if not ok:
        detail = str(report.get("error") or report.get("schema_state") or "bootstrap failed")[-600:]
    return {
        "ok": ok,
        "url": url,
        "path": str(db_path),
        "detail": detail,
        "report": report,
    }



@app.command("init")
def init_cmd(
    dir: str = typer.Argument(".", help="Project directory to initialize"),
    local: bool = typer.Option(False, "--local", help="Create a local SQLite demo database (schema + agents) and a .conciencia/local.env hint."),
    json_out: bool = typer.Option(False, "--json"),
):
    """Detect project context (git, stack, CI) and create .conciencia/ (--local: SQLite demo DB)."""
    """Detecta contexto del proyecto (git, stack, CI) y crea .conciencia/."""
    from pathlib import Path

    root = Path(dir).resolve()
    if not root.is_dir():
        console.print(f"Directorio no encontrado: {root}", style="red")
        raise typer.Exit(1)

    info = _detect_project_context(str(root))

    # crear .conciencia/
    conf_dir = root / ".conciencia"
    conf_dir.mkdir(exist_ok=True)
    (conf_dir / "project.yaml").write_text(
        f"# Generado por `conciencia init` — {datetime.utcnow().isoformat()}Z\n"
        f"name: {root.name}\n"
        f"path: {root}\n"
        f"git: {str(info['git']).lower()}\n"
        f"branch: {info['branch'] or 'none'}\n"
        f"stack:\n" + "".join(f"  - {s}\n" for s in info["stack"]),
        encoding="utf-8",
    )
    (conf_dir / "context.md").write_text(
        f"# Contexto del proyecto: {root.name}\n\n"
        f"- Git: {info['git']} ({info['branch'] or 'sin branch'})\n"
        f"- Remotes: {', '.join(info['remotes']) or 'ninguno'}\n"
        f"- Stack detectado: {', '.join(info['stack']) or 'no detectado'}\n",
        encoding="utf-8",
    )

    registered = None
    try:
        from app.db_bootstrap import STATE_READY, schema_status
        from app.services import workspace_registry

        _db = _make_session()
        try:
            if schema_status(_db)["state"] == STATE_READY:
                registered = workspace_registry.add_root(_db, root, label=root.name, kind="project")
            else:
                registered = {"error": "database not initialized; run: conciencia setup --local"}
        finally:
            _db.close()
    except Exception as exc:  # noqa: BLE001 - init must not fail because of the registry
        registered = {"error": f"{type(exc).__name__}: {exc}"}

    local_info = None
    if local:
        local_info = _init_local_sqlite(root, conf_dir)

    if json_out:
        payload = dict(info, workspace_root=registered)
        if local_info is not None:
            payload["local_db"] = local_info
        _json(payload)
        return
    console.print(f"✅ Proyecto inicializado: [cyan]{root.name}[/cyan]")
    console.print(f"   Git: {info['git']} · Branch: {info['branch'] or '-'} · Remotes: {len(info['remotes'])}")
    console.print(f"   Stack: {', '.join(info['stack']) or 'no detectado'}")
    console.print(f"   Creado: {conf_dir}/project.yaml + context.md")
    if isinstance(registered, dict) and registered.get("id"):
        console.print(f"   Registered workspace root: [cyan]{registered['label']}[/cyan] ({registered['short_id']}) · project: {registered.get('project') or '-'}")
        console.print("   Next: conciencia workspace scan")
    elif isinstance(registered, dict) and registered.get("error"):
        console.print(f"   Workspace root not registered: {registered['error']}", style="yellow")
    if local_info is not None:
        if local_info["ok"]:
            console.print(_t(
                f"   Local SQLite demo DB ready: {local_info['path']}",
                f"   DB local SQLite demo listo: {local_info['path']}",
            ), style="green")
            console.print(_t(
                "   Next: set DATABASE_URL and run: conciencia doctor",
                "   Siguiente: exporta DATABASE_URL y corre: conciencia doctor",
            ))
            console.print(f"   $env:DATABASE_URL='{local_info['url']}'")
            console.print("   (see .conciencia/local.env)")
        else:
            console.print(f"   Local SQLite demo DB FAILED: {local_info['detail']}", style="red")
            raise typer.Exit(1)


@app.command("doctor")
def doctor_cmd(json_out: bool = typer.Option(False, "--json")):
    """Diagnostico accionable: entorno, DB, esquema, runtimes, embeddings.

    Estados: READY | DEGRADED | NOT_INITIALIZED | BLOCKED. Nunca consulta
    tablas inexistentes (DX-007) y nunca muestra tracebacks por problemas de
    configuracion (DX-005). No modifica el estado del sistema.
    """
    import platform as _platform
    import sqlalchemy
    from app.db_bootstrap import schema_status, STATE_READY

    checks = []

    def _check(name, state, detail, action=None):
        checks.append({"name": name, "state": state, "detail": detail, "action": action})

    py_ok = sys.version_info >= (3, 11)
    _check("python", "ready" if py_ok else "blocked", f"Python {_platform.python_version()}",
           None if py_ok else "Instala Python 3.11 o superior")
    _check("cli", "ready", f"conciencia {CLI_VERSION}")

    db = None
    schema = None
    execution = {"overall": "UNKNOWN", "ready": False, "runtimes": []}
    semantic = {"state": "unknown", "backend": "-", "model": "-", "indexed": 0,
                "reason": "esquema no inicializado"}
    try:
        db = _make_session()
        db.execute(sqlalchemy.text("SELECT 1"))
        _check("database", "ready", "conexion ok")
        schema = schema_status(db)
        if schema["state"] == STATE_READY:
            _check("schema", "ready", f"{len(schema['tables_present'])} tablas requeridas presentes")
        elif schema["state"] == "NOT_INITIALIZED":
            _check("schema", "not_initialized", schema["reason"], schema.get("action"))
        else:
            _check("schema", "blocked", schema["reason"], schema.get("action"))
    except Exception as e:  # noqa: BLE001 - doctor must never raise a traceback
        db = None
        _check("database", "blocked", f"sin conexion ({type(e).__name__})",
               "conciencia setup --local  (o configura DATABASE_URL)")

    schema_ready = bool(schema and schema["state"] == STATE_READY)
    if db is not None and schema_ready:
        from app.services.capability_readiness import execution_overview
        execution = execution_overview(db)
        if execution.get("ready"):
            _check("execution", "ready", execution.get("overall"))
        else:
            _check("execution", "degraded", execution.get("overall"),
                   "conciencia setup --local  (provider simulado, sin API keys)")
        try:
            from app.services.workspace_semantic import workspace_semantic_status
            semantic = workspace_semantic_status(db)
        except Exception:  # noqa: BLE001
            pass
    elif db is not None:
        _check("execution", "not_initialized", "omitido: esquema no inicializado",
               "conciencia setup --local")

    from app.modules.leadhunter.embeddings import embeddings_enabled, embedding_model
    optional = {"embeddings": {"state": "ready" if embeddings_enabled() else "disabled",
                               "reason": embedding_model()}}

    if not py_ok or db is None:
        state, overall = "BLOCKED", "BLOCKED"
    elif not schema_ready:
        state, overall = "NOT_INITIALIZED", "NOT_INITIALIZED"
    else:
        overall = execution.get("overall") or "UNKNOWN"
        if execution.get("ready") and overall == "READY":
            state = "READY"
        else:
            state = "DEGRADED"

    next_steps = []
    for c in checks:
        if c.get("action") and c["action"] not in next_steps:
            next_steps.append(c["action"])

    report = {
        "overall": overall,
        "state": state,
        "checks": checks,
        "core": [{"name": c["name"], "state": c["state"], "reason": c["detail"]} for c in checks],
        "execution": execution,
        "workspace_semantic": semantic,
        "optional": optional,
        "next_steps": next_steps,
    }

    if json_out:
        _json(report)
        if db:
            db.close()
        return

    console.print("[bold cyan]Conciencia Platform[/bold cyan]")
    table = Table(title="Conciencia doctor \u00b7 Core")
    table.add_column("Check", style="cyan")
    table.add_column("Estado")
    table.add_column("Detalle")
    for c in checks:
        table.add_row(c["name"], c["state"], c["detail"])
    console.print(table)

    if execution.get("runtimes"):
        runtime_table = Table(title="Mission execution")
        for column in ("Runtime", "Estado", "Detectado", "Habilitado", "Adapter", "Ejecuta", "Raz\u00f3n"):
            runtime_table.add_column(column, style="cyan" if column == "Runtime" else None)
        for runtime in execution["runtimes"]:
            adapter = runtime.get("adapter_available")
            adapter_text = "n/a" if adapter is None else ("si" if adapter else "NO")
            runtime_table.add_row(
                runtime["name"],
                runtime["state"],
                str(runtime.get("detected", "-")),
                str(runtime["enabled"]),
                adapter_text,
                "si" if runtime.get("execution_supported") else "NO",
                runtime["reason"],
            )
        console.print(runtime_table)

    if schema_ready:
        semantic_table = Table(title="Workspace semantic")
        semantic_table.add_column("Key", style="cyan")
        semantic_table.add_column("Value")
        for key in ("state", "backend", "model", "indexed", "reason"):
            semantic_table.add_row(key, str(semantic.get(key) or "-"))
        console.print(semantic_table)

    console.print(f"\nOverall: [bold]{overall}[/bold]  (state: {state})")
    if next_steps:
        console.print("Next step:")
        for step in next_steps:
            console.print(f"  {step}")
    if db:
        db.close()
    if overall in {"BLOCKED", "BLOCKED FOR MISSION EXECUTION", "NOT_INITIALIZED"}:
        raise typer.Exit(1)


@app.command("setup")
def setup_cmd(
    local: bool = typer.Option(False, "--local", help="Workspace local con SQLite (sin Docker, sin API keys, sin servidores)"),
    db_url: Optional[str] = typer.Option(None, "--db", help="DATABASE_URL o ruta de archivo SQLite explicita"),
    no_simulated: bool = typer.Option(False, "--no-simulated", help="No configurar el provider simulado"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Inicializa (idempotente) el workspace: esquema, agentes built-in y runtime simulado.

    Reejecutable sin duplicar registros ni borrar datos. No inicia FastAPI,
    schedulers, workers ni integraciones externas.
    """
    from app.db_bootstrap import bootstrap_database
    from app.paths import write_home_config, local_database_url

    explicit = None
    source_hint = None
    if db_url:
        explicit = db_url if "://" in db_url else "sqlite:///" + db_url
        source_hint = "explicit"
    elif local:
        explicit = local_database_url()
        source_hint = "local"

    report = bootstrap_database(
        explicit,
        seed_agents=True,
        simulated_runtime=not no_simulated,
        create_local_admin=True,
    )
    if source_hint:
        report["source"] = source_hint

    if report.get("ok") and (local or (explicit or "").startswith("sqlite")):
        try:
            write_home_config({"mode": "local", "local_db": report["url"]})
        except OSError:
            report.setdefault("warnings", []).append("no se pudo escribir $CONCIENCIA_HOME/config.json")

    if json_out:
        public = dict(report)
        admin = public.get("created_admin") or {}
        if admin.get("password"):
            admin = {k: v for k, v in admin.items() if k != "password"}
            admin["password"] = "<generated-once>"
            public["created_admin"] = admin
        _json(public)
        if not report.get("ok"):
            raise typer.Exit(2)
        return

    console.print("[bold cyan]Conciencia setup[/bold cyan]")
    if not report.get("ok"):
        console.print(f"[red]No se pudo inicializar la base de datos[/red]")
        if report.get("error"):
            console.print(f"  {report['error']}")
        for w in report.get("warnings", []):
            console.print(f"  warning: {w}")
        console.print("Next step: revisa DATABASE_URL (o usa: conciencia setup --local)")
        raise typer.Exit(2)

    if report.get("db_path"):
        console.print(f"[OK] Database   {report['db_path']}")
    else:
        console.print(f"[OK] Database   {report['url']}")
    for step in report.get("steps", []):
        if step.get("name") == "schema":
            created = step.get("created_tables") or []
            console.print(f"[OK] Schema     {step.get('table_count')} tablas ({len(created)} creadas en esta ejecucion)")
        elif step.get("name") == "agents":
            console.print(f"[OK] Agents     {step.get('created') and len(step['created']) or 0} creados, "
                          f"{step.get('updated') and len(step['updated']) or 0} actualizados")
        elif step.get("name") == "simulated_runtime":
            changed = step.get("changed") or []
            console.print("[OK] Runtime    provider simulado" + (f" ({', '.join(changed)})" if changed else " (ya configurado)"))
    admin = report.get("created_admin") or {}
    if admin.get("created"):
        console.print(f"[OK] Local admin usuario '{admin.get('username')}' (rol {admin.get('role')})")
        if admin.get("password"):
            console.print(f"     password local (se muestra una sola vez): {admin['password']}")
    console.print("Next step:")
    console.print("  conciencia doctor")
    console.print("  conciencia demo")


@app.command("demo")
def demo_cmd(
    actor: Optional[str] = typer.Option(None, "--actor", help="Usuario aprobador (default: CONCIENCIA_ACTOR, config o 'admin')"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Primera mision simulada end-to-end: crear, planear, ejecutar, aprobar, inspeccionar.

    Determinista, sin llamadas externas y con costo $0 (provider simulado).
    Los controles de gobernanza (aprobacion humana, budget, auditoria) se
    ejecutan igual que en una mision real.
    """
    from app.db_bootstrap import schema_status, STATE_READY
    from app.paths import home_config
    from app.services import approval_service, mission_service
    from app.models.workflow import WorkflowRun
    from app.models.signal import Signal, Evidence
    from app.models.audit import AuditEvent

    db = _make_session()
    try:
        schema = schema_status(db)
        if schema["state"] != STATE_READY:
            if json_out:
                _json({"ok": False, "state": schema["state"], "reason": schema["reason"],
                       "next_step": schema.get("action")})
                raise typer.Exit(1)
            console.print(f"[yellow]Base de datos no inicializada: {schema['reason']}[/yellow]")
            console.print("Next step: [bold]conciencia setup --local[/bold]")
            raise typer.Exit(1)

        actor_name = actor or os.getenv("CONCIENCIA_ACTOR") or str(home_config().get("local_actor") or "admin")
        try:
            actor_obj = approval_service.actor_from_username(db, actor_name)
        except approval_service.AuthorizationError as e:
            console.print(f"Error: {e}", style="red")
            console.print("Next step: conciencia setup --local  (crea el usuario local 'admin') o pasa --actor <usuario>", style="yellow")
            raise typer.Exit(1)

        audit_before = db.query(AuditEvent).count()

        mission = mission_service.create_mission(
            db,
            name="Demo: simulated research mission",
            objective="Mision simulada determinista de investigacion (sin llamadas externas, costo $0)",
            type="research",
            runtime="generic",
        )
        mission = mission_service.plan_mission(db, mission)
        run = mission_service.run_mission(db, mission)
        db.refresh(run)

        approvals = 0
        while approvals < 10:
            wf_run = (db.query(WorkflowRun).filter(WorkflowRun.id == run.workflow_run_id).first()
                      if run.workflow_run_id else None)
            pending = [x for x in ((wf_run.step_results if wf_run else None) or [])
                       if x.get("status") == "waiting_approval"]
            if not pending:
                break
            gate = pending[0]
            approval_service.approve_gate(
                db, str(run.workflow_run_id), int(gate.get("step_index", 0)),
                approved=True, actor=actor_obj,
            )
            approvals += 1
            db.refresh(run)

        db.refresh(mission)
        db.refresh(run)
        wf_run = (db.query(WorkflowRun).filter(WorkflowRun.id == run.workflow_run_id).first()
                  if run.workflow_run_id else None)
        step_summary = [
            {"step_index": x.get("step_index"), "name": x.get("step_name") or x.get("name"),
             "status": x.get("status"), "runtime": x.get("runtime"), "simulated": x.get("simulated")}
            for x in ((wf_run.step_results if wf_run else None) or [])
        ]
        signals = db.query(Signal).filter(Signal.mission_id == mission.id).count()
        evidence = (db.query(Evidence).join(Signal, Evidence.signal_id == Signal.id)
                    .filter(Signal.mission_id == mission.id).count())
        audit_delta = db.query(AuditEvent).count() - audit_before
        cost = run.cost_usd or {}
        simulated_steps = sum(1 for x in step_summary if x.get("simulated"))

        # P0 #9: a completed mission must persist a verifiable deliverable, not an empty outcome.
        deliverable_row = None
        if run.status == "completed":
            import hashlib as _hashlib
            from app.models.deliverable import Deliverable, DeliverableStatus, DeliverableType

            outcome = {
                "summary": f"Simulated mission completed: {len(step_summary)} steps, {simulated_steps} simulated, 0 external calls",
                "steps": step_summary,
                "cost_usd": cost,
                "simulated": True,
                "verified": "simulated runtime (deterministic, self-reported)",
            }
            digest = _hashlib.sha256(json.dumps(outcome, sort_keys=True, default=str).encode()).hexdigest()
            outcome["digest"] = "sha256:" + digest
            mission.outcome = outcome
            deliverable = Deliverable(
                project_id=mission.project_id,
                title=f"Demo report - {mission.name}"[:255],
                description=f"Simulated mission deliverable (sha256:{digest})",
                type=DeliverableType.REPORT,
                status=DeliverableStatus.FINAL,
                url=f"mission://{mission.id}",
                external_id=digest[:16],
                author_type="system",
            )
            db.add(deliverable)
            db.flush()
            ids = list(mission.evidence_ids or [])
            if str(deliverable.id) not in ids:
                ids.append(str(deliverable.id))
            mission.evidence_ids = ids
            db.commit()
            db.refresh(mission)
            deliverable_row = {"id": str(deliverable.id), "title": deliverable.title,
                               "digest": "sha256:" + digest, "external_id": digest[:16]}

        summary = {
            "ok": run.status == "completed",
            "mission": {"id": str(mission.id), "ref": _mission_ref(mission), "name": mission.name,
                        "status": mission.status, "workflow_id": mission.workflow_id},
            "run": {"id": str(run.id), "status": run.status},
            "approvals_processed": approvals,
            "actor": actor_name,
            "steps": step_summary,
            "simulated_steps": simulated_steps,
            "cost_usd": cost,
            "cost_note": "simulated: $0 total, provider=simulated, no external calls",
            "signals": signals,
            "evidence": evidence,
            "audit_events": audit_delta,
            "deliverable": deliverable_row,
        }

        if json_out:
            _json(summary)
            if not summary["ok"]:
                raise typer.Exit(1)
            return

        console.print("[bold cyan]Conciencia demo \u2014 simulated first mission[/bold cyan]")
        console.print(f"[1/7] setup check      READY (local workspace)")
        console.print(f"[2/7] mission created  {_mission_ref(mission)} \u00b7 {mission.name}")
        console.print(f"[3/7] mission planned  workflow {mission.workflow_id}")
        console.print(f"[4/7] mission run      status={run.status}")
        console.print(f"[5/7] approvals        {approvals} gate(s) approved by '{actor_name}'")
        for st in step_summary:
            console.print(f"      - step {st.get('step_index')}: {st.get('name')} [{st.get('status')}]"
                          + (" (simulated)" if st.get("simulated") else ""))
        console.print(f"[6/7] cost (simulated) ${float(cost.get('total', 0) or 0):.2f} \u00b7 $0 real")
        console.print(f"[7/7] trace            signals={signals} evidence={evidence} audit_events={audit_delta}")
        console.print(f"\nMission status: [bold]{mission.status}[/bold] \u00b7 run {run.status}")
        console.print("Next step:")
        console.print(f"  conciencia mission inspect {_mission_ref(mission)}")
        if not summary["ok"]:
            raise typer.Exit(1)
    finally:
        db.close()


@app.command("tool")
def tool_list(json_out: bool = typer.Option(False, "--json")):
    """Lista tools/servidores MCP registrados."""
    db = _make_session()
    try:
        from app.models.setting import Setting
        from app.routers.mcp import MCP_SETTINGS_KEY, BUILTIN_EMAIL_SERVER
        from app.services.capability_readiness import tool_readiness
        row = db.query(Setting).filter(Setting.key == MCP_SETTINGS_KEY).first()
        servers = []
        if row and row.value:
            try:
                servers = json.loads(row.value)
            except Exception:
                servers = []
        if not any(s.get("name") == "email" for s in servers):
            servers.append(BUILTIN_EMAIL_SERVER)
        rows = [tool_readiness(server) for server in servers]
        if json_out:
            _json(rows)
            return
        table = Table(title="Tools / MCP servers")
        for col in ("Nombre", "Detectado", "Configurado", "Habilitado", "Estado", "Razón"):
            table.add_column(col, style="cyan")
        for row in rows:
            table.add_row(
                row["name"],
                str(row["detected"]),
                str(row["configured"]),
                str(row["enabled"]),
                row["state"],
                row["reason"],
            )
        console.print(table)
    finally:
        db.close()


@runtime_app.callback(invoke_without_command=True)
def runtime_root(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Alias legible para `conciencia runtime list`."""
    if ctx.invoked_subcommand is None:
        runtime_list(json_out=json_out)


@runtime_app.command("list")
def runtime_list(json_out: bool = typer.Option(False, "--json")):
    """Lista runtimes registrados + salud de cada binario."""
    db = _make_session()
    try:
        from app.core.agent_runtime import get_runtime_configs
        from app.services.capability_readiness import runtime_readiness

        rows = [runtime_readiness(db, cfg.name, config=cfg) for cfg in get_runtime_configs(db)]
        if json_out:
            _json(rows)
            return
        table = Table(title="Runtimes")
        for col in ("Nombre", "Tipo", "Detectado", "Habilitado", "Estado", "Adapter", "Ejecuta", "Razón"):
            table.add_column(col, style="cyan")
        for row in rows:
            adapter = row.get("adapter_available")
            adapter_text = "n/a" if adapter is None else ("sí" if adapter else "NO")
            table.add_row(
                row["name"],
                row["type"],
                str(row.get("detected", "-")),
                str(row["enabled"]),
                row["state"],
                adapter_text,
                "sí" if row.get("execution_supported") else "NO",
                row["reason"],
            )
        console.print(table)
    finally:
        db.close()


@runtime_app.command("inspect")
@app.command("runtime-inspect", hidden=True)
def runtime_inspect_cmd(
    runtime_name: str = typer.Argument(..., help="Nombre del runtime: generic|claude_code|codex|opencode|openclaw"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Detalle de un runtime: capabilities, binario, versión, salud y política (§14)."""
    db = _make_session()
    try:
        from app.core.agent_runtime import get_runtime_configs
        from app.services.capability_readiness import runtime_readiness

        cfg = next((c for c in get_runtime_configs(db) if c.name == runtime_name), None)
        if not cfg:
            console.print(f"Runtime no encontrado: {runtime_name}. Disponibles: "
                          + ", ".join(c.name for c in get_runtime_configs(db)), style="red")
            raise typer.Exit(1)
        row = runtime_readiness(db, cfg.name, config=cfg)
        if json_out:
            _json(row)
            return
        table = Table(title=f"Runtime: {cfg.name}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for k, v in row.items():
            if k not in ("meta",):
                table.add_row(k, str(v))
        console.print(table)
    finally:
        db.close()


@runtime_app.command("doctor")
@app.command("runtime-doctor", hidden=True)
def runtime_doctor_cmd(json_out: bool = typer.Option(False, "--json")):
    """Descubre runtimes instalados (PATH, PowerShell, Git Bash, WSL) y su salud (§15)."""
    db = _make_session()
    try:
        from app.core.agent_runtime import get_runtime_configs
        from app.services.capability_readiness import runtime_readiness

        rows = [runtime_readiness(db, cfg.name, config=cfg) for cfg in get_runtime_configs(db)]
        if json_out:
            _json(rows)
            return
        table = Table(title="Runtime discovery")
        for col in ("Runtime", "Detectado", "Estado", "Razón"):
            table.add_column(col, style="cyan")
        ready = 0
        for row in rows:
            mark = "✓" if row.get("detected") else "○"
            state = row["state"]
            if row.get("ready"):
                ready += 1
            table.add_row(f"{mark} {row['name']}", str(row.get("detected", "-")), state, row.get("reason", ""))
        console.print(table)
        console.print(f"\n{ready}/{len(rows)} runtimes listos")
        console.print("\nHabilitá uno con: conciencia onboard  (o Settings → Agents → Runtimes)")
    finally:
        db.close()


@app.command("onboard")
def onboard_cmd(
    yes: bool = typer.Option(False, "--yes", "-y", help="Habilitar runtimes detectados sin otra confirmación"),
    json_out: bool = typer.Option(False, "--json", help="Sólo mostrar detección; no modifica configuración"),
):
    """Detect and optionally enable external AI runtimes with explicit consent."""
    from app.core.agent_runtime import TYPE_CLI, get_runtime_configs, save_runtime_configs
    from app.services.capability_readiness import runtime_readiness

    db = _make_session()
    try:
        configs = get_runtime_configs(db)
        rows = [
            runtime_readiness(db, cfg.name, config=cfg)
            for cfg in configs
            if cfg.type == TYPE_CLI
        ]
        candidates = [row for row in rows if row["detected"] and not row["enabled"]]
        if json_out:
            _json({"runtimes": rows, "configurable": [row["name"] for row in candidates]})
            return
        table = Table(title="Detected AI runtimes")
        for column in ("Runtime", "Detectado", "Habilitado", "Estado"):
            table.add_column(column, style="cyan" if column == "Runtime" else None)
        for row in rows:
            table.add_row(row["name"], str(row["detected"]), str(row["enabled"]), row["state"])
        console.print(table)
        if not candidates:
            console.print("No hay runtimes detectados pendientes de configuración.")
            return
        names = ", ".join(row["name"] for row in candidates)
        console.print(f"\n{len(candidates)} runtime(s) detectados y deshabilitados: {names}")
        if not yes and not typer.confirm("¿Habilitarlos en Conciencia?", default=False):
            console.print("Sin cambios.", style="yellow")
            return
        candidate_names = {row["name"] for row in candidates}
        payload = [
            {**cfg.to_dict(), "enabled": True if cfg.name in candidate_names else cfg.enabled}
            for cfg in configs
        ]
        save_runtime_configs(db, payload)
        console.print(f"Habilitados: {names}", style="green")
        console.print("Ejecutá `conciencia doctor` para verificar readiness.")
    finally:
        db.close()


@agent_app.command("inspect")
def agent_inspect(
    agent_id: str = typer.Argument(..., help="ID o rol del agente (dev, ops, research…)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de un agente (SOUL, capabilities, runtime, permisos)."""
    import uuid as _uuid

    db = _make_session()
    try:
        from app.models.agent import Agent
        from app.services.agent_soul import load_agent_persona, AGENTS_DIR

        agent = None
        try:
            agent = db.query(Agent).filter(Agent.id == _uuid.UUID(str(agent_id))).first()
        except Exception:
            agent = None
        if not agent:
            agent = db.query(Agent).filter(Agent.role == agent_id.lower()).first()
        if not agent:
            from sqlalchemy import func

            agent = db.query(Agent).filter(func.lower(Agent.name) == agent_id.lower()).first()
        if not agent:
            console.print(f"Agente no encontrado: {agent_id}", style="red")
            raise typer.Exit(1)

        role = agent.role.value if hasattr(agent.role, "value") else str(agent.role)
        persona = load_agent_persona(role) or ""
        d = {
            "id": str(agent.id),
            "name": agent.name,
            "emoji": agent.emoji,
            "role": role,
            "runtime": agent.runtime.value if hasattr(agent.runtime, "value") else agent.runtime,
            "provider": agent.provider.value if hasattr(agent.provider, "value") else agent.provider,
            "model": agent.model,
            "status": agent.status.value if hasattr(agent.status, "value") else agent.status,
            "capabilities": agent.capabilities or [],
            "config": {"permissions": (agent.config or {}).get("permissions")},
            "soul": persona[:2000],
            **_agent_health(db, agent),
        }
        if json_out:
            _json(d)
            return
        table = Table(title=f"{agent.emoji or ''} {agent.name} ({role})")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for k in ("id", "runtime", "provider", "model", "status", "health_status", "availability", "runtime_ready"):
            table.add_row(k, str(d[k]))
        table.add_row("health_reason", d["health_reason"])
        table.add_row("runtime_reason", d["runtime_reason"])
        table.add_row("capabilities", ", ".join(d["capabilities"]))
        if d.get("config", {}).get("permissions"):
            perm = d["config"]["permissions"]
            table.add_row("permissions", f"allow={perm.get('allow')} deny={perm.get('deny')}")
        console.print(table)
        if persona:
            console.print("\n[cyan]SOUL.md (primeros 600 chars):[/cyan]")
            console.print(persona[:600])
    finally:
        db.close()


@agent_app.command("run")
def agent_run(
    agent_id: str = typer.Argument(..., help="ID o rol del agente (dev, ops, research…)"),
    task: str = typer.Argument(..., help="Tarea a ejecutar"),
    runtime: Optional[str] = typer.Option(None, "--runtime", help="Override de runtime (codex, openclaw…)"),
    idempotency_key: Optional[str] = typer.Option(None, "--idempotency-key", help="Idempotency-Key de la reserva de presupuesto"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Ejecuta el agente con una tarea (adapter de su runtime)."""
    import uuid as _uuid
    from datetime import datetime as _dt

    db = _make_session()
    try:
        from app.models.agent import Agent
        from app.models.execution import AgentExecution, ExecutionStatus
        from app.adapters.registry import get_adapter
        from app.adapters.base import AgentIdentity
        from app.services.agent_soul import load_agent_persona

        agent = None
        try:
            agent = db.query(Agent).filter(Agent.id == _uuid.UUID(str(agent_id))).first()
        except Exception:
            agent = None
        if not agent:
            agent = db.query(Agent).filter(Agent.role == agent_id.lower()).first()
        if not agent:
            from sqlalchemy import func

            agent = db.query(Agent).filter(func.lower(Agent.name) == agent_id.lower()).first()
        if not agent:
            console.print(f"Agente no encontrado: {agent_id}", style="red")
            raise typer.Exit(1)

        runtime_name = (getattr(agent, "runtime", None) or "generic")
        runtime_name = runtime_name.value if hasattr(runtime_name, "value") else runtime_name
        if runtime:
            runtime_name = runtime.lower()

        provider_name = getattr(agent, "provider", None)
        provider_name = provider_name.value if hasattr(provider_name, "value") else (provider_name or "deepseek")
        role = agent.role.value if hasattr(agent.role, "value") else str(agent.role)
        system_prompt = load_agent_persona(role) or agent.system_prompt or agent.personality or ""

        identity = AgentIdentity(
            agent_id=str(agent.id), name=agent.name, role=role,
            runtime=runtime_name, provider=provider_name, model=agent.model,
            system_prompt=system_prompt, capabilities=agent.capabilities or [],
            config=agent.config or {},
        )

        # G2: unified governed dispatch — reserve budget before execution.
        from app.services import budget_service
        estimate = float(getattr(agent, "cost_per_execution", 0) or 0)
        try:
            reservation = budget_service.authorize_dispatch(
                db, estimate_usd=estimate, operation="agent_run",
                scope_key=f"agent:{agent.id}", idempotency_key=idempotency_key,
                meta={"agent_id": str(agent.id), "runtime": runtime_name, "provider": provider_name},
            )
        except budget_service.BudgetDenied as e:
            console.print(f"Error: budget_denied: {e}", style="red")
            raise typer.Exit(1)

        execution = AgentExecution(agent_id=agent.id, status=ExecutionStatus.RUNNING, started_at=_dt.utcnow())
        db.add(execution)
        db.commit()
        db.refresh(execution)

        try:
            if runtime_name == "generic" or runtime_name == getattr(agent, "runtime", None):
                adapter = get_adapter(runtime_name)
                if not adapter:
                    console.print(f"Runtime '{runtime_name}' sin adapter", style="red")
                    budget_service.release(db, reservation["id"], note="runtime adapter missing")
                    raise typer.Exit(1)
                result = adapter.dispatch_task(identity, task, None)
            else:
                from app.core.agent_runtime import run_in_runtime
                from app.adapters.base import DispatchResult
                cli = run_in_runtime(db, runtime_name, task, None)
                result = DispatchResult(ok=cli.ok, status=cli.status, output=cli.output, error=cli.error, runtime=cli.runtime)
        except typer.Exit:
            raise
        except Exception as e:
            try:
                if budget_service.is_ambiguous_error(e):
                    budget_service.mark_uncertain(db, reservation["id"], reason=str(e)[:200])
                else:
                    budget_service.release(db, reservation["id"], note=f"agent run exception: {str(e)[:180]}")
            except Exception:  # noqa: BLE001
                pass
            console.print(f"❌ {agent.name} error: {e}", style="red")
            raise typer.Exit(1)

        if not result.ok or result.status == "failed":
            execution.status = ExecutionStatus.FAILED
            execution.error_message = result.error
            execution.completed_at = _dt.utcnow()
            db.commit()
            try:
                if budget_service.is_ambiguous_error(result.error or ""):
                    budget_service.mark_uncertain(db, reservation["id"], reason=(result.error or "")[:200])
                else:
                    budget_service.release(db, reservation["id"], note=(result.error or "agent run failed")[:200])
            except Exception:  # noqa: BLE001
                pass
            console.print(f"❌ {agent.name} falló: {result.error}", style="red")
            raise typer.Exit(1)

        execution.status = ExecutionStatus.COMPLETED
        execution.output = result.output
        execution.completed_at = _dt.utcnow()
        db.commit()

        actual = 0.0
        try:
            if getattr(result, "usage", None):
                actual = float((result.usage or {}).get("cost_estimate_usd") or 0.0)
        except (TypeError, ValueError):
            actual = 0.0
        try:
            budget_service.settle(db, reservation["id"], actual,
                                  attribution={"agent_id": str(agent.id), "runtime": runtime_name})
        except Exception:  # noqa: BLE001
            pass

        if json_out:
            _json({"agent": agent.name, "status": "completed", "output": result.output, "execution_id": str(execution.id)})
            return
        console.print(f"✅ {agent.name} · runtime={result.runtime} · model={result.model or '-'}")
        console.print("---")
        console.print((result.output or "(sin output)")[:2000])
    finally:
        db.close()


@app.command("model")
def model_list(json_out: bool = typer.Option(False, "--json")):
    """Lista providers/modelos configurados del LLM Harness."""
    db = _make_session()
    try:
        from app.models.agent import Agent
        from app.services.capability_readiness import provider_readiness

        agents = db.query(Agent).order_by(Agent.name).all()
        seen = set()
        for a in agents:
            prov = getattr(a, "provider", None)
            prov_name = prov.value if hasattr(prov, "value") else (prov or "?")
            model = getattr(a, "model", None) or "default"
            seen.add((prov_name, model))
        active = provider_readiness()
        seen.add((active["provider"], active["model"]))
        rows = [provider_readiness(provider=provider, model=model) for provider, model in sorted(seen)]
        if json_out:
            _json(rows)
            return
        table = Table(title="Models / providers")
        for col in ("Provider", "Model", "Registrado", "Configurado", "Credenciales", "Estado"):
            table.add_column(col, style="cyan")
        for row in rows:
            table.add_row(
                row["provider"],
                row["model"],
                str(row["registered"]),
                str(row["configured"]),
                row["credentials"],
                row["state"],
            )
        console.print(table)
    finally:
        db.close()


@workflow_app.callback()
def workflow_root(
    ctx: typer.Context,
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Keep `conciencia workflow` as a legacy alias for workflow list."""
    if ctx.invoked_subcommand is None:
        workflow_list(json_out=json_out)


@workflow_app.command("list")
def workflow_list(json_out: bool = typer.Option(False, "--json")):
    """Lista workflows (declarativos, con estado)."""
    db = _make_session()
    try:
        from app.models.workflow import Workflow
        workflows = db.query(Workflow).order_by(Workflow.created_at.desc()).limit(50).all()
        if json_out:
            _json([w.to_dict() for w in workflows])
            return
        if not workflows:
            console.print("Sin workflows.", style="yellow")
            return
        table = Table(title=f"Workflows ({len(workflows)})")
        for col in ("ID", "Nombre", "Status", "Steps", "Misión"):
            table.add_column(col, style="cyan")
        for w in workflows:
            table.add_row(w.id[:12], w.name, w.status, str(len(w.definition or [])), w.project_id or "-")
        console.print(table)
    finally:
        db.close()


@workflow_app.command("inspect")
@app.command("workflow-inspect", hidden=True)
def workflow_inspect(workflow_id: str = typer.Argument(...)):
    """Muestra la definición de steps de un workflow."""
    db = _make_session()
    try:
        from app.models.workflow import Workflow
        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            console.print(f"Workflow no encontrado: {workflow_id}", style="red")
            raise typer.Exit(1)
        console.print(f"[cyan]{wf.name}[/cyan] · status={wf.status}")
        for i, step in enumerate(wf.definition or []):
            gate = "🔒 aprobación" if step.get("approval") else ""
            caps = ",".join(step.get("capabilities") or []) or "—"
            console.print(f"  {i}: [bold]{step.get('name', f'step_{i}')}[/bold] caps={caps} timeout={step.get('timeout', 0)}s retry={step.get('retry', 0)} {gate}")
    finally:
        db.close()


@workflow_app.command("run")
@app.command("workflow-run", hidden=True)
def workflow_run_cmd(
    workflow_id: str = typer.Argument(...),
    json_out: bool = typer.Option(False, "--json"),
    idempotency_key: Optional[str] = typer.Option(None, "--idempotency-key", help="Idempotency-Key de la reserva de presupuesto"),
):
    """Ejecuta un workflow directamente (workflow_engine)."""
    db = _make_session()
    try:
        from app.models.workflow import Workflow
        from app.services import budget_service, workflow_engine
        wf = db.query(Workflow).filter(Workflow.id == workflow_id).first()
        if not wf:
            console.print(f"Workflow no encontrado: {workflow_id}", style="red")
            raise typer.Exit(1)
        # G2: unified governed dispatch — reserve budget before execution.
        try:
            reservation = budget_service.authorize_dispatch(
                db, estimate_usd=budget_service.estimate_workflow_usd(wf),
                operation="workflow_run", scope_key=f"workflow:{wf.id}",
                idempotency_key=idempotency_key, meta={"workflow_id": wf.id},
            )
        except budget_service.BudgetDenied as e:
            console.print(f"Error: budget_denied: {e}", style="red")
            raise typer.Exit(1)
        try:
            run = workflow_engine.execute_workflow(db, wf.id)
        except Exception as e:  # noqa: BLE001
            try:
                if budget_service.is_ambiguous_error(e):
                    budget_service.mark_uncertain(db, reservation["id"], reason=str(e)[:200])
                else:
                    budget_service.release(db, reservation["id"], note="workflow run failed")
            except Exception:  # noqa: BLE001
                pass
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        actual = round(sum(float(s.get("cost") or 0) for s in (run.step_results or [])), 6)
        try:
            budget_service.settle(
                db, reservation["id"], actual,
                attribution={"workflow_id": wf.id, "workflow_run_id": run.id},
            )
        except Exception:  # noqa: BLE001
            pass
        if json_out:
            _json(run.to_dict())
            return
        console.print(f"🏃 Workflow {wf.name} · run={run.id[:12]} · status={run.status}")
        for step in (run.step_results or []):
            icon = "✅" if step.get("status") == "completed" else ("🔒" if step.get("status") == "waiting_approval" else "❌")
            console.print(f"  {icon} {step.get('step_name')} · {step.get('status')} · cost={step.get('cost', 0)}")
    finally:
        db.close()


@run_app.command("watch")
@app.command("run-watch", hidden=True)
def run_watch(
    run_id: str = typer.Argument(..., help="ID del MissionRun (UUID o corto R-xxxx)"),
    interval: float = typer.Option(2.0, "--interval", help="Segundos entre polls"),
    max_waits: int = typer.Option(30, "--max-waits", help="Máximo de polls antes de salir"),
):
    """Observa un run de misión en vivo (logs + estado + costo)."""
    db = _make_session()
    try:
        rid = _resolve_uuid(db, run_id, "run")
        r = db.query(MissionRun).filter(MissionRun.id == uuid.UUID(rid)).first()
        if not r:
            console.print(f"Run no encontrado: {run_id}. Probá: conciencia run list", style="red")
            raise typer.Exit(1)
        mission = db.query(Mission).filter(Mission.id == r.mission_id).first()
        _watch_mission_run(db, r, mission, interval=interval, max_waits=max_waits)
    finally:
        db.close()


@mission_app.command("watch")
def mission_watch(
    mission_id: Optional[str] = typer.Argument(None, help="ID de la misión (UUID o M-xxxx); vacío usa la única activa"),
    interval: float = typer.Option(2.0, "--interval", help="Segundos entre polls"),
    max_waits: int = typer.Option(30, "--max-waits", help="Máximo de polls antes de salir"),
):
    """Observa en vivo el último run de una misión (§21)."""
    db = _make_session()
    try:
        if not mission_id:
            mission, hint = _active_mission_or_pick(db)
            if mission is None:
                console.print(hint, style="yellow")
                raise typer.Exit(1)
        else:
            mid = _resolve_uuid(db, mission_id, "mission")
            mission = db.query(Mission).filter(Mission.id == uuid.UUID(mid)).first()
        if not mission:
            console.print(f"Misión no encontrada. Probá: conciencia mission list", style="red")
            raise typer.Exit(1)
        run = (db.query(MissionRun).filter(MissionRun.mission_id == mission.id)
               .order_by(MissionRun.started_at.desc()).first())
        if not run:
            console.print(f"La misión {_short_id('mission', str(mission.id))} aún no tiene runs. "
                          f"Ejecutala: conciencia mission run {_short_id('mission', str(mission.id))}", style="yellow")
            raise typer.Exit(1)
        _watch_mission_run(db, run, mission, interval=interval, max_waits=max_waits)
    finally:
        db.close()


def _watch_mission_run(db, r, mission, interval: float, max_waits: int) -> None:
    """Loop de observación en vivo compartido (run watch / mission watch)."""
    import time as _time

    from rich.live import Live
    from rich.panel import Panel

    def render() -> Panel:
        db.expire_all()
        rr = db.query(MissionRun).filter(MissionRun.id == r.id).first()
        lines = [
            f"Misión: {mission.name if mission else '?'} ({rr.mission_id})",
            f"Status: [bold]{rr.status}[/bold] · Run: {rr.id}",
            f"Costo: ${rr.cost_usd.get('total', 0)}"
            + f" · Tokens: {rr.tokens.get('total', 0)}"
            + f" (prompt {rr.tokens.get('prompt', 0)} + completion {rr.tokens.get('completion', 0)})",
            f"Iniciado: {rr.started_at} · Completado: {rr.completed_at or '—'}",
        ]
        if rr.error:
            lines.append(f"Error: {rr.error}")
        logs = rr.logs or []
        if logs:
            lines.append("")
            lines.append("Timeline (últimos):")
            for lg in logs[-8:]:
                lines.append(f"  {lg.get('ts', '')[:23]} {lg.get('message', '')}")
        return Panel("\n".join(lines), title=f"MISSION RUN {str(rr.id)[:8]}")

    with Live(render(), refresh_per_second=2, console=console) as live:
        for _ in range(max_waits):
            live.update(render())
            db.expire_all()
            rr = db.query(MissionRun).filter(MissionRun.id == r.id).first()
            if rr.status in ("completed", "failed", "cancelled"):
                live.update(render())
                break
            _time.sleep(interval)


# ---------------------------------------------------------------------------
# Fase F — Teams: agrupar agentes especializados (master prompt §F)
# ---------------------------------------------------------------------------

@team_app.command("create")
def team_create(
    name: str = typer.Argument(..., help="Nombre del team"),
    purpose: Optional[str] = typer.Option(None, "--purpose", help="Para qué se usa"),
    description: Optional[str] = typer.Option(None, "--description", "-d"),
    emoji: str = typer.Option("👥", "--emoji"),
    members: Optional[str] = typer.Option(None, "--members", help="IDs de agentes separados por coma"),
    runtime: str = typer.Option("generic", "--runtime", help="Runtime default: generic|claude_code|codex|opencode|openclaw|mcp"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un team de agentes."""
    from app.services import team_service

    db = _make_session()
    try:
        t = team_service.create_team(
            db,
            name=name,
            purpose=purpose,
            description=description,
            emoji=emoji,
            member_ids=[m.strip() for m in members.split(",") if m.strip()] if members else None,
            default_runtime=runtime,
        )
        if json_out:
            _json(t.to_dict())
        else:
            console.print(f"✅ Team creado: {t.emoji} [cyan]{t.name}[/cyan] ({t.id})")
            console.print(f"   Miembros: {len(t.member_ids or [])} · Runtime default: {t.default_runtime}")
            console.print(f"   Siguiente: conciencia team members-add {t.id} <agent_id>")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@team_app.command("list")
def team_list(
    status: Optional[str] = typer.Option(None, "--status", help="active|paused|archived"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista teams."""
    from app.services import team_service

    db = _make_session()
    try:
        teams = team_service.list_teams(db, status=status)
        if json_out:
            _json([t.to_dict() for t in teams])
            return
        if not teams:
            console.print("Sin teams. Creá uno con: conciencia team create", style="yellow")
            return
        table = Table(title=f"Teams ({len(teams)})")
        for col in ("ID", "Nombre", "Propósito", "Status", "Miembros", "Runtime"):
            table.add_column(col, style="cyan" if col == "Nombre" else None)
        for t in teams:
            table.add_row(str(t.id)[:8], f"{t.emoji or '👥'} {t.name}", t.purpose or "-", t.status, str(len(t.member_ids or [])), t.default_runtime)
        console.print(table)
    finally:
        db.close()


@team_app.command("inspect")
def team_inspect(
    team_id: str = typer.Argument(..., help="ID del team"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de un team + miembros."""
    from app.services import team_service

    db = _make_session()
    try:
        t = team_service.get_team(db, team_id)
        if not t:
            console.print(f"Team no encontrado: {team_id}", style="red")
            raise typer.Exit(1)
        if json_out:
            out = t.to_dict()
            out["members"] = [
                {"id": str(a.id), "name": a.name, "role": a.role.value if hasattr(a.role, "value") else str(a.role),
                 "runtime": a.runtime.value if hasattr(a.runtime, "value") else str(a.runtime),
                 "capabilities": a.capabilities or []}
                for a in team_service.resolve_team_agents(db, t)
            ]
            _json(out)
            return
        table = Table(title=f"{t.emoji or '👥'} {t.name}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for k, v in t.to_dict().items():
            table.add_row(k, str(v))
        console.print(table)
        members = team_service.resolve_team_agents(db, t)
        if members:
            mtable = Table(title="Miembros")
            for col in ("ID", "Nombre", "Rol", "Runtime", "Capabilities"):
                mtable.add_column(col, style="cyan")
            for a in members:
                mtable.add_row(str(a.id)[:8], a.name, a.role.value if hasattr(a.role, "value") else str(a.role),
                               a.runtime.value if hasattr(a.runtime, "value") else str(a.runtime),
                               ", ".join(a.capabilities or []))
            console.print(mtable)
    finally:
        db.close()


@team_app.command("members-add")
def team_members_add(
    team_id: str = typer.Argument(..., help="ID del team"),
    agent_id: str = typer.Argument(..., help="ID del agente"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Agrega un agente al team."""
    from app.services import team_service

    db = _make_session()
    try:
        t = team_service.get_team(db, team_id)
        if not t:
            console.print(f"Team no encontrado: {team_id}", style="red")
            raise typer.Exit(1)
        t = team_service.add_member(db, t, agent_id)
        if json_out:
            _json(t.to_dict())
        else:
            console.print(f"✅ Agente {agent_id} agregado a {t.name} ({len(t.member_ids or [])} miembros)")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@team_app.command("members-remove")
def team_members_remove(
    team_id: str = typer.Argument(..., help="ID del team"),
    agent_id: str = typer.Argument(..., help="ID del agente"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Quita un agente del team."""
    from app.services import team_service

    db = _make_session()
    try:
        t = team_service.get_team(db, team_id)
        if not t:
            console.print(f"Team no encontrado: {team_id}", style="red")
            raise typer.Exit(1)
        t = team_service.remove_member(db, t, agent_id)
        if json_out:
            _json(t.to_dict())
        else:
            console.print(f"✅ Agente {agent_id} removido de {t.name} ({len(t.member_ids or [])} miembros)")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@team_app.command("match")
def team_match(
    capabilities: str = typer.Argument(..., help="Capabilities requeridas separadas por coma"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Teams que cubren las capabilities, ordenados por score."""
    from app.services import team_service

    db = _make_session()
    try:
        caps = [c.strip() for c in capabilities.split(",") if c.strip()]
        matches = team_service.match_teams(db, required_capabilities=caps)
        if json_out:
            _json(matches)
            return
        if not matches:
            console.print("Ningún team activo cubre esas capabilities.", style="yellow")
            return
        table = Table(title=f"Teams para: {', '.join(caps)}")
        for col in ("ID", "Nombre", "Coverage", "Score", "Miembros", "Runtime"):
            table.add_column(col, style="cyan")
        for m in matches:
            table.add_row(m["team_id"][:8], m["name"], f"{m['coverage']}%", str(m["score"]), str(m["members_count"]), m["default_runtime"])
        console.print(table)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fase G — Harnesses: contratos versionados de ejecución (master prompt §G)
# ---------------------------------------------------------------------------

@harness_app.command("create")
def harness_create(
    name: str = typer.Argument(..., help="Nombre del harness"),
    spec_file: Optional[str] = typer.Option(None, "--spec", "-f", help="Archivo JSON con el spec ({instructions, runtime.allowed, ...})"),
    version: str = typer.Option("1.0.0", "--version"),
    description: Optional[str] = typer.Option(None, "--description", "-d"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un harness (draft). --spec apunta a un archivo JSON con el spec."""
    from app.services import harness_service

    spec = None
    if spec_file:
        import pathlib

        p = pathlib.Path(spec_file)
        if not p.is_file():
            console.print(f"Archivo de spec no encontrado: {spec_file}", style="red")
            raise typer.Exit(1)
        try:
            spec = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            console.print(f"Spec inválido (JSON): {e}", style="red")
            raise typer.Exit(1)

    db = _make_session()
    try:
        h = harness_service.create_harness(db, name=name, description=description, spec=spec, version=version)
        if json_out:
            _json(h.to_dict())
        else:
            console.print(f"✅ Harness creado: [cyan]{h.name}[/cyan] v{h.version} ({h.id})")
            console.print(f"   Status: {h.status} · Activalo con: conciencia harness activate {h.id}")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@harness_app.command("list")
def harness_list(
    status: Optional[str] = typer.Option(None, "--status", help="draft|active|archived"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista harnesses."""
    from app.services import harness_service

    db = _make_session()
    try:
        harnesses = harness_service.list_harnesses(db, status=status)
        if json_out:
            _json([h.to_dict() for h in harnesses])
            return
        if not harnesses:
            console.print("Sin harnesses. Creá uno con: conciencia harness create", style="yellow")
            return
        table = Table(title=f"Harnesses ({len(harnesses)})")
        for col in ("ID", "Nombre", "Versión", "Status", "Runtime allowed"):
            table.add_column(col, style="cyan" if col == "Nombre" else None)
        for h in harnesses:
            allowed = ", ".join((h.spec or {}).get("runtime", {}).get("allowed", [])) or "-"
            table.add_row(str(h.id)[:8], h.name, h.version, h.status, allowed)
        console.print(table)
    finally:
        db.close()


@harness_app.command("inspect")
def harness_inspect(
    harness_id: str = typer.Argument(..., help="ID del harness"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de un harness (spec + historial de versiones)."""
    from app.services import harness_service

    db = _make_session()
    try:
        h = harness_service.get_harness(db, harness_id)
        if not h:
            console.print(f"Harness no encontrado: {harness_id}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(h.to_dict())
            return
        table = Table(title=f"{h.name} v{h.version}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        for k, v in h.to_dict().items():
            table.add_row(k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v))
        console.print(table)
    finally:
        db.close()


@harness_app.command("activate")
def harness_activate(
    harness_id: str = typer.Argument(..., help="ID del harness"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Activa un harness (solo activos se pueden usar en misiones)."""
    from app.services import harness_service

    db = _make_session()
    try:
        h = harness_service.get_harness(db, harness_id)
        if not h:
            console.print(f"Harness no encontrado: {harness_id}", style="red")
            raise typer.Exit(1)
        h = harness_service.set_status(db, h, "active")
        if json_out:
            _json(h.to_dict())
        else:
            console.print(f"✅ Harness activado: [cyan]{h.name}[/cyan] v{h.version}")
    finally:
        db.close()


@harness_app.command("validate")
def harness_validate(
    harness_id: str = typer.Argument(..., help="ID del harness"),
    output: str = typer.Argument(..., help="Output real del agente a validar"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Prueba un output contra el output_contract del harness."""
    from app.services import harness_service

    db = _make_session()
    try:
        h = harness_service.get_harness(db, harness_id)
        if not h:
            console.print(f"Harness no encontrado: {harness_id}", style="red")
            raise typer.Exit(1)
        ok, errors = harness_service.validate_output(h, output)
        if json_out:
            _json({"ok": ok, "errors": errors})
        elif ok:
            console.print("✅ Output válido contra el contrato", style="green")
        else:
            console.print("❌ Output inválido:", style="red")
            for e in errors:
                console.print(f"   • {e}", style="red")
            raise typer.Exit(1)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fase I — Signals: hallazgos trazables con evidencia (master prompt §I)
# ---------------------------------------------------------------------------

@signal_app.command("list")
def signal_list(
    mission_id: Optional[str] = typer.Option(None, "--mission", "-m", help="Filtrar por misión"),
    type: Optional[str] = typer.Option(None, "--type", "-t", help="insight|risk|opportunity|decision|lead|finding"),
    status: Optional[str] = typer.Option(None, "--status", help="new|acknowledged|dismissed"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista signals (hallazgos de misiones)."""
    from app.services import signal_service

    db = _make_session()
    try:
        signals = signal_service.list_signals(db, mission_id=mission_id, type=type, status=status)
        if json_out:
            _json([s.to_dict() for s in signals])
            return
        if not signals:
            console.print("Sin signals.", style="yellow")
            return
        table = Table(title=f"Signals ({len(signals)})")
        for col in ("ID", "Tipo", "Título", "Status", "Misión", "Fuente"):
            table.add_column(col, style="cyan" if col == "Título" else None)
        for s in signals:
            table.add_row(str(s.id)[:8], s.type, s.title[:40], s.status, str(s.mission_id)[:8], s.source_step or "-")
        console.print(table)
    finally:
        db.close()


@signal_app.command("inspect")
def signal_inspect(
    signal_id: str = typer.Argument(..., help="ID de la signal"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra detalle de una signal + evidencia."""
    from app.services import signal_service

    db = _make_session()
    try:
        s = signal_service.get_signal(db, signal_id)
        if not s:
            console.print(f"Signal no encontrada: {signal_id}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(s.to_dict())
            return
        table = Table(title=f"[{s.type}] {s.title}")
        table.add_column("Campo", style="cyan")
        table.add_column("Valor")
        d = s.to_dict()
        d.pop("evidence", None)
        for k, v in d.items():
            table.add_row(k, str(v))
        console.print(table)
        if s.evidences:
            console.print("\nEvidencia:")
            for e in s.evidences:
                console.print(f"  • [{e.kind}] {e.content[:200]}" + (f" ({e.source})" if e.source else ""))
    finally:
        db.close()


@signal_app.command("add")
def signal_add(
    mission_id: str = typer.Argument(..., help="ID de la misión"),
    title: str = typer.Argument(..., help="Título del hallazgo"),
    type: str = typer.Option("finding", "--type", "-t", help="insight|risk|opportunity|decision|lead|finding"),
    summary: Optional[str] = typer.Option(None, "--summary", "-s"),
    evidence: Optional[str] = typer.Option(None, "--evidence", "-e", help="Contenido de evidencia (quote)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Registra una signal manualmente (con evidencia opcional)."""
    from app.services import signal_service

    db = _make_session()
    try:
        sig = signal_service.create_signal(
            db,
            mission_id=mission_id,
            title=title,
            type=type,
            summary=summary,
            evidences=[{"kind": "quote", "content": evidence}] if evidence else None,
        )
        if json_out:
            _json(sig.to_dict())
        else:
            console.print(f"✅ Signal [{sig.type}]: {sig.title} ({sig.id})")
            console.print(f"   Evidencia: {len(sig.evidences)} ítem(s) · Misión {mission_id}")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@signal_app.command("extract")
def signal_extract(
    mission_id: str = typer.Argument(..., help="ID de la misión"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Extrae signals desde los outputs de la misión (marcadores SIGNAL:/EVIDENCE:)."""
    from app.models.mission import Mission
    from app.services import signal_service

    db = _make_session()
    try:
        mission = db.query(Mission).filter(Mission.id == uuid.UUID(str(mission_id))).first()
        if not mission:
            console.print(f"Misión no encontrada: {mission_id}", style="red")
            raise typer.Exit(1)
        created = signal_service.extract_from_mission(db, mission)
        if json_out:
            _json([s.to_dict() for s in created])
        elif created:
            console.print(f"✅ {len(created)} signal(s) extraídas:")
            for s in created:
                console.print(f"  • [{s.type}] {s.title} — {len(s.evidences)} evidencia(s)")
        else:
            console.print("Sin marcadores SIGNAL: en los outputs (nada que extraer).", style="yellow")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fase J — Context packs: retrieval eficiente (master prompt §J)
# ---------------------------------------------------------------------------

@context_app.command("retrieve")
def context_retrieve(
    query: str = typer.Argument(..., help="Query / objetivo de la misión"),
    project_id: Optional[str] = typer.Option(None, "--project", "-p", help="Filtrar por proyecto"),
    limit: int = typer.Option(3, "--limit", "-n", min=1, max=10),
    json_out: bool = typer.Option(False, "--json"),
):
    """ContextPacks rankeados por relevancia al query (retrieval eficiente)."""
    from app.services import context_retrieval

    db = _make_session()
    try:
        packs = context_retrieval.retrieve_packs(db, query=query, project_id=project_id, limit=limit)
        if json_out:
            _json(packs)
            return
        if not packs:
            console.print("Ningún context pack relevante.", style="yellow")
            return
        table = Table(title=f"Context packs para: {query}")
        for col in ("ID", "Título", "Score", "Términos", "Proyecto"):
            table.add_column(col, style="cyan" if col == "Título" else None)
        for p in packs:
            table.add_row(p["pack_id"][:8], p["title"][:40], str(p["score"]),
                          ", ".join(p["matched_terms"][:4]), str(p.get("project_id") or "-")[:8])
        console.print(table)
    finally:
        db.close()


@context_app.command("assemble")
def context_assemble(
    query: str = typer.Argument(..., help="Query / objetivo de la misión"),
    project_id: Optional[str] = typer.Option(None, "--project", "-p"),
    limit: int = typer.Option(3, "--limit", "-n", min=1, max=10),
    max_chars: int = typer.Option(6000, "--max-chars", "-c"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Ensambla contexto acotado (solo lo que entra en max_chars)."""
    from app.services import context_retrieval

    db = _make_session()
    try:
        result = context_retrieval.assemble_context(
            db, query=query, project_id=project_id, limit=limit, max_chars=max_chars
        )
        if json_out:
            _json(result)
            return
        if not result["packs"]:
            console.print("Ningún context pack relevante.", style="yellow")
            return
        console.print(f"📦 {len(result['packs'])} pack(s) · {result['total_chars']} chars"
                      + (" · truncado" if result["truncated"] else ""))
        for p in result["packs"]:
            console.print(f"  • {p['title']} (score {p['score']})")
        console.print("\n--- contexto ---")
        console.print(result["context"][:2000])
    finally:
        db.close()


@context_app.command("from-work")
def context_from_work(
    query: str = typer.Argument(..., help="Objetivo para recuperar historial del workspace"),
    project: Optional[str] = typer.Option(None, "--project", "-p"),
    since: Optional[str] = typer.Option(None, "--since"),
    until: Optional[str] = typer.Option(None, "--until"),
    top_k: int = typer.Option(6, "--top-k", min=1, max=20),
    max_chars: int = typer.Option(6000, "--max-chars", min=200, max=100_000),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un ContextPack acotado desde la retrieval canÃ³nica de Work."""
    from app.services.workspace_context import create_workspace_context_pack

    db = _make_session()
    try:
        scope = _work_scope(db, project, cwd=os.getcwd())
        result = create_workspace_context_pack(
            db, query=query, project_id=scope, since=since, until=until,
            top_k=top_k, max_chars=max_chars, cwd=os.getcwd(),
        )
        if json_out:
            _json(result)
            return
        console.print(f"ContextPack created: {result['pack']['id']}")
        console.print(f"  {result['item_count']} item(s) / {result['approximate_chars']} chars")
        console.print(f"  Retrieval: {result['retrieval_mode']} / {result['embedding_backend']}")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fase K — WebMCP: apps web WebMCP-enabled (master prompt §K)
# ---------------------------------------------------------------------------

@webmcp_app.command("run")
def webmcp_run(
    url: str = typer.Argument(..., help="Base URL de la app WebMCP-enabled"),
    actions: str = typer.Argument(..., help="Acciones separadas por coma: input:#name:Juan, click:#increment, submit, navigate:/x"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Ejecuta un script de acciones contra una app WebMCP-enabled (preserva evidencia)."""
    from app.services.webmcp import client as wm

    parsed = []
    for raw in [a.strip() for a in actions.split(",") if a.strip()]:
        parts = raw.split(":")
        atype = parts[0]
        if atype == "input":
            if len(parts) < 3:
                console.print(f"input necesita selector:valor → {raw}", style="red")
                raise typer.Exit(1)
            parsed.append({"type": "input", "selector": parts[1], "value": ":".join(parts[2:])})
        elif atype in ("click", "submit", "navigate"):
            action = {"type": atype}
            if len(parts) > 1:
                action["selector" if atype in ("click", "submit") else "url"] = parts[1]
            parsed.append(action)
        else:
            console.print(f"acción no soportada: {atype}", style="red")
            raise typer.Exit(1)

    try:
        result = wm.run_script(url, parsed)
    except wm.WebMCPError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)

    if json_out:
        _json(result)
        return
    console.print(f"🌐 WebMCP contra {result['url']} — {result['actions_count']} acción(es)")
    for a in result["action_log"]:
        mark = "✅" if a["ok"] else "❌"
        console.print(f"  {mark} {a['action']} → {a.get('result') or a.get('error')}")
    from app.services.webmcp import render_snapshot
    console.print(render_snapshot(result.get("snapshot") or {}))


@webmcp_app.command("demo")
def webmcp_demo(
    port: int = typer.Option(8765, "--port", "-p"),
):
    """Corre la demo app WebMCP-enabled (formulario + contador) para probar."""
    from app.services.webmcp.demo_app import create_demo_app
    import uvicorn

    console.print(f"🌐 WebMCP Demo App: http://127.0.0.1:{port}  (Ctrl+C para salir)")
    console.print("   Ejemplo: conciencia webmcp run http://127.0.0.1:8765 \"input:#name:Juan,input:#email:j@x.com,submit\"")
    uvicorn.run(create_demo_app(), host="127.0.0.1", port=port, log_level="warning")


# ---------------------------------------------------------------------------
# Fase L — Economics: economía de misiones inspeccionable (master prompt §L)
# ---------------------------------------------------------------------------

@economics_app.command("summary")
def economics_summary(
    days: int = typer.Option(30, "--days", "-d", help="Período en días"),
    mission_id: Optional[str] = typer.Option(None, "--mission", "-m", help="Economía de una misión específica"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Economía de plataforma (o de una misión): costos, tokens, modelos, outcomes."""
    from app.services import economics_service

    db = _make_session()
    try:
        if mission_id:
            data = economics_service.mission_economics(db, mission_id)
            title = f"Economía de misión: {data['mission_name']}"
        else:
            data = economics_service.platform_economics(db, days=days)
            title = f"Economía de plataforma (últimos {data['period_days']} días)"
        if json_out:
            _json(data)
            return
        console.print(f"[bold cyan]{title}[/bold cyan]")
        cost = data["cost_usd"]
        tok = data["tokens"]
        console.print(f"   Costo: ${cost['total']} (LLM ${cost['llm']} + tools ${cost['tools']})")
        console.print(f"   Tokens: {tok['total']} (prompt {tok['prompt']} + completion {tok['completion']})")
        if mission_id:
            console.print(f"   Runs: {data['runs_count']} · Status: {data['status']} · Outcomes: {data['outcomes']}")
        else:
            console.print(f"   Misiones: {data['missions_count']} · Runs: {data['runs_count']}")
            console.print(f"   Outcomes: {data['outcomes']}")
            if data.get("llm_cost_records"):
                console.print(f"   CostRecords LLM: ${data['llm_cost_records']} · {data['llm_tokens_records']} tokens")
        if data["cost_by_provider"]:
            console.print("   Por provider:")
            for p in data["cost_by_provider"]:
                console.print(f"     • {p['key']}: ${p['cost_usd']} · {p['tokens']} tokens · {p['calls']} llamada(s)")
        if data["cost_by_model"]:
            console.print("   Por modelo:")
            for m in data["cost_by_model"][:5]:
                console.print(f"     • {m['key']}: ${m['cost_usd']} · {m['tokens']} tokens")
        console.print(f"   Acciones: {data['actions_count']} · Tool calls: {data['tool_calls_count']} · Runtimes: {data.get('runtime_usage', {})}")
        if mission_id:
            console.print("   Runs:")
            for r in data["runs"]:
                ext = sum(e.get("cost_usd", 0) for e in r.get("external_costs") or [])
                console.print(f"     • {r['id'][:8]} {r['status']} · ${r['cost_usd'].get('total', 0)} · tokens {r['tokens'].get('total', 0)}" + (f" · ext ${ext}" if ext else ""))
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()


@economics_app.command("record-external")
def economics_record_external(
    run_id: str = typer.Argument(..., help="ID del MissionRun"),
    tool: str = typer.Argument(..., help="Herramienta/servicio (ej: webmcp, scraper)"),
    cost_usd: float = typer.Argument(..., help="Costo en USD"),
    detail: Optional[str] = typer.Option(None, "--detail", "-d"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Registra un costo externo (tool/servicio) en un run."""
    from app.services import economics_service

    db = _make_session()
    try:
        entry = economics_service.record_external_cost(
            db, mission_run_id=run_id, tool=tool, cost_usd=cost_usd, detail=detail
        )
        if json_out:
            _json(entry)
        else:
            console.print(f"✅ Costo externo registrado: {tool} ${cost_usd} en run {run_id}")
    except ValueError as e:
        console.print(f"Error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        db.close()



# ---------------------------------------------------------------------------
# Intelligent Workspace P0: authorized roots, inventory, local search, diagnosis
# ---------------------------------------------------------------------------

@workspace_app.command("add")
def workspace_add_cmd(
    path: str = typer.Argument(..., help="Carpeta a autorizar (no se escanea nada fuera de ella)"),
    label: Optional[str] = typer.Option(None, "--label"),
    kind: str = typer.Option("project", "--kind", help="project|folder"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Registra una carpeta autorizada y su proyecto (idempotente)."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            row = workspace_registry.add_root(db, path, label=label, kind=kind)
        except ValueError as e:
            if json_out:
                _json({"error": str(e)})
            else:
                console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(row)
            return
        state = "already registered" if row.get("existing") else "registered"
        console.print(f"[OK] workspace root {state}: [cyan]{row['label']}[/cyan] ({row['short_id']})")
        console.print(f"   path: {row['path']}")
        console.print(f"   project: {row.get('project') or '-'}")
        console.print("Next: conciencia workspace scan")
    finally:
        db.close()


@workspace_app.command("list")
def workspace_list_cmd(json_out: bool = typer.Option(False, "--json")):
    """Lista los roots autorizados."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        rows = workspace_registry.list_roots(db)
        if json_out:
            _json(rows)
            return
        if not rows:
            console.print("No workspace roots. Agrega una carpeta: conciencia workspace add <path>", style="yellow")
            return
        table = Table(title=f"Workspace roots ({len(rows)})")
        for col in ("ID", "Label", "Path", "Kind", "Project", "Artifacts", "Last scan"):
            table.add_column(col, style="cyan" if col == "Label" else None)
        for r in rows:
            table.add_row(r["short_id"], r["label"], r["path"], r["kind"], r.get("project") or "-",
                          str(r["artifacts"]), str(r.get("last_scanned_at") or "-"))
        console.print(table)
    finally:
        db.close()


@workspace_app.command("remove")
def workspace_remove_cmd(
    ref: str = typer.Argument(..., help="ID corto, label o path del root"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Revoca un root autorizado y borra su indice derivado."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            res = workspace_registry.revoke_root(db, ref)
        except ValueError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(res)
            return
        console.print(f"[OK] root revoked: {res['label']} (indexed removed: {res['indexed_removed']})")
    finally:
        db.close()


@workspace_app.command("scan")
def workspace_scan_cmd(
    ref: Optional[str] = typer.Argument(None, help="Root a escanear; vacio = todos los roots activos"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Construye/actualiza el indice local (metadatos + excerpt acotado). No ejecuta codigo del proyecto."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        if ref:
            root = workspace_registry.find_root(db, ref)
            if root is None:
                console.print(f"Error: workspace root not found: {ref}", style="red")
                raise typer.Exit(1)
            roots = [root]
        else:
            roots = db.query(workspace_registry.WorkspaceRoot).filter(
                workspace_registry.WorkspaceRoot.active.is_(True)
            ).all()
        if not roots:
            console.print("No workspace roots. Agrega una carpeta: conciencia workspace add <path>", style="yellow")
            raise typer.Exit(1)
        reports = []
        for root in roots:
            try:
                stats = workspace_registry.scan_root(db, root)
            except ValueError as e:
                console.print(f"Error: {e}", style="red")
                raise typer.Exit(1)
            reports.append({"root": root.label, "path": root.path, **stats})
        if json_out:
            _json({"roots": reports})
            return
        for r in reports:
            flags = " (truncated)" if r.get("truncated") else ""
            console.print(f"[OK] scanned [cyan]{r['root']}[/cyan]: {r['files']} files, {r['bytes']} bytes, "
                          f"{r['dirs']} dirs, {r['duration_ms']} ms{flags}")
            console.print(f"     stack: {', '.join(r.get('stack', {}).get('stacks', [])) or '-'} | "
                          f"excluded dirs/files: {r['skipped_excluded']} | secret-like skipped: {r['skipped_secret']}")
        console.print("Next: conciencia workspace search <query>  |  conciencia workspace summary")
    finally:
        db.close()


@workspace_app.command("search")
def workspace_search_cmd(
    query: str = typer.Argument(..., help="Texto a buscar (nombre de archivo o contenido indexado)"),
    project: Optional[str] = typer.Option(None, "--project", help="Filtra por proyecto/root"),
    root_ref: Optional[str] = typer.Option(None, "--root", help="Root especifico"),
    limit: int = typer.Option(10, "--limit", "-n", min=1, max=50),
    json_out: bool = typer.Option(False, "--json"),
):
    """Busqueda lexical local sobre artifacts indexados de roots activos."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            res = workspace_registry.search(db, query, project=project, root_ref=root_ref, limit=limit)
        except ValueError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(res)
            return
        console.print(f"Workspace search: '{res['query']}' ({res['count']} results, backend={res['backend']})")
        if not res["results"]:
            console.print("Sin coincidencias. Si el indice esta vacio: conciencia workspace scan", style="yellow")
            return
        for i, r in enumerate(res["results"], 1):
            console.print(f"{i}. [cyan]{r['rel_path']}[/cyan]  ({r['category']}/{r['language'] or '-'}, {r['size']} bytes)")
            console.print(f"   {r['uri']}")
            if r["snippet"]:
                console.print(f"   {r['snippet'][:160]}")
    finally:
        db.close()


@workspace_app.command("doctor")
def workspace_doctor_cmd(
    ref: Optional[str] = typer.Argument(None, help="Root; vacio = todos"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Diagnostico determinista de los roots autorizados (no modificativo)."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            report = workspace_registry.workspace_doctor(db, ref)
        except ValueError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(report)
            return
        console.print(f"[bold cyan]Workspace doctor[/bold cyan] · state: {report['state']}")
        for item in report["roots"]:
            console.print("")
            console.print(f"Root [cyan]{item['root']['label']}[/cyan] ({item['root']['path']}) · {item['state']}")
            table = Table()
            table.add_column("Check", style="cyan")
            table.add_column("State")
            table.add_column("Detail")
            for c in item["checks"]:
                table.add_row(c["name"], c["state"], c["detail"])
            console.print(table)
        for step in report.get("next_steps", []):
            console.print(f"Next: {step}")
    finally:
        db.close()


@workspace_app.command("summary")
def workspace_summary_cmd(
    ref: Optional[str] = typer.Argument(None, help="Root; vacio = todos los roots activos"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Resumen con fuentes: separa hechos observados, inferencias y datos no disponibles."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            summary = workspace_registry.workspace_summary(db, ref)
        except ValueError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(summary)
            return
        obs = summary["observed"]
        console.print("[bold cyan]Workspace summary[/bold cyan]")
        if not obs["roots"]:
            console.print("No roots registrados. Next: conciencia workspace add <path>", style="yellow")
        for r in obs["roots"]:
            console.print("")
            console.print(f"Root [cyan]{r['label']}[/cyan] {r['path']}")
            console.print(f"  artifacts indexed: {r['indexed_artifacts']} · last scan: {r['last_scanned_at'] or '-'}")
            if r["git"]:
                g = r["git"]
                console.print(f"  git: branch {g['branch']} @ {g['head']} · dirty={g['dirty_files']} · last: {g['last_commit_subject'] or '-'}")
            console.print(f"  stacks: {', '.join(r['stacks']) or '-'}")
        console.print("")
        console.print(f"Missions: total {obs['missions']['total']} · pending {obs['missions']['pending']} · {obs['missions']['by_status']}")
        console.print(f"Deliverables: {obs['deliverables']} · signals: {obs['signals']} · evidence: {obs['evidence']}")
        if summary["inferred"]:
            console.print("")
            console.print("Inferred (not observed facts):")
            for line in summary["inferred"]:
                console.print(f"  - {line}")
        if summary["unavailable"]:
            console.print("")
            console.print("Unavailable:")
            for line in summary["unavailable"]:
                console.print(f"  - {line}")
        console.print("")
        console.print("Sources:")
        for sref in summary["sources"][:12]:
            console.print(f"  - {sref['kind']}: {sref['ref']}")
    finally:
        db.close()



@workspace_app.command("recent")
def workspace_recent_cmd(
    limit: int = typer.Option(10, "--limit", "-n", min=1, max=50),
    root_ref: Optional[str] = typer.Option(None, "--root"),
    project: Optional[str] = typer.Option(None, "--project", help="Filtra por proyecto/root (label)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Archivos indexados mas recientes (por mtime) en roots activos."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            rref = root_ref
            if rref is None and project:
                _match = None
                for _r in workspace_registry.list_roots(db):
                    _names = {( _r.get("project") or "").lower(), (_r.get("label") or "").lower()}
                    if project.lower() in _names:
                        _match = _r
                        break
                rref = _match["short_id"] if _match else "__no_match__"
            res = workspace_registry.recent_artifacts(db, limit=limit, root_ref=rref)
        except ValueError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(res)
            return
        if not res["items"]:
            console.print("Sin archivos indexados. Next: conciencia workspace scan", style="yellow")
            return
        table = Table(title=f"Recent files ({res['count']})")
        for col in ("Modified", "File", "Category", "Size"):
            table.add_column(col, style="cyan" if col == "File" else None)
        for it in res["items"]:
            table.add_row(str(it.get("mtime") or "-")[:19], it["rel_path"], str(it.get("category") or "-"), str(it["size"]))
        console.print(table)
    finally:
        db.close()


@workspace_app.command("export")
def workspace_export_cmd(
    out: Optional[str] = typer.Option(None, "--out", help="Archivo de salida JSON (sin --out imprime JSON)"),
    sections: Optional[str] = typer.Option(None, "--sections", help="Subconjunto separado por comas (ej: projects,context_packs)"),
):
    """Exporta un Workspace Manifest portable v1 (excluye secretos por construccion)."""
    from app.services import workspace_manifest

    db = _make_session()
    try:
        _sections = [x.strip() for x in sections.split(',') if x.strip()] if sections else None
        manifest = workspace_manifest.export_manifest(db, path=out, sections=_sections)
        if out:
            payload = manifest["payload"]
            console.print(f"[OK] manifest escrito: {out} (v{manifest['manifest_version']} · projects={len(payload.get('projects', []))} · workspaces={len(payload.get('workspaces', []))} · secrets_excluded={manifest['secrets_excluded']})")
        else:
            _json(manifest)
    finally:
        db.close()


@workspace_app.command("import")
def workspace_import_cmd(
    file: str = typer.Argument(..., help="Archivo manifest JSON de `conciencia workspace export`"),
    apply: bool = typer.Option(False, "--apply", help="Aplicar cambios (sin esto: solo preview)"),
    sections: Optional[str] = typer.Option(None, "--sections", help="Subconjunto separado por comas"),
    remap: Optional[str] = typer.Option(None, "--remap", help="Remapeo de rutas OLD=NEW[,OLD2=NEW2]"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Importa un Workspace Manifest: preview por defecto; --apply aplica (nunca sobrescribe ajustes existentes)."""
    from app.services import workspace_manifest

    db = _make_session()
    try:
        try:
            manifest = json.loads(Path(file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            console.print(f"Error leyendo manifest: {exc}", style="red")
            raise typer.Exit(1)
        try:
            _sections = [x.strip() for x in sections.split(',') if x.strip()] if sections else None
            _remap = {}
            if remap:
                for pair in remap.split(','):
                    if '=' in pair:
                        old_p, new_p = pair.split('=', 1)
                        _remap[old_p.strip()] = new_p.strip()
            result = workspace_manifest.import_manifest(db, manifest, apply=apply, remap=_remap or None, sections=_sections)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(result)
            return
        ws = result["workspaces"]
        console.print(f"Workspaces: new={len(ws['new'])} existing={len(ws['existing'])} missing_path={len(ws['missing_path'])}")
        console.print(f"Projects: new={len(result['projects']['new'])} existing={len(result['projects']['existing'])}")
        console.print(f"Settings: new={len(result['settings']['new'])} existing={len(result['settings']['existing'])}")
        console.print(f"Context packs: new={len(result['context_packs']['new'])} existing={len(result['context_packs']['existing'])}")
        if apply:
            console.print(f"[OK] applied: {result.get('created')}")
        else:
            console.print("Preview only. Aplicar con: conciencia workspace import <file> --apply")
    finally:
        db.close()


connect_app = typer.Typer(help="Conciencia Connect: identidad local del dispositivo y estado de sync (sin cuentas ni red en este build).")
sync_app = typer.Typer(help="Sync preview local-only (no sube nada; Hub remoto no disponible en este build).")
schedule_app = typer.Typer(help="Conciencia Scheduler: trabajo local deterministico (sin LLM ni red).")
app.add_typer(connect_app, name="connect")
app.add_typer(sync_app, name="sync")
app.add_typer(schedule_app, name="schedule")


@connect_app.command("status")
def connect_status_cmd(json_out: bool = typer.Option(False, "--json")):
    """Estado local de Connect: dispositivo, policies de workspaces y disponibilidad de Hub."""
    from app.services import device_identity, workspace_registry

    db = _make_session()
    try:
        devices = device_identity.list_devices(db)
        roots = workspace_registry.list_roots(db)
        payload = {
            "remote": {"configured": False, "status": "not_available",
                       "note": "Workspace Hub accounts/sync are design-only (docs/product/CONCIENCIA_CONNECT_CONTRACTS.md)"},
            "device": devices[0] if devices else None,
            "devices_active": len(devices),
            "workspaces": [{"label": r["label"], "uid": r.get("uid"), "policy": r.get("policy", "local-only")} for r in roots],
        }
        if json_out:
            _json(payload)
            return
        dev = payload["device"]
        console.print(f"Connect: local-only \u00b7 remote={payload['remote']['status']}")
        console.print(f"Device: {dev['name'] + ' ' + dev['fingerprint'] if dev else 'none (run: conciencia connect login-device)'}")
        for w in payload["workspaces"]:
            console.print(f"  - {w['label']} \u00b7 policy={w['policy']} \u00b7 uid={w['uid']}")
    finally:
        db.close()


@connect_app.command("devices")
def connect_devices_cmd(
    name: Optional[str] = typer.Option(None, "--name", help="Nombre del dispositivo si hay que crearlo"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Lista (o crea si no existe) la identidad local del dispositivo."""
    from app.services import device_identity

    db = _make_session()
    try:
        first = device_identity.ensure_device(db, name=name)
        rows = device_identity.list_devices(db)
        if json_out:
            _json({"device": first, "devices": rows})
            return
        console.print(f"Active local device: [cyan]{first['fingerprint']}[/cyan] ({first['name']})")
        for d in rows:
            console.print(f"  - {d['fingerprint']} {d['name']} revoked_at={d['revoked_at'] or '-'}")
    finally:
        db.close()


@connect_app.command("logout")
def connect_logout_cmd(json_out: bool = typer.Option(False, "--json")):
    """Desconecta este dispositivo (revoca la identidad local). No toca ningun servicio remoto."""
    from app.services import device_identity

    db = _make_session()
    try:
        try:
            row = device_identity.revoke_device(db)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json({"revoked": row, "remote": "not_configured"})
            return
        console.print(f"[OK] local device revoked: {row['fingerprint']} (no remote service touched)")
    finally:
        db.close()


@connect_app.command("login")
def connect_login_cmd():
    """No disponible en este build: las cuentas remotas son diseno (Workspace Hub)."""
    console.print("Remote accounts are not available in this build (design only: docs/product/CONCIENCIA_CONNECT_CONTRACTS.md).", style="yellow")
    console.print("Local device identity: conciencia connect devices")
    raise typer.Exit(1)


@sync_app.command("preview")
def sync_preview_cmd(json_out: bool = typer.Option(False, "--json")):
    """Preview de lo que un futuro sync subiria (solo metadatos del manifest; nunca archivos ni secretos)."""
    from app.services import workspace_manifest

    db = _make_session()
    try:
        manifest = workspace_manifest.build_manifest(db)
        payload = manifest["payload"]
        preview = {
            "remote": "not_configured",
            "would_upload": {
                "workspaces": [{"label": w["label"], "uid": w.get("uid"), "policy": w.get("policy")} for w in payload["workspaces"]],
                "projects": [p["name"] for p in payload["projects"]],
                "settings_keys": sorted(payload["settings"].keys()),
                "context_packs": [p["title"] for p in payload["context_packs"]],
            },
            "counts": {"workspaces": len(payload["workspaces"]), "projects": len(payload["projects"]),
                       "settings": len(payload["settings"]), "context_packs": len(payload["context_packs"])},
            "never_uploaded_by_default": ["file contents", "index excerpts", "secrets", ".env", "git credentials"],
            "uploaded": False,
        }
        if json_out:
            _json(preview)
            return
        console.print("Sync preview (local-only, nothing uploaded; remote=not_configured)")
        for k, v in preview["counts"].items():
            console.print(f"  {k}: {v}")
        console.print("Never uploaded by default: " + ", ".join(preview["never_uploaded_by_default"]))
    finally:
        db.close()


@workspace_app.command("policy")
def workspace_policy_cmd(
    ref: str = typer.Argument(..., help="Root id/label/path"),
    policy: str = typer.Argument(..., help="local-only | connected | synchronized"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Define la politica local del workspace (local-only | connected | synchronized). Sin red."""
    from app.services import workspace_registry

    db = _make_session()
    try:
        try:
            row = workspace_registry.set_policy(db, ref, policy)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(row)
            return
        console.print(f"[OK] {row['label']} policy={row['policy']}")
    finally:
        db.close()


@schedule_app.command("add")
def schedule_add_cmd(
    kind: str = typer.Option("workspace.maintenance", "--kind", help="workspace.maintenance | workspace.rescan | workspace.diagnose"),
    interval_minutes: int = typer.Option(60, "--every", help="Intervalo en minutos (>=5)"),
    name: Optional[str] = typer.Option(None, "--name"),
    root_ref: Optional[str] = typer.Option(None, "--root"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un schedule local deterministico (se ejecuta con: conciencia schedule run <ref>)."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        try:
            row = scheduler_service.create_schedule(db, kind=kind, interval_minutes=interval_minutes, root_ref=root_ref, name=name)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(row)
            return
        console.print(f"[OK] schedule {row['ref']} {row['kind']} every {row['interval_minutes']}m")
    finally:
        db.close()


@schedule_app.command("list")
def schedule_list_cmd(json_out: bool = typer.Option(False, "--json")):
    """Lista schedules locales."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        rows = scheduler_service.list_schedules(db)
        if json_out:
            _json(rows)
            return
        if not rows:
            console.print("No schedules. Crear con: conciencia schedule add", style="yellow")
            return
        table = Table(title=f"Schedules ({len(rows)})")
        for col in ("Ref", "Name", "Kind", "Every", "Paused", "Last run", "Next run"):
            table.add_column(col, style="cyan" if col == "Name" else None)
        for r in rows:
            table.add_row(r["ref"], r["name"], r["kind"], f"{r['interval_minutes']}m", str(r["paused"]),
                          str(r["last_run_at"] or "-"), str(r["next_run_at"] or "-"))
        console.print(table)
    finally:
        db.close()


@schedule_app.command("run")
def schedule_run_cmd(ref: str = typer.Argument(..., help="Schedule id/ref"), json_out: bool = typer.Option(False, "--json")):
    """Ejecuta un schedule ahora (deterministico: scan incremental + diagnostico + resumen)."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        try:
            run = scheduler_service.run_schedule(db, ref)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        if json_out:
            _json(run)
            return
        console.print(f"[{run['status']}] schedule run {run['id'][:8]}")
        for root in (run.get("stats") or {}).get("roots", []):
            console.print(f"  - {root.get('label')}: modified={root.get('modified_detected', '-')} doctor={root.get('doctor_state', '-')}")
    finally:
        db.close()


@schedule_app.command("pause")
def schedule_pause_cmd(ref: str = typer.Argument(...), json_out: bool = typer.Option(False, "--json")):
    """Pausa un schedule (no ejecuta hasta resume)."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        try:
            row = scheduler_service.pause_schedule(db, ref)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        _json(row) if json_out else console.print(f"[OK] paused {row['ref']}")
    finally:
        db.close()


@schedule_app.command("resume")
def schedule_resume_cmd(ref: str = typer.Argument(...), json_out: bool = typer.Option(False, "--json")):
    """Reanuda un schedule pausado."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        try:
            row = scheduler_service.resume_schedule(db, ref)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        _json(row) if json_out else console.print(f"[OK] resumed {row['ref']}")
    finally:
        db.close()


@schedule_app.command("history")
def schedule_history_cmd(limit: int = typer.Option(10, "--limit", "-n"), json_out: bool = typer.Option(False, "--json")):
    """Historial de ejecuciones del scheduler local."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        rows = scheduler_service.history(db, limit=limit)
        if json_out:
            _json(rows)
            return
        if not rows:
            console.print("Sin ejecuciones.", style="yellow")
            return
        for r in rows:
            console.print(f"{r['started_at']} {r['status']} {r['schedule_id'][:8]} {r['stats'].get('summary', {})}")
    finally:
        db.close()


@schedule_app.command("remove")
def schedule_remove_cmd(ref: str = typer.Argument(...), json_out: bool = typer.Option(False, "--json")):
    """Elimina un schedule (cancela futuras ejecuciones)."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        try:
            row = scheduler_service.remove_schedule(db, ref)
        except ValueError as exc:
            console.print(f"Error: {exc}", style="red")
            raise typer.Exit(1)
        _json(row) if json_out else console.print(f"[OK] removed {row['ref']}")
    finally:
        db.close()


@app.command("home")
def home_cmd(json_out: bool = typer.Option(False, "--json")):
    """Daily workspace intelligence brief (Rich UI; deterministic; --json for scripts)."""
    from rich.panel import Panel

    from app.services import workspace_intelligence

    db = _make_session()
    try:
        brief = workspace_intelligence.daily_brief(db, cwd=os.getcwd())
        if json_out:
            _json(brief)
            return
        st = brief["state"]
        conn = brief.get("connect") or {}
        dev = conn.get("device") or {}
        header = (f"Conciencia {CLI_VERSION}  |  {st['status']}  |  roots {st['roots']}  |  "
                  f"artifacts {st['artifacts']}  |  packs {brief.get('context_packs', 0)}")
        console.print(Panel.fit(header, title="conciencia home"))
        dev_txt = ((dev.get("name", "device") + " " + (dev.get("fingerprint") or "")[:8]) if dev
                   else "none (conciencia connect devices)")
        devices_count = brief.get("devices_count", 0)
        console.print(f"[bold]Device[/bold] {dev_txt} (devices={devices_count})  |  Connect remote: {conn.get('remote', 'not_available')}")
        backups = brief.get("backups") or {}
        latest_b = backups.get("latest") or {}
        if latest_b:
            console.print(f"[bold]Backup[/bold] count={backups.get('count')} latest={latest_b.get('id')} "
                          f"at={latest_b.get('created_at')} encrypted={latest_b.get('encrypted')} portable={latest_b.get('portable')}")
        else:
            console.print("[bold]Backup[/bold] none (conciencia backup create --portable)")
        sync = brief.get("sync") or {}
        console.print(f"[bold]Sync[/bold] state={sync.get('state')} last={sync.get('last_sync_at') or '-'} remote={sync.get('remote') or '-'}")
        cur = brief.get("current_project") or {}
        console.print(f"[bold]Current project[/bold] {cur.get('name', '-')}")
        policies = conn.get("policies") or []
        if policies:
            ws_table = Table(title="Workspaces")
            ws_table.add_column("Label", style="cyan")
            ws_table.add_column("Policy")
            for pol in policies:
                ws_table.add_row(str(pol.get("label")), str(pol.get("policy")))
            console.print(ws_table)
        for g in (brief.get("related_projects") or [])[:5]:
            console.print(f"  related: {g.get('remote')} -> {', '.join(g.get('labels') or [])}")
        pend = brief.get("pending") or {}
        console.print(f"[bold]Pending[/bold] approvals={pend.get('approvals', 0)} active_missions={pend.get('active_missions', 0)}")
        planned = brief.get("missions_planned") or []
        completed = brief.get("missions_completed") or []
        if planned:
            console.print("[bold]Planned[/bold]")
            for m in planned[:5]:
                console.print(f"  - {m.get('ref', '-')} {m.get('status', ''):<16} {m.get('name', '')}".rstrip())
        if completed:
            console.print("[bold]Completed[/bold]")
            for m in completed[:5]:
                console.print(f"  - {m.get('ref', '-')} {m.get('status', ''):<16} {m.get('name', '')}".rstrip())
        audits = brief.get("recent_audits") or []
        if audits:
            console.print("[bold]Recent audits[/bold]")
            for a in audits[:3]:
                console.print(f"  - {a.get('ref', '-')} {a.get('status', '')} {a.get('name', '')} ({a.get('created_at') or '-'})")
        deliverables = brief.get("recent_deliverables") or []
        if deliverables:
            console.print("[bold]Deliverables[/bold]")
            for d in deliverables[:3]:
                console.print(f"  - {d.get('status')} {d.get('type')}: {d.get('title')} ext={d.get('external_id') or '-'}")
        diag = brief.get("diagnostics") or []
        if diag:
            console.print("[bold]Diagnostics[/bold] " + " | ".join(f"{d['root']}={d['state']}" for d in diag[:6]))
        for rc in (brief.get("recent_changes") or [])[:5]:
            console.print(f"  recent: {rc.get('rel_path')} ({rc.get('mtime')})")
        console.print(f"[bold]Runtimes[/bold] {brief.get('runtimes', '-')}")
        for up in (brief.get("upcoming_maintenance") or [])[:3]:
            console.print(f"  maintenance: {up.get('kind')} ({up.get('ref')}) next={up.get('next_run_at')}")
        if brief.get("recommended_actions"):
            console.print("[bold]Quick actions[/bold]")
            for act in brief["recommended_actions"][:5]:
                console.print(f"  - {act.get('action')} [{act.get('source')}]")
        console.print("Quick: conciencia workspace scan | conciencia workspace doctor | conciencia home --json")
    finally:
        db.close()


@workspace_app.command("insights")
def workspace_insights_cmd(json_out: bool = typer.Option(False, "--json")):
    """Workspace intelligence: remotes relacionados, duplicados, inactivos, virtualenvs, recomendaciones."""
    from app.services import workspace_intelligence

    db = _make_session()
    try:
        res = workspace_intelligence.workspace_insights(db)
        if json_out:
            _json(res)
            return
        obs = res["observed"]
        console.print(f"Roots: {len(obs['roots'])} \u00b7 related_groups={len(obs['related_groups'])} \u00b7 duplicates={len(obs['duplicates'])} \u00b7 inactive={len(obs['inactive'])}")
        for g in obs["related_groups"]:
            console.print(f"  related: {g['remote']} -> {g['labels']}")
        for rec in res["recommendations"][:8]:
            console.print(f"  recommendation: {rec}")
    finally:
        db.close()


@workspace_app.command("discover")
def workspace_discover_cmd(
    path: str = typer.Option(..., "--path", help="Directorio a inspeccionar (solo hijos directos; opt-in)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Discovery opt-in de carpetas candidatas (preview read-only antes de autorizar indexacion)."""
    from app.services import workspace_intelligence

    try:
        res = workspace_intelligence.discover_candidates(path)
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    if json_out:
        _json(res)
        return
    if not res["candidates"]:
        console.print("No candidates found (need manifest markers in direct subfolders).", style="yellow")
        return
    table = Table(title=f"Candidates under {res['base']}")
    for col in ("Name", "Purpose", "Stacks", "Files~", "Size~"):
        table.add_column(col, style="cyan" if col == "Name" else None)
    for cand in res["candidates"]:
        table.add_row(cand["name"], cand["purpose"], ",".join(cand["stacks"]), str(cand["files_estimate"]), str(cand["size_estimate_bytes"]))
    console.print(table)
    console.print("Index explicitly with: conciencia workspace add <path>")


@schedule_app.command("run-due")
def schedule_run_due_cmd(json_out: bool = typer.Option(False, "--json")):
    """Ejecuta schedules vencidos (idempotente por periodo; recupera runs interrumpidos)."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        res = scheduler_service.run_due(db)
        if json_out:
            _json(res)
            return
        console.print(f"run-due: ran={len(res['ran'])} skipped={len(res['skipped'])} interrupted_recovered={res['interrupted_recovered']}")
        for item in res["ran"]:
            console.print(f"  ran {item['ref']} status={item['status']}")
        for item in res["skipped"]:
            console.print(f"  skipped {item['ref']}: {item['reason']}")
    finally:
        db.close()


@schedule_app.command("install")
def schedule_install_cmd(
    ref: str = typer.Argument(..., help="Schedule ref"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Muestra (NO instala) el comando del scheduler nativo para este schedule."""
    from app.services import scheduler_service

    db = _make_session()
    try:
        srow = scheduler_service.find_schedule(db, ref)
        if srow is None:
            console.print(f"Error: schedule not found: {ref}", style="red")
            raise typer.Exit(1)
        every = int(srow.interval_minutes or 60)
        short = str(srow.id)[:8]
        lines = {
            "windows_schtasks": 'schtasks /Create /SC MINUTE /MO ' + str(every) + ' /TN "Conciencia' + chr(92) + srow.name + '" /TR "conciencia schedule run ' + short + '"',
            "cron": f"*/{every} * * * * conciencia schedule run {short} >> ~/.conciencia/scheduler.log 2>&1",
            "launchd_start_interval_seconds": every * 60,
        }
        payload = {"installed": False, "schedule": short,
                   "note": "printing only: this command never registers OS tasks (explicit owner consent required)",
                   "commands": lines}
        if json_out:
            _json(payload)
            return
        console.print("NOT installed (print only). OS scheduler command lines:")
        for k, v in lines.items():
            console.print(f"  {k}: {v}")
    finally:
        db.close()


backup_app = typer.Typer(help="Backups locales verificados de la base SQLite (Phase D).")
restore_app = typer.Typer(help="Restauracion verificada desde backup (preview por defecto).")
app.add_typer(backup_app, name="backup")
app.add_typer(restore_app, name="restore")


def _read_secret(prompt_label: str, use_stdin: bool, confirm: bool = False) -> Optional[str]:
    """Lee una passphrase sin eco (prompt oculto) o desde stdin. Nunca por argumento de proceso."""
    import sys

    if use_stdin:
        value = (sys.stdin.readline() or "").strip()
        if not value:
            raise typer.BadParameter("stdin no entrego ninguna passphrase")
        return value
    if not sys.stdin.isatty():
        raise typer.BadParameter("se requiere passphrase: usar --passphrase-stdin o terminal interactivo")
    value = typer.prompt(prompt_label, hide_input=True, confirmation_prompt=confirm)
    return value or None


def _ask_passphrase_and_call(fn, ref: str, secret: Optional[str], attempts: int = 3):
    """Interactive passphrase prompt for encrypted backups: up to `attempts` tries, hidden input."""
    from app.services import backup_service  # noqa: F401  (imported for clarity of the raising fn)

    last: Optional[Exception] = None
    for i in range(attempts):
        candidate = secret if (secret is not None and i == 0) else _read_secret("Passphrase del backup", False)
        try:
            return fn(ref, passphrase=candidate)
        except ValueError as exc:
            last = exc
            msg = str(exc).lower()
            if "invalid passphrase" in msg or "corrupted" in msg:
                if i + 1 < attempts:
                    console.print(f"Passphrase incorrecta o backup corrupto (intento {i + 1}/{attempts})", style="yellow")
                continue
            raise
    if last is not None:
        raise last
    raise ValueError("could not verify the backup: no passphrase provided")


@backup_app.command("create")
def backup_create_cmd(
    include_reports: bool = typer.Option(False, "--include-reports", help="Incluir reportes/entregables JSON"),
    portable: bool = typer.Option(False, "--portable", help="Excluir secretos e identidad del dispositivo"),
    encrypt: bool = typer.Option(False, "--encrypt", help="Cifrar DB+reportes juntos (pide passphrase sin eco)"),
    use_stdin: bool = typer.Option(False, "--passphrase-stdin", help="Leer la passphrase de stdin (scripts)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un backup local de la DB SQLite (atomico, nombre unico, sha256)."""
    from app.services import backup_service

    secret = None
    if encrypt or use_stdin:
        secret = _read_secret("Passphrase de cifrado", use_stdin, confirm=True)
    try:
        meta = backup_service.create_backup(include_reports=include_reports, portable=portable, passphrase=secret)
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    if json_out:
        _json(meta)
        return
    console.print(f"[OK] backup {meta['id']} sha256={meta['sha256'][:16]}... size={meta['size_bytes']} counts={meta['counts']}")


@backup_app.command("list")
def backup_list_cmd(json_out: bool = typer.Option(False, "--json")):
    """Lista backups locales."""
    from app.services import backup_service

    rows = backup_service.list_backups()
    if json_out:
        _json(rows)
        return
    if not rows:
        console.print("No backups. Crear con: conciencia backup create", style="yellow")
        return
    for back in rows:
        console.print(f"{back.get('id')} {back.get('created_at')} sha256={str(back.get('sha256'))[:12]} size={back.get('size_bytes')}")


@backup_app.command("verify")
def backup_verify_cmd(
    ref: str = typer.Argument(...),
    use_stdin: bool = typer.Option(False, "--passphrase-stdin"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Verifica sha256 + integrity_check + tablas nucleo del backup."""
    from app.services import backup_service

    secret = _read_secret("Passphrase", use_stdin) if use_stdin else None
    try:
        if use_stdin or secret is not None:
            res = backup_service.verify_backup(ref, passphrase=secret)
        else:
            try:
                res = backup_service.verify_backup(ref)
            except ValueError as exc:
                if "encrypted" in str(exc):
                    res = _ask_passphrase_and_call(backup_service.verify_backup, ref, None)
                else:
                    raise
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    if json_out:
        _json(res)
        return
    console.print(f"verify {res['backup']}: ok={res['ok']} checks={res['checks']}")
    if not res["ok"]:
        raise typer.Exit(1)


@restore_app.command("preview")
def restore_preview_cmd(ref: str = typer.Argument(...), json_out: bool = typer.Option(False, "--json")):
    """Muestra que haria el restore (no modifica nada)."""
    from app.services import backup_service

    try:
        res = backup_service.restore_preview(ref)
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    if json_out:
        _json(res)
        return
    console.print(f"restore preview: backup={res['backup'].get('id')} -> {res['target_db']}")
    console.print(f"  current={res['current_counts']}")
    console.print(f"  backup ={res['backup_counts']}")
    console.print("Preview only. Aplicar con: conciencia restore apply <ref>")


@restore_app.command("apply")
def restore_apply_cmd(
    ref: str = typer.Argument(...),
    use_stdin: bool = typer.Option(False, "--passphrase-stdin"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Restaura el backup sobre la DB actual (crea antes un safety backup automatico)."""
    from app.services import backup_service

    secret = _read_secret("Passphrase", use_stdin) if use_stdin else None
    try:
        if use_stdin or secret is not None:
            res = backup_service.restore_apply(ref, passphrase=secret)
        else:
            try:
                res = backup_service.restore_apply(ref)
            except ValueError as exc:
                if "encrypted" in str(exc):
                    res = _ask_passphrase_and_call(backup_service.restore_apply, ref, None)
                else:
                    raise
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    if json_out:
        _json(res)
        return
    console.print(f"[OK] restored {res['backup']} -> {res['target_db']} (safety backup: {res.get('safety_backup')})")


@workspace_app.command("audit")
def workspace_audit_cmd(json_out: bool = typer.Option(False, "--json")):
    """Workspace Audit como mision determinista canonica (Mission->Workflow->Run->Deliverable, sin LLM, costo 0)."""
    from app.models.deliverable import Deliverable
    from app.models.mission import Mission
    from app.services import mission_service

    db = _make_session()
    try:
        # Stable, non-colliding name: derive the counter from existing audit missions (no duplicates).
        existing = db.query(Mission).filter(Mission.type == "workspace-audit").count()
        audit_name = f"Workspace Audit {existing + 1:03d}"
        mission = mission_service.create_mission(
            db, name=audit_name,
            objective="Deterministic workspace audit (inventory, diagnostics, recommendations) with no LLM",
            type="workspace-audit", runtime="generic",
        )
        mission = mission_service.plan_mission(db, mission)
        run = mission_service.run_mission(db, mission)
        db.refresh(run)
        db.refresh(mission)
        deliverable = db.query(Deliverable).order_by(Deliverable.created_at.desc()).first()
        if deliverable is not None and str(deliverable.id) not in (mission.evidence_ids or []):
            mission.evidence_ids = list(mission.evidence_ids or []) + [str(deliverable.id)]
            db.commit()
        report_path = getattr(deliverable, "url", None) if deliverable else None
        raw_cost = run.cost_usd if isinstance(run.cost_usd, dict) else {}
        total_cost = float(raw_cost.get("total") or 0.0)
        payload = {"mission": {"id": str(mission.id), "ref": _mission_ref(mission), "status": mission.status,
                               "type": mission.type, "name": mission.name,
                               "evidence_ids": list(mission.evidence_ids or [])},
                   "run": {"id": str(run.id), "status": run.status, "error": run.error,
                           "cost_usd": total_cost, "cost": raw_cost, "simulated": False,
                           "runtime": getattr(run, "runtime", None)},
                   "deliverable": ({"id": str(deliverable.id), "title": deliverable.title,
                                    "external_id": deliverable.external_id, "status": deliverable.status,
                                    "report_path": report_path} if deliverable else None)}
        if json_out:
            _json(payload)
            if run.status != "completed":
                raise typer.Exit(1)
            return
        console.print(f"Workspace Audit: mission {_mission_ref(mission)} status={mission.status} run={run.status} error={run.error or '-'}")
        console.print(f"  name: {mission.name}  |  llm cost: ${total_cost:.4f} (deterministic, simulated=false)")
        if deliverable is not None:
            console.print(f"  deliverable: {deliverable.title} external_id={deliverable.external_id}")
            if report_path:
                console.print(f"  report: {report_path}")
        if mission.evidence_ids:
            console.print(f"  evidence: {', '.join(str(e) for e in mission.evidence_ids)}")
        if run.status != "completed":
            raise typer.Exit(1)
    finally:
        db.close()


@mcp_app.command("serve")
def mcp_serve_cmd():
    """Servidor MCP local por STDIO (solo lectura; sin puertos, sin API keys, sin cuenta)."""
    from app.services import mcp_server

    code = mcp_server.serve(session_factory=_make_session)
    raise typer.Exit(code)


@mcp_app.command("serve-http")
def mcp_serve_http_cmd(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind address (loopback by default)"),
    port: int = typer.Option(8765, "--port", help="TCP port"),
):
    """Gateway MCP Streamable HTTP local (solo lectura, bearer token, sin shell ni archivos arbitrarios)."""
    from app.services import mcp_http

    if host not in ("127.0.0.1", "localhost", "::1"):
        console.print(f"[WARN] bind no-loopback solicitado: {host} (exponer requiere red/proxy propios)", style="yellow")
    try:
        token_file = mcp_http.token_path()
        mcp_http.load_token(create=True)
        console.print(f"[OK] token del gateway: {token_file} (contenido no se muestra)")
        console.print(f"[OK] tools read-only: {', '.join(mcp_http.READ_ONLY_TOOLS)}")
        code = mcp_http.serve_http(_make_session, host=host, port=port)
    except OSError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    raise typer.Exit(code)


@mcp_app.command("token-create")
def mcp_token_create_cmd(
    label: str = typer.Option("token", "--label", help="Etiqueta para identificar el token"),
    tools: str = typer.Option("", "--tools", help="Lista separada por comas (por defecto: todas las read-only)"),
    kind: str = typer.Option("mcp", "--kind", help="Tipo de token: mcp (herramientas) o hub (solo dashboard)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Crea un token individual (mcp con alcance por herramienta, o hub para el dashboard). Valor visible UNA vez."""
    from app.services import mcp_http

    scope = [t.strip() for t in tools.split(",") if t.strip()] or None
    try:
        row = mcp_http.create_token(label, scope, kind=kind)
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    if json_out:
        _json(row)
        return
    console.print(f"[OK] token {row['id']} ({row['label']}) kind={row.get('kind', 'mcp')} tools={','.join(row['tools']) or '-'}")
    console.print(f"     valor (solo se muestra ahora): {row['token']}")


@mcp_app.command("token-list")
def mcp_token_list_cmd(json_out: bool = typer.Option(False, "--json")):
    """Lista tokens MCP (sin hashes ni valores)."""
    from app.services import mcp_http

    rows = mcp_http.list_tokens()
    if json_out:
        _json(rows)
        return
    if not rows:
        console.print("Sin tokens individuales (el token legacy del gateway sigue disponible).", style="yellow")
        return
    for row in rows:
        state = "revoked" if row.get("revoked_at") else "active"
        console.print(f"{row['id']} {row['label']:<20} kind={str(row.get('kind') or 'mcp'):<4} {state:<8} tools={','.join(row.get('tools') or []) or '-'}")


@mcp_app.command("token-revoke")
def mcp_token_revoke_cmd(ref: str = typer.Argument(..., help="id del token o etiqueta")):
    """Revoca un token individual (invalida el acceso de inmediato)."""
    from app.services import mcp_http

    try:
        row = mcp_http.revoke_token(ref)
    except ValueError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    console.print(f"[OK] token {row['id']} revocado en {row.get('revoked_at')}")


@mcp_app.command("audit")
def mcp_audit_cmd(
    limit: int = typer.Option(50, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Ultimas llamadas al gateway MCP HTTP (token, herramienta, estado, duracion)."""
    from app.services import mcp_http

    rows = mcp_http.audit_log(limit=limit)
    if json_out:
        _json(rows)
        return
    if not rows:
        console.print("Sin registros de auditoria MCP.", style="yellow")
        return
    for row in rows[-limit:]:
        console.print(f"{row.get('ts')} {row.get('token')} {row.get('tool') or '-':<18} "
                      f"status={row.get('status')} {row.get('duration_ms')}ms")


@app.command("hub")
def hub_cmd(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind address (loopback por defecto)"),
    port: int = typer.Option(8791, "--port", help="Puerto TCP"),
):
    """Workspace Hub local read-only: dashboard HTML + /api/hub/overview con datos reales (bearer token)."""
    from app.services import hub_server, mcp_http

    if host not in ("127.0.0.1", "localhost", "::1"):
        console.print(f"[WARN] bind no-loopback solicitado: {host}", style="yellow")
    try:
        mcp_http.load_token(create=True)
        console.print(f"[OK] hub en http://{host}:{port}/  (token: {mcp_http.token_path()} / mcp token-create)")
        code = hub_server.serve_http(_make_session, host=host, port=port)
    except OSError as exc:
        console.print(f"Error: {exc}", style="red")
        raise typer.Exit(1)
    raise typer.Exit(code)


@workspace_app.command("onboard")
def workspace_onboard_cmd(
    path: str = typer.Argument(..., help="Carpeta del proyecto a analizar (solo lectura, no ejecuta nada)"),
    out: Optional[str] = typer.Option(None, "--out", help="Guardar reporte markdown en este archivo"),
    context_pack: bool = typer.Option(True, "--context-pack/--no-context-pack", help="Persistir un ContextPack local del onboarding"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Reporte de onboarding read-only: stack, manifiestos, arquitectura, config, tests, seguridad."""
    from app.services import workspace_onboarding

    db = _make_session()
    try:
        try:
            report = workspace_onboarding.build_onboarding_report(db, path)
        except ValueError as e:
            console.print(f"Error: {e}", style="red")
            raise typer.Exit(1)
        pack = None
        if context_pack:
            try:
                pack = workspace_onboarding.persist_context_pack(db, report)
                report["context_pack"] = pack
            except Exception as exc:  # noqa: BLE001 - onboarding must not fail on the DB write
                report["warnings"] = list(report.get("warnings") or []) + [f"context pack not saved: {type(exc).__name__}"]
        if json_out:
            _json(report)
            return
        markdown = workspace_onboarding.render_onboarding_markdown(report)
        if out:
            Path(out).write_text(markdown, encoding="utf-8")
            console.print(f"[OK] onboarding report written: {out}")
        else:
            console.print(markdown)
        if pack:
            console.print(f"Context pack: {pack['id']} ({pack['title']})")
    finally:
        db.close()


if __name__ == "__main__":
    app()
