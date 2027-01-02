"""v0.7.0 regression tests: IW-001..IW-006 (shell router, monorepo detection, project git, version),
and incremental index behaviour (Phase B)."""

import json
import subprocess

import pytest
from typer.testing import CliRunner

from app.services import shell_router, workspace_registry
from cli import app

runner = CliRunner()


def _call(raw):
    return shell_router.route_prefix_runtime(raw)


# ---------------------------------------------------------------------------
# IW-001 / IW-002 — `@` handling in the shell
# ---------------------------------------------------------------------------

def test_iw001_at_sign_never_raises_keyerror():
    for raw in ("@", "@ ", "@   "):
        payload = _call(raw)
        assert payload["status"] == "needs_input"
        assert "next" in payload  # KeyError: 'next' regression
        assert "message" in payload


def test_iw002_invalid_runtime_token_is_not_routeable():
    for raw in ("@}", "@{}", "@%%%", "@@", "@123"):
        payload = _call(raw)
        assert payload["status"] == "invalid", raw
        assert "next" in payload
        assert "not a known runtime" in payload["message"]

        routed = shell_router.route_input(raw)
        assert routed["kind"] == "unsupported"
        assert routed["intent"] == "runtime.route"


def test_valid_runtime_route_is_proposed_not_executed():
    r = shell_router.route_input("@codex inspect frontend")
    assert r["kind"] == "prefix"
    assert r["intent"] == "runtime.route"
    assert r["args"] == {"runtime": "codex", "task": "inspect frontend"}
    assert "no direct shell execution" in r["message"]


# ---------------------------------------------------------------------------
# IW-003 — simple natural queries in ES / EN / PT
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,intent", [
    ("lista de proyectos", "projects.list"),
    ("list my projects", "projects.list"),
    ("mostrar projetos", "projects.list"),
    ("mostrar archivos recientes", "files.recent"),
    ("recent files", "files.recent"),
    ("buscar needle en el codigo", "search.files"),
    ("search needle", "search.files"),
    ("procurar agulha", "search.files"),
    ("resumen del workspace", "workspace.summary"),
    ("workspace summary", "workspace.summary"),
    ("resumo do workspace", "workspace.summary"),
    ("diagnostica el proyecto", "projects.diagnose"),
    ("diagnose the project", "projects.diagnose"),
    ("cambios recientes", "changes.recent"),
    ("estado de agentes", "agents.status"),
    ("agent status", "agents.status"),
    ("misiones pendientes", "missions.pending"),
    ("pending missions", "missions.pending"),
    ("costos", "costs.summary"),
    ("costs summary", "costs.summary"),
    ("que necesita atencion", "attention.list"),
    ("needs attention", "attention.list"),
    ("ayuda", "help"),
])
def test_simple_natural_queries_are_recognized(text, intent):
    r = shell_router.route_input(text)
    assert r["kind"] == "intent", (text, r)
    assert r["intent"] == intent
    assert r["command"]


def test_unknown_text_is_ambiguous_with_suggestions_not_crash():
    r = shell_router.route_input("zxqvblorpt")
    assert r["kind"] == "ambiguous"
    assert r["suggestions"]


def test_authorization_and_ai_requests_are_separated():
    r = shell_router.route_input("aprueba la mision pendiente")
    assert r["kind"] == "requires_authorization"
    r2 = shell_router.route_input("explicame este codigo")
    assert r2["kind"] == "requires_ai"


def test_prefixes_dispatch_contracts():
    assert shell_router.route_input("?")["intent"] == "help"
    assert shell_router.route_input("!")["intent"] == "attention.list"
    assert shell_router.route_input("/ needle")["args"]["query"] == "needle"
    assert shell_router.route_input("/")["kind"] == "ambiguous"
    assert shell_router.route_input("> auditar el modulo")["args"]["query"] == "auditar el modulo"
    assert shell_router.route_input(">")["kind"] == "ambiguous"
    assert shell_router.route_input("")["kind"] == "empty"
    assert shell_router.route_input("q")["intent"] == "shell.quit"


def test_router_contract_is_typed_and_versioned():
    r = shell_router.route_input("proyectos")
    assert {"version", "kind", "prefix", "intent", "args", "language", "message", "suggestions", "command"} <= set(r)
    assert r["version"] == shell_router.CONTRACT_VERSION


# ---------------------------------------------------------------------------
# IW-004 — monorepo / nested stack detection
# ---------------------------------------------------------------------------

def test_iw004_monorepo_nested_stacks_detected(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "services" / "api").mkdir(parents=True)
    (tmp_path / "services" / "api" / "pyproject.toml").write_text("[project]\nname='api'\n", encoding="utf-8")
    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "apps" / "web" / "tsconfig.json").write_text("{}", encoding="utf-8")
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "package.json").write_text("{}", encoding="utf-8")

    stack = workspace_registry.detect_stack(tmp_path)
    assert {"node", "python", "typescript"} <= set(stack["stacks"])
    dirs = {p["dir"] for p in stack["projects"]}
    assert "." in dirs
    assert "services/api" in dirs
    assert "apps/web" in dirs
    assert stack["nested_projects"] >= 2
    assert not any("node_modules" in d for d in dirs)


