"""Intelligent Workspace P0 tests: authorized roots, inventory, search, diagnosis, summary,
and the consistency fixes (init<->project list, pending work, deliverable, actor-first approve)."""

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from app.models.project import Project
from app.models.setting import Setting
from app.models.workspace import WorkspaceArtifact, WorkspaceRoot
from app.services import workspace_registry, work_service
from cli import app

runner = CliRunner()


def _repo(root: Path) -> Path:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "node_modules" / "pkg").mkdir(parents=True, exist_ok=True)
    import subprocess

    subprocess.run(["git", "init", "-q"], cwd=str(root), capture_output=True)
    (root / "README.md").write_text("# Demo\nsearchable readme line\n", encoding="utf-8")
    (root / "src" / "app.py").write_text("def find(query):\n    return 'needle in haystack '\n", encoding="utf-8")
    (root / "tests" / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (root / "package.json").write_text('{"name": "demo"}', encoding="utf-8")
    (root / "node_modules" / "pkg" / "index.js").write_text("console.log('ignored')", encoding="utf-8")
    (root / ".env").write_text("SECRET=***", encoding="utf-8")
    (root / "server.pem").write_text("-----BEGIN " + "PRIVATE KEY-----", encoding="utf-8")
    return root


# ---------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------

def test_add_root_registers_project_and_is_idempotent(db, tmp_path):
    folder = _repo(tmp_path / "mi proyecto")
    first = workspace_registry.add_root(db, folder, kind="project")
    assert first["existing"] is False
    assert first["project"] == "mi proyecto"
    assert db.query(Project).filter(Project.name == "mi proyecto").count() == 1

    second = workspace_registry.add_root(db, folder, kind="project")
    assert second["existing"] is True
    assert second["id"] == first["id"]
    assert db.query(WorkspaceRoot).count() == 1


def test_add_root_refuses_home_and_missing_paths(db):
    with pytest.raises(ValueError):
        workspace_registry.add_root(db, Path.home())
    with pytest.raises(ValueError):
        workspace_registry.add_root(db, Path.home().anchor or "/")
    with pytest.raises(ValueError):
        workspace_registry.add_root(db, Path("no-such-directory-xyz"))


# ---------------------------------------------------------------------------
# scan / inventory
# ---------------------------------------------------------------------------

def test_scan_indexes_files_and_skips_excluded_and_secrets(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    stats = workspace_registry.scan_root(db, workspace_registry.find_root(db, root["id"]))

    assert stats["files"] == 4  # README, app.py, test_app.py, package.json
    assert stats["skipped_secret"] >= 2  # .env + server.pem
    assert stats["skipped_excluded"] >= 2  # node_modules + .git
    assert stats["truncated"] is False

    paths = {a.rel_path for a in db.query(WorkspaceArtifact).all()}
    assert paths == {"README.md", "src/app.py", "tests/test_app.py", "package.json"}

    by_path = {a.rel_path: a for a in db.query(WorkspaceArtifact).all()}
    assert by_path["src/app.py"].category == "code"
    assert by_path["src/app.py"].language == "python"
    assert by_path["tests/test_app.py"].category == "test"
    assert by_path["README.md"].category == "docs"
    assert by_path["src/app.py"].sha256 and len(by_path["src/app.py"].sha256) == 64
    assert "needle in haystack" in (by_path["src/app.py"].content_excerpt or "")


def test_scan_respects_max_files_limit(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    for i in range(10):
        (folder / f"extra_{i}.txt").write_text(f"file {i}", encoding="utf-8")
    root = workspace_registry.add_root(db, folder)
    stats = workspace_registry.scan_root(db, workspace_registry.find_root(db, root["id"]), max_files=3)
    assert stats["files"] == 3
    assert stats["truncated"] is True


def test_scan_is_idempotent(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    ws_root = workspace_registry.find_root(db, root["id"])
    workspace_registry.scan_root(db, ws_root)
    workspace_registry.scan_root(db, ws_root)
    assert db.query(WorkspaceArtifact).count() == 4


def test_project_inventory_aggregates(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    workspace_registry.scan_root(db, workspace_registry.find_root(db, root["id"]))
    inv = workspace_registry.project_inventory(db)
    assert inv["totals"]["files"] == 4
    assert inv["by_category"].get("code", 0) >= 1
    assert inv["by_language"].get("python", 0) >= 2


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------

def test_search_finds_content_and_path(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    workspace_registry.scan_root(db, workspace_registry.find_root(db, root["id"]))

    res = workspace_registry.search(db, "needle")
    assert res["count"] >= 1
    assert any(r["rel_path"] == "src/app.py" for r in res["results"])

    by_path = workspace_registry.search(db, "README")
    assert any(r["rel_path"] == "README.md" for r in by_path["results"])


def test_search_is_safe_with_quotes_and_operators(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    workspace_registry.scan_root(db, workspace_registry.find_root(db, root["id"]))
    for q in ['"quoted"', "a AND b", "'; DROP TABLE workspace_artifacts; --", "OR OR"]:
        res = workspace_registry.search(db, q)
        assert isinstance(res["results"], list)
    assert db.query(WorkspaceArtifact).count() == 4


def test_revoked_root_is_not_searchable(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    workspace_registry.scan_root(db, workspace_registry.find_root(db, root["id"]))
    assert workspace_registry.search(db, "needle")["count"] >= 1

    revoked = workspace_registry.revoke_root(db, root["short_id"])
    assert revoked["active"] is False
    assert revoked["indexed_removed"] == 4
    assert db.query(WorkspaceArtifact).count() == 0
    assert workspace_registry.search(db, "needle")["count"] == 0
    assert workspace_registry.list_roots(db) == []


# ---------------------------------------------------------------------------
# doctor / summary
# ---------------------------------------------------------------------------

def test_doctor_states_and_summary_sections(db, tmp_path):
    folder = _repo(tmp_path / "proj")
    root = workspace_registry.add_root(db, folder)
    ws_root = workspace_registry.find_root(db, root["id"])

    before = workspace_registry.workspace_doctor(db, root["short_id"])
    names = {c["name"]: c["state"] for c in before["roots"][0]["checks"]}
    assert names["path"] == "ready"
    assert names["index"] == "not_initialized"  # honest: index not built yet
    assert before["state"] == "DEGRADED"

    workspace_registry.scan_root(db, ws_root)
    (folder / ".conciencia").mkdir()
    (folder / ".conciencia" / "project.yaml").write_text("name: proj\n", encoding="utf-8")
    after = workspace_registry.workspace_doctor(db, root["short_id"])
    checks = {c["name"]: c["state"] for c in after["roots"][0]["checks"]}
    assert checks["index"] == "ready"
    assert checks["metadata"] == "ready"
    assert after["state"] == "READY"

    summary = workspace_registry.workspace_summary(db)
    assert set(summary) >= {"observed", "inferred", "unavailable", "sources"}
    assert summary["observed"]["roots"][0]["indexed_artifacts"] == 4
    assert any("inferred" in line.lower() or "stack" in line.lower() for line in summary["inferred"])
    assert any(s["kind"] == "filesystem" for s in summary["sources"])


def test_workspace_doctor_without_roots_is_not_initialized(db):
    report = workspace_registry.workspace_doctor(db)
    assert report["state"] == "NOT_INITIALIZED"
    assert report["next_steps"]


# ---------------------------------------------------------------------------
# CLI: workspace commands + init registration (P0 consistency fixes)
# ---------------------------------------------------------------------------

def test_cli_workspace_add_scan_search_flow(db, tmp_path):
    folder = _repo(tmp_path / "cli proj")
    added = runner.invoke(app, ["workspace", "add", str(folder), "--json"])
    assert added.exit_code == 0, added.stdout
    data = json.loads(added.stdout)
    assert data["project"] == "cli proj"

    scanned = runner.invoke(app, ["workspace", "scan", "--json"])
    assert scanned.exit_code == 0, scanned.stdout
    assert json.loads(scanned.stdout)["roots"][0]["files"] == 4

    found = runner.invoke(app, ["workspace", "search", "needle", "--json"])
    assert found.exit_code == 0, found.stdout
    assert json.loads(found.stdout)["count"] >= 1


def test_cli_init_registers_project_so_project_list_is_not_empty(db, tmp_path):
    folder = tmp_path / "init project"
    folder.mkdir()
    res = runner.invoke(app, ["init", str(folder), "--json"])
    assert res.exit_code == 0, res.stdout
    payload = json.loads(res.stdout)
    assert payload["workspace_root"]["id"]
    assert payload["workspace_root"]["project"] == "init project"

    listed = runner.invoke(app, ["project", "list", "--json"])
    assert listed.exit_code == 0, listed.stdout
    assert "init project" in listed.stdout


def _seed_single_gate_mission(db):
    from app.models.mission import Mission, MissionRun
    from app.models.workflow import Workflow, WorkflowRun

    workflow = Workflow(name="Approval workflow", definition=[{"name": "gate", "approval": True}], status="paused")
    db.add(workflow)
    db.commit()
    mission = Mission(name="Approval mission", objective="Approve the next gate",
                      status="waiting_approval", workflow_id=workflow.id)
    db.add(mission)
    db.commit()
    wf_run = WorkflowRun(workflow_id=workflow.id, status="paused", current_step=0,
                         step_results=[{"step_index": 0, "step_name": "gate", "status": "waiting_approval",
                                        "approval_token": "token-0"}])
    db.add(wf_run)
    db.commit()
    db.add(MissionRun(mission_id=mission.id, workflow_run_id=wf_run.id, status="waiting_approval"))
    db.commit()
    return mission


def test_approve_validates_actor_before_prompting(db):
    mission = _seed_single_gate_mission(db)
    res = runner.invoke(app, ["approve", f"M-{str(mission.id)[:8]}"], env={"CONCIENCIA_ACTOR": ""})
    assert res.exit_code == 1, res.stdout
    assert "--actor" in res.stdout
    assert "Approve?" not in res.stdout


# ---------------------------------------------------------------------------
# summary consistency (I03): completed missions are not pending work; dedupe
# ---------------------------------------------------------------------------

def test_summarize_work_does_not_report_completed_missions_as_pending(db):
    from app.models.mission import Mission

    done = Mission(name="done mission", objective="obj done", type="research", status="completed")
    draft = Mission(name="draft mission", objective="obj draft", type="research", status="draft")
    db.add_all([done, draft])
    db.commit()

    summary = work_service.summarize_work(db)
    joined_pending = " | ".join(summary["pending_work"])
    assert "draft mission" in joined_pending
    assert "done mission" not in joined_pending
    assert "coverage_scope" in summary
    # no duplicated lines in the reported sections
    for key in ("pending_work", "major_accomplishments", "features_changes"):
        assert len(summary[key]) == len(set(summary[key]))


def test_demo_persists_verifiable_deliverable_and_outcome(db, monkeypatch):
    from app.models.deliverable import Deliverable
    from app.services.builtin_agents import seed_builtin_agents
    from passlib.context import CryptContext
    from app.models.user import User

    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    db.add(Setting(key="LLM_PROVIDER", value="simulated"))
    db.add(Setting(key="LLM_MODEL", value="simulated-deterministic"))
    db.add(User(
        email="admin@local.test", username="admin",
        hashed_password=CryptContext(schemes=["bcrypt"], deprecated="auto").hash("local-only"),
        display_name="Local Admin", role="ceo", is_active=True,
    ))
    db.commit()
    seed_builtin_agents(db)

    res = runner.invoke(app, ["demo", "--actor", "admin", "--json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    assert data["ok"] is True
    assert data["deliverable"]["digest"].startswith("sha256:")

    deliverable = db.query(Deliverable).first()
    assert deliverable is not None
    assert deliverable.external_id == data["deliverable"]["external_id"]

    from app.models.mission import Mission

    mission = db.query(Mission).first()
    assert mission.outcome and mission.outcome.get("digest", "").startswith("sha256:")
    assert mission.evidence_ids  # deliverable linked as evidence
