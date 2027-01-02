"""P1 MCP server (stdio, read-only) + Phase E onboarding tests."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from app.database import SessionLocal as TestSessionFactory
from app.services import mcp_server, workspace_onboarding, workspace_registry
from cli import app

runner = CliRunner()
BACKEND = Path(__file__).resolve().parents[1]


def _call(method, params=None, msg_id=1):
    msg = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        msg["params"] = params
    return mcp_server.handle_message(msg, TestSessionFactory)


def _tool(name, arguments=None):
    return _call("tools/call", {"name": name, "arguments": arguments or {}})


def _payload(response):
    return json.loads(response["result"]["content"][0]["text"])


def _sample_project(root: Path) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({
        "name": "demo", "scripts": {"test": "jest", "build": "vite build"},
        "dependencies": {"react": "^18"}, "engines": {"node": ">=18"},
    }), encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nrequires-python = ">=3.11"\ndependencies = ["httpx>=0.27"]\n',
        encoding="utf-8")
    (root / ".env").write_text("SECRET=***", encoding="utf-8")
    (root / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")
    return root


# ---------------------------------------------------------------------------
# protocol
# ---------------------------------------------------------------------------

def test_initialize_and_capabilities():
    res = _call("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "t", "version": "1"}})
    result = res["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["capabilities"]["tools"]["listChanged"] is False
    assert result["serverInfo"]["name"] == "conciencia"
    assert "read-only" in result["instructions"].lower()


def test_initialize_falls_back_for_unknown_protocol_version():
    res = _call("initialize", {"protocolVersion": "1999-01-01"})
    assert res["result"]["protocolVersion"] == mcp_server.PROTOCOL_VERSION


def test_notifications_get_no_response():
    assert mcp_server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}, TestSessionFactory) is None


def test_tools_list_exposes_read_only_tools():
    res = _call("tools/list")
    tools = res["result"]["tools"]
    names = {t["name"] for t in tools}
    # Update 3.8 added daily_brief + device_status (both read-only) to the original ten.
    assert names == {"workspace_list", "workspace_search", "workspace_summary", "workspace_doctor",
                     "project_inventory", "runtime_status", "context_get", "mission_list",
                     "mission_inspect", "connection_status", "daily_brief", "device_status"}
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
        assert t["description"]


def test_unknown_method_and_unknown_tool_are_protocol_errors():
    assert _call("resources/list")["error"]["code"] == -32601
    err = _call("tools/call", {"name": "nope", "arguments": {}})
    assert err["error"]["code"] == -32602
    assert "Unknown tool" in err["error"]["message"]


def test_invalid_params_and_unexpected_arguments_are_tool_errors():
    bad = _call("tools/call", {"name": "workspace_search", "arguments": "nope"})
    assert bad["error"]["code"] == -32602
    res = _tool("workspace_list", {"bogus": 1})
    assert res["result"]["isError"] is True
    assert "unexpected argument" in _payload(res)["error"]


def test_workspace_search_requires_query_and_bounds_limit(db, tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    (folder / "a.txt").write_text("hello needle", encoding="utf-8")
    workspace_registry.add_root(db, folder)
    workspace_registry.scan_root(db, workspace_registry.find_root(db, workspace_registry.list_roots(db)[0]["short_id"]))

    missing = _tool("workspace_search", {})
    assert missing["result"]["isError"] is True
    ok = _tool("workspace_search", {"query": "needle", "limit": 999})
    assert ok["result"]["isError"] is False
    body = _payload(ok)
    assert body["count"] >= 1
    assert any(r["rel_path"] == "a.txt" for r in body["results"])


def test_serve_loop_writes_only_json_frames_to_stdout(db):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "method": "no-route-notification"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "runtime_status", "arguments": {}}},
    ]
    stdin = io.StringIO("\n".join(json.dumps(m) for m in messages) + "\n" + "not json\n")
    stdout = io.StringIO()
    code = mcp_server.serve(TestSessionFactory, stdin=stdin, stdout=stdout)
    assert code == 0
    frames = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    assert [f.get("id") for f in frames] == [1, 2, 3, None]
    assert frames[-1]["error"]["code"] == -32700  # parse error for the malformed line
    body = json.loads(frames[2]["result"]["content"][0]["text"])
    assert "overall" in body and "runtimes" in body


def test_tools_are_read_only(db, tmp_path):
    from sqlalchemy import func
    from sqlalchemy import select

    from app.models.context_pack import ContextPack
    from app.models.mission import Mission
    from app.models.project import Project
    from app.models.workspace import WorkspaceArtifact, WorkspaceRoot

    folder = tmp_path / "proj"
    _sample_project(folder)
    root = workspace_registry.add_root(db, folder)
    ws_root = workspace_registry.find_root(db, root["short_id"])
    workspace_registry.scan_root(db, ws_root)

    def counts():
        return {
            "roots": db.query(func.count(WorkspaceRoot.id)).scalar(),
            "artifacts": db.query(func.count(WorkspaceArtifact.id)).scalar(),
            "projects": db.query(func.count(Project.id)).scalar(),
            "missions": db.query(func.count(Mission.id)).scalar(),
            "packs": db.query(func.count(ContextPack.id)).scalar(),
        }

    before = counts()
    for name, args in [
        ("workspace_list", {}), ("workspace_search", {"query": "hello"}), ("workspace_summary", {}),
        ("workspace_doctor", {}), ("project_inventory", {}), ("runtime_status", {}),
        ("mission_list", {}), ("connection_status", {}),
    ]:
        res = _tool(name, args)
        assert res["result"]["isError"] is False, (name, res)
    assert counts() == before


def test_mission_list_and_inspect(db):
    from app.models.mission import Mission

    mission = Mission(name="MCP mission", objective="obj", type="research", status="draft")
    db.add(mission)
    db.commit()

    listed = _payload(_tool("mission_list"))
    refs = [m["ref"] for m in listed["missions"]]
    assert f"M-{str(mission.id)[:8]}" in refs

    inspected = _payload(_tool("mission_inspect", {"mission_id": f"M-{str(mission.id)[:8]}"}))
    assert inspected["id"] == str(mission.id)
    assert inspected["status"] == "draft"

    missing = _tool("mission_inspect", {"mission_id": "M-ffffffff"})
    assert missing["result"]["isError"] is True


def test_context_get_reads_stored_pack(db):
    from app.models.context_pack import ContextPack

    pack = ContextPack(title="Pack A", source="test", target="t", content={"k": "v"})
    db.add(pack)
    db.commit()
    got = _payload(_tool("context_get", {"pack_id": pack.id}))
    assert got["id"] == pack.id
    assert "Pack A" in got["rendered"] or got["title"] == "Pack A"
    missing = _tool("context_get", {"pack_id": "nope"})
    assert missing["result"]["isError"] is True


def test_mcp_serve_subprocess_smoke(tmp_path):
    """Runs `conciencia mcp serve` as a real subprocess with an isolated local profile."""
    home = tmp_path / "mcp home"
    env = {**__import__("os").environ, "CONCIENCIA_HOME": str(home), "PYTHONUTF8": "1",
           "PYTHONPATH": str(BACKEND), "DATABASE_URL": ""}
    setup = subprocess.run([sys.executable, str(BACKEND / "cli.py"), "setup", "--local", "--json"],
                           capture_output=True, text=True, env=env, timeout=180)
    assert setup.returncode == 0, setup.stdout + setup.stderr
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "workspace_list", "arguments": {}}},
    ]
    proc = subprocess.run(
        [sys.executable, str(BACKEND / "cli.py"), "mcp", "serve"],
        input="\n".join(json.dumps(m) for m in messages) + "\n",
        capture_output=True, text=True, env=env, timeout=180,
    )
    assert proc.returncode == 0, proc.stderr
    frames = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert [f["id"] for f in frames] == [1, 2, 3]
    assert frames[2]["result"]["isError"] is False
    assert "[conciencia-mcp] ready" in proc.stderr


# ---------------------------------------------------------------------------
# Phase E — onboarding report
# ---------------------------------------------------------------------------

def test_onboarding_report_is_read_only_and_structured(db, tmp_path):
    folder = _sample_project(tmp_path / "client app")
    before = sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))
    report = workspace_onboarding.build_onboarding_report(db, folder)
    after = sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))

    assert before == after  # nothing written to the project folder
    assert report["mode"] == "read-only"
    assert "node" in report["stack"]["stacks"]
    assert "python" in report["stack"]["stacks"]
    assert "package.json" in report["dependency_manifests"]["present"]
    assert "react" in report["dependency_manifests"]["dependencies"]["node"]
    assert report["dependency_manifests"]["requires"].get("python") == ">=3.11"
    assert report["test_build_instructions"]["executed"] is False
    assert any("test -> jest" in c for c in report["test_build_instructions"]["commands"])
    assert any(o["code"] == "env_present" for o in report["security_observations"])
    assert report["next_actions"]
    assert report["unavailable"]  # git facts unavailable / no .conciencia metadata


def test_onboarding_context_pack_and_cli(db, tmp_path):
    from app.models.context_pack import ContextPack

    folder = _sample_project(tmp_path / "client app")
    res = runner.invoke(app, ["workspace", "onboard", str(folder), "--json"])
    assert res.exit_code == 0, res.stdout
    payload = json.loads(res.stdout)
    assert payload["context_pack"]["id"]
    pack = db.query(ContextPack).filter(ContextPack.id == payload["context_pack"]["id"]).first()
    assert pack is not None and pack.target == "onboarding"

    md = workspace_onboarding.render_onboarding_markdown(payload)
    for heading in ("## Stack", "## Git", "## Dependency manifests", "## Architecture",
                    "## Test / build commands", "## Security observations", "## Next actions"):
        assert heading in md

    no_pack = runner.invoke(app, ["workspace", "onboard", str(folder), "--json", "--no-context-pack"])
    assert no_pack.exit_code == 0
    assert json.loads(no_pack.stdout)["context_pack"] is None


def test_onboarding_rejects_missing_path(db):
    with pytest.raises(ValueError):
        workspace_onboarding.build_onboarding_report(db, "no-such-path-xyz")