# ---------------------------------------------------------------------------
# IW-005 — git metadata in project list
# ---------------------------------------------------------------------------

def test_iw005_project_list_includes_git_metadata(db, tmp_path):
    folder = tmp_path / "git project"
    folder.mkdir()
    (folder / "README.md").write_text("# demo\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(folder), capture_output=True)
    workspace_registry.add_root(db, folder, kind="project")

    res = runner.invoke(app, ["project", "list", "--json"])
    assert res.exit_code == 0, res.stdout
    rows = json.loads(res.stdout)
    row = next(r for r in rows if r["name"] == "git project")
    assert row["git"] is not None
    assert row["git"]["is_repo"] is True
    assert row["git"]["branch"]  # branch name present even before the first commit


# ---------------------------------------------------------------------------
# IW-006 — version coherence
# ---------------------------------------------------------------------------

def test_iw006_version_is_coherent_070():
    from pathlib import Path
    import cli as cli_module

    backend = Path(__file__).resolve().parents[1]
    assert cli_module.CLI_VERSION == "0.7.0b1"
    pyproject = (backend / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "0.7.0b1"' in pyproject
    res = runner.invoke(app, ["--version"])
    assert "0.7.0" in res.stdout


# ---------------------------------------------------------------------------
# Phase B — incremental index correctness
# ---------------------------------------------------------------------------

def test_incremental_scan_reuses_unchanged_and_tracks_changes(db, tmp_path):
    import os
    import time
    from app.models.workspace import WorkspaceArtifact

    folder = tmp_path / "proj"
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "a.py").write_text("alpha needle\n", encoding="utf-8")
    (folder / "removed.py").write_text("to be removed\n", encoding="utf-8")
    (folder / "README.md").write_text("# readme\n", encoding="utf-8")

    root = workspace_registry.add_root(db, folder)
    ws_root = workspace_registry.find_root(db, root["short_id"])
    first = workspace_registry.scan_root(db, ws_root)
    assert first["new"] == 3 and first["reused"] == 0

    second = workspace_registry.scan_root(db, ws_root)
    assert second["reused"] == 3
    assert second["new"] == 0 and second["updated"] == 0 and second["removed"] == 0

    # modify one, add one, delete one
    (folder / "src" / "a.py").write_text("beta updated needle\n", encoding="utf-8")
    newer = (folder / "src" / "a.py").stat().st_mtime + 5
    os.utime(folder / "src" / "a.py", (newer, newer))
    (folder / "new.py").write_text("fresh file\n", encoding="utf-8")
    (folder / "removed.py").unlink()
    time.sleep(0.01)

    third = workspace_registry.scan_root(db, ws_root)
    assert third["updated"] == 1
    assert third["new"] == 1
    assert third["removed"] == 1
    assert third["reused"] == 1

    paths = {a.rel_path for a in db.query(WorkspaceArtifact).all()}
    assert paths == {"src/a.py", "README.md", "new.py"}
    # search reflects changed content and removals
    assert workspace_registry.search(db, "beta")["count"] >= 1
    assert workspace_registry.search(db, "alpha")["count"] == 0
    assert workspace_registry.search(db, "to be removed")["count"] == 0


# ---------------------------------------------------------------------------
# Semantic fix: files.recent must return recent files (not a summary)
# ---------------------------------------------------------------------------

def test_files_recent_intent_returns_recent_files(db, tmp_path):
    import os
    import time

    folder = tmp_path / "recent"
    folder.mkdir()
    old = folder / "old.md"
    old.write_text("old", encoding="utf-8")
    older = time.time() - 5000
    os.utime(old, (older, older))
    new = folder / "new.md"
    new.write_text("new", encoding="utf-8")
    workspace_registry.add_root(db, folder)
    root = workspace_registry.list_roots(db)[0]
    workspace_registry.scan_root(db, workspace_registry.find_root(db, root["short_id"]))

    res = workspace_registry.recent_artifacts(db, limit=5)
    assert res["count"] == 2
    assert res["items"][0]["rel_path"] == "new.md"  # most recently modified first

    routed = shell_router.route_input("archivos recientes")
    assert routed["intent"] == "files.recent"
    assert "workspace recent" in routed["command"]

    cli_res = runner.invoke(app, ["workspace", "recent", "--json", "--limit", "1"])
    assert cli_res.exit_code == 0, cli_res.stdout
    payload = json.loads(cli_res.stdout)
    assert payload["count"] == 1
    assert payload["items"][0]["rel_path"] == "new.md"
