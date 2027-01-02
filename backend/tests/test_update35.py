"""Update 3.5 regression tests: shell reliability (P0), intelligence (P1), discovery (P2), index/search (P3), daily brief (P4), scheduler run-due (P5)."""

import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from typer.models import OptionInfo
from typer.testing import CliRunner

import cli as cli_module
from app.services import scheduler_service, shell_router, workspace_intelligence, workspace_registry
from cli import app

runner = CliRunner()


def _git_repo(root: Path, remote=None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "README.md").write_text("# x\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(root), capture_output=True)
    if remote:
        subprocess.run(["git", "-C", str(root), "remote", "add", "origin", remote], capture_output=True)
    return root


# ---------------------------------------------------------------- P0 shell reliability

@pytest.mark.parametrize("text", [
    "ultimos archivos modificados", "recent files", "arquivos recentes",
    "list my projects", "proyectos", "buscar needle", "resumen del workspace",
    "diagnostica el proyecto", "estado de agentes", "misiones pendientes",
    "costos", "que necesita atencion", "ayuda", "cambios recientes",
    "/ scheduler", "> auditar el modulo", "@codex inspect frontend", "!", "?",
])
def test_p0_shell_dispatch_never_leaks_typer_defaults(db, tmp_path, text):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("needle docs\n", encoding="utf-8")
    workspace_registry.add_root(db, root)
    ws_root = workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"])
    workspace_registry.scan_root(db, ws_root)

    routed = shell_router.route_input(text)
    # must not raise TypeError (OptionInfo leak / slice indices) for any intent
    try:
        cli_module._shell_dispatch(routed, False)
    except OSError:
        # interactive confirm prompt inside ask_cmd needs a TTY; non-interactive path (json) must work
        cli_module._shell_dispatch(routed, True)


def test_p0_call_safely_resolves_optioninfo_defaults(db):
    import inspect

    sig = inspect.signature(cli_module.workspace_recent_cmd)
    assert isinstance(sig.parameters["limit"].default, OptionInfo)
    assert cli_module._call_safely(cli_module.workspace_recent_cmd, json_out=False) is None


def test_p0_files_recent_intent_returns_files_not_summary(db, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "alpha.md").write_text("a", encoding="utf-8")
    workspace_registry.add_root(db, root)
    ws_root = workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"])
    workspace_registry.scan_root(db, ws_root)
    routed = shell_router.route_input("ultimos archivos modificados")
    assert routed["intent"] == "files.recent"
    assert "workspace recent" in routed["command"]
    res = workspace_registry.recent_artifacts(db, limit=5)
    assert res["items"][0]["rel_path"] == "alpha.md"


def test_p0_slash_scheduler_search_does_not_crash(db, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "scheduler.py").write_text("def scheduler(): pass\n", encoding="utf-8")
    workspace_registry.add_root(db, root)
    ws_root = workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"])
    workspace_registry.scan_root(db, ws_root)
    routed = shell_router.route_input("/ scheduler")
    assert routed["kind"] == "prefix" and routed["intent"] == "search.files"
    cli_module._shell_dispatch(routed, False)


# ---------------------------------------------------------------- P1 workspace intelligence

def test_p1_insights_related_remotes_and_duplicates(db, tmp_path):
    a = _git_repo(tmp_path / "repoA", "https://github.com/Example/MyRepo.git")
    b = _git_repo(tmp_path / "repoB", "git@github.com:example/myrepo.git")
    workspace_registry.add_root(db, a)
    workspace_registry.add_root(db, b)
    for r in workspace_registry.list_roots(db):
        workspace_registry.scan_root(db, workspace_registry.find_root(db, r["short_id"]))
    res = workspace_intelligence.workspace_insights(db)
    assert res["deterministic"] is True
    assert any(g["remote"] == "github.com/example/myrepo" and len(g["labels"]) == 2
               for g in res["observed"]["related_groups"])
    assert res["observed"]["duplicates"]  # identical README.md in both roots
    assert "related_groups" in res["inferred"] or res["inferred"]


def test_p1_normalize_remote():
    assert workspace_intelligence.normalize_remote("https://github.com/Ex/Repo.git") == "github.com/ex/repo"
    assert workspace_intelligence.normalize_remote("git@github.com:Ex/Repo.git") == "github.com/ex/repo"


# ---------------------------------------------------------------- P2 discovery

def test_p2_discover_candidates_and_home_refusal(tmp_path):
    base = tmp_path / "projects"
    (base / "app1").mkdir(parents=True)
    (base / "app1" / "package.json").write_text("{}", encoding="utf-8")
    (base / "plain").mkdir()
    res = workspace_intelligence.discover_candidates(base)
    names = [c["name"] for c in res["candidates"]]
    assert "app1" in names and "plain" not in names
    assert res["candidates"][0]["purpose"]
    with pytest.raises(ValueError):
        workspace_intelligence.discover_candidates(Path.home())


def test_p2_cli_discover_json(tmp_path):
    base = tmp_path / "projs"
    (base / "svc").mkdir(parents=True)
    (base / "svc" / "pyproject.toml").write_text("[project]\nname='svc'\n", encoding="utf-8")
    out = runner.invoke(app, ["workspace", "discover", "--path", str(base), "--json"])
    assert out.exit_code == 0, out.stdout
    assert json.loads(out.stdout)["candidates"][0]["name"] == "svc"


# ---------------------------------------------------------------- P3 index quality / metadata

def test_p3_egg_info_excluded_and_dockerfile_classified(db, tmp_path):
    from app.models.workspace import WorkspaceArtifact

    root = tmp_path / "proj"
    (root / "pkg.egg-info").mkdir(parents=True)
    (root / "pkg.egg-info" / "PKG-INFO").write_text("x", encoding="utf-8")
    (root / "Dockerfile").write_text("FROM python:3.11\n", encoding="utf-8")
    (root / "README.md").write_text("docs", encoding="utf-8")
    workspace_registry.add_root(db, root)
    ws_root = workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"])
    workspace_registry.scan_root(db, ws_root)
    arts = {a.rel_path: a for a in db.query(WorkspaceArtifact).all()}
    assert not any("egg-info" in p for p in arts)
    assert arts["Dockerfile"].category == "infra" and arts["Dockerfile"].language == "docker"


def test_p3_optional_metadata_is_a_recommendation_not_degradation(db, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("x", encoding="utf-8")
    workspace_registry.add_root(db, root, kind="folder")
    wa = workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"])
    workspace_registry.scan_root(db, wa)
    doc = workspace_registry.workspace_doctor(db)
    checks = {c["name"]: c["state"] for c in doc["roots"][0]["checks"]}
    assert checks["metadata"] == "ready"


# ---------------------------------------------------------------- P4 daily brief

def test_p4_home_daily_brief_cli(db, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("x", encoding="utf-8")
    workspace_registry.add_root(db, root)
    res = runner.invoke(app, ["home", "--json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    for key in ("state", "current_project", "related_projects", "recent_changes", "pending",
                "diagnostics", "missions_active", "runtimes", "connect",
                "upcoming_maintenance", "recommended_actions", "sources"):
        assert key in data, key
    assert data["deterministic"] is True


# ---------------------------------------------------------------- P5 scheduler run-due

def test_p5_run_due_idempotent_and_paused(db, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "README.md").write_text("x", encoding="utf-8")
    workspace_registry.add_root(db, root)
    add = scheduler_service.create_schedule(db, kind="workspace.maintenance", interval_minutes=60)
    r1 = scheduler_service.run_due(db)
    assert len(r1["ran"]) == 1 and r1["ran"][0]["status"] == "completed"
    r2 = scheduler_service.run_due(db)
    assert r2["ran"] == []
    assert any(s["reason"] in ("not_due", "already_ran_period") for s in r2["skipped"])
    scheduler_service.pause_schedule(db, add["ref"])
    r3 = scheduler_service.run_due(db, now=datetime.utcnow() + timedelta(hours=5))
    assert any(s["reason"] == "paused" for s in r3["skipped"])


def test_p5_schedule_install_prints_only(db):
    add = scheduler_service.create_schedule(db, kind="workspace.rescan", interval_minutes=30)
    res = runner.invoke(app, ["schedule", "install", add["ref"], "--json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    assert data["installed"] is False
    assert "schtasks" in data["commands"]["windows_schtasks"]
