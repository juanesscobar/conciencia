"""v0.6.1 Developer Experience regression tests (DX-001 .. DX-012).

Covers: cross-platform path resolution, idempotent local bootstrap, resilient
doctor/status/health on empty/uninitialized databases, simulated provider
(zero API keys, zero external calls, $0) and the end-to-end simulated demo.
"""
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from app.db_bootstrap import (
    bootstrap_database,
    schema_status,
    STATE_NOT_INITIALIZED,
    STATE_READY,
)
from app.paths import normalize_database_url, resolve_database_url
from app.services import llm
from app.services.capability_readiness import provider_readiness
from cli import app

runner = CliRunner()
REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# DX-004: path / URL resolution
# ---------------------------------------------------------------------------

def test_relative_sqlite_url_resolves_against_base_dir(tmp_path):
    url = normalize_database_url("sqlite:///./backend/missioncontrol.db", base_dir=tmp_path)
    expected = (tmp_path / "backend" / "missioncontrol.db").resolve().as_posix()
    assert url == f"sqlite:///{expected}"
    assert "/backend/backend/" not in url


def test_windows_drive_sqlite_url_is_preserved(tmp_path):
    url = normalize_database_url("sqlite:///C:/Users/pc juan/mission-control/backend/missioncontrol.db")
    assert url == "sqlite:///C:/Users/pc juan/mission-control/backend/missioncontrol.db"


def test_relative_url_with_spaces_and_unicode(tmp_path):
    base = tmp_path / "Carpeta con espacios" / "señal"
    base.mkdir(parents=True)
    url = normalize_database_url("sqlite:///./datos.db", base_dir=base)
    assert "Carpeta con espacios" in url and "señal" in url
    assert url.endswith("datos.db")


def test_memory_sqlite_url_untouched():
    assert normalize_database_url("sqlite://") == "sqlite://"
    assert normalize_database_url("sqlite:///:memory:") == "sqlite:///:memory:"


def test_resolve_database_url_env_wins_over_local_mode(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./explicit.db")
    monkeypatch.setenv("CONCIENCIA_LOCAL_MODE", "1")
    url, source = resolve_database_url(base_dir=tmp_path)
    assert source == "env:DATABASE_URL"
    assert url.endswith("explicit.db")


def test_resolve_database_url_local_mode_uses_home_data_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("CONCIENCIA_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CONCIENCIA_LOCAL_MODE", "1")
    url, source = resolve_database_url()
    assert source == "env:CONCIENCIA_LOCAL_MODE"
    assert url.startswith("sqlite:///")
    assert "home" in url and url.endswith("conciencia.db")


# ---------------------------------------------------------------------------
# P0: unified, idempotent bootstrap
# ---------------------------------------------------------------------------

def _bootstrap(tmp_path, name="local.db"):
    url = "sqlite:///" + (tmp_path / name).as_posix()
    return url, bootstrap_database(url, base_dir=tmp_path)


def test_bootstrap_on_empty_sqlite_creates_schema(tmp_path):
    url, report = _bootstrap(tmp_path)
    assert report["ok"] is True
    assert report["schema_state"] == STATE_READY
    assert Path(report["db_path"]).is_file()

    con = sqlite3.connect(report["db_path"])
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    con.close()
    for expected in ("settings", "missions", "mission_runs", "agents", "workflows", "leads", "users"):
        assert expected in tables


def test_bootstrap_is_idempotent_and_preserves_data(tmp_path):
    url, first = _bootstrap(tmp_path)
    assert first["ok"] is True

    con = sqlite3.connect(first["db_path"])
    con.execute("insert into missions (id, name, objective, type, status, runtime) "
                "values ('m-1', 'keep-me', 'obj', 'research', 'draft', 'generic')")
    con.commit()
    con.close()

    _, second = _bootstrap(tmp_path)
    assert second["ok"] is True
    schema_step = next(s for s in second["steps"] if s["name"] == "schema")
    assert schema_step["created_tables"] == []  # nothing recreated

    agents_step = next(s for s in second["steps"] if s["name"] == "agents")
    assert len(agents_step["created"]) == 0  # no duplicates
    assert len(agents_step["updated"]) == agents_step["total"]

    con = sqlite3.connect(second["db_path"])
    rows = con.execute("select count(*) from missions where name='keep-me'").fetchone()[0]
    agent_rows = con.execute("select count(*) from agents").fetchone()[0]
    con.close()
    assert rows == 1
    assert agent_rows == agents_step["total"]


def test_bootstrap_configures_simulated_runtime_without_api_keys(tmp_path):
    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        os.environ.pop(key, None)
    _, report = _bootstrap(tmp_path)
    assert report["ok"] is True
    step = next(s for s in report["steps"] if s["name"] == "simulated_runtime")
    assert "LLM_PROVIDER=simulated" in step["changed"]

    con = sqlite3.connect(report["db_path"])
    value = con.execute("select value from settings where key='LLM_PROVIDER'").fetchone()[0]
    con.close()
    assert value == "simulated"


def test_bootstrap_creates_local_admin_once(tmp_path):
    _, first = _bootstrap(tmp_path)
    admin = first["created_admin"]
    assert admin and admin["created"] is True
    assert admin["username"] == "admin"
    assert admin["role"] == "ceo"
    assert len(admin["password"]) >= 12  # random, never a static default

    _, second = _bootstrap(tmp_path)
    assert second["created_admin"] is None  # never recreated / never resets password


def test_bootstrap_reports_actionable_error_on_unwritable_path(tmp_path):
    bad = "sqlite:///" + (tmp_path / "afile").as_posix() + "/nested.db"
    (tmp_path / "afile").write_text("not a directory", encoding="utf-8")
    report = bootstrap_database(bad, base_dir=tmp_path)
    assert report["ok"] is False
    assert report.get("error")


# ---------------------------------------------------------------------------
# P0: doctor / status / health on an uninitialized database (DX-005/006/007)
# ---------------------------------------------------------------------------

@pytest.fixture
def empty_sqlite_session(tmp_path, monkeypatch):
    """Point the CLI at an empty (no tables) SQLite file."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    import cli as cli_module

    db_file = tmp_path / "empty.db"
    engine = create_engine("sqlite:///" + db_file.as_posix(), connect_args={"check_same_thread": False})
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(cli_module, "_make_session", lambda: Session())
    return db_file


def test_doctor_does_not_crash_on_empty_db(empty_sqlite_session):
    res = runner.invoke(app, ["doctor", "--json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    assert data["state"] == "NOT_INITIALIZED"
    assert data["overall"] == "NOT_INITIALIZED"
    assert any("setup --local" in s for s in data["next_steps"])

    human = runner.invoke(app, ["doctor"])
    assert human.exit_code == 1
    assert "conciencia setup --local" in human.stdout
    assert "Traceback" not in human.stdout


def test_doctor_never_queries_missing_tables(empty_sqlite_session):
    """DX-007: the execution overview must not run against a missing schema."""
    res = runner.invoke(app, ["doctor", "--json"])
    data = json.loads(res.stdout)
    execution_check = next(c for c in data["core"] if c["name"] == "execution")
    assert execution_check["state"] == "not_initialized"
    assert data["execution"]["runtimes"] == []


def test_status_and_health_report_not_initialized(empty_sqlite_session):
    status = runner.invoke(app, ["status", "--json"])
    assert status.exit_code == 0, status.stdout
    assert json.loads(status.stdout)["state"] == "NOT_INITIALIZED"

    health = runner.invoke(app, ["health"])
    assert health.exit_code == 0, health.stdout
    assert "NOT_INITIALIZED" in health.stdout
    assert "conciencia setup --local" in health.stdout


def test_health_json_mode_is_stable(empty_sqlite_session):
    res = runner.invoke(app, ["health", "--json"])
    data = json.loads(res.stdout)
    assert set(data) >= {"state", "connected", "reason", "next_step"}


# ---------------------------------------------------------------------------
# P0: setup --local (CLI) is idempotent and works without API keys/Docker
# ---------------------------------------------------------------------------

def test_setup_local_cli_creates_workspace_and_is_idempotent(monkeypatch, tmp_path):
    home = tmp_path / "conciencia home"
    monkeypatch.setenv("CONCIENCIA_HOME", str(home))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CONCIENCIA_LOCAL_MODE", raising=False)

    first = runner.invoke(app, ["setup", "--local", "--json"])
    assert first.exit_code == 0, first.stdout
    report = json.loads(first.stdout)
    assert report["ok"] is True
    assert report["schema_state"] == STATE_READY
    assert Path(report["db_path"]).is_file()

    second = runner.invoke(app, ["setup", "--local", "--json"])
    assert second.exit_code == 0, second.stdout
    report2 = json.loads(second.stdout)
    schema_step = next(s for s in report2["steps"] if s["name"] == "schema")
    assert schema_step["created_tables"] == []

    human = runner.invoke(app, ["setup", "--local"])
    assert human.exit_code == 0, human.stdout
    assert "[OK] Database" in human.stdout
    assert "conciencia doctor" in human.stdout


# ---------------------------------------------------------------------------
# Simulated provider: zero API keys, zero external calls, $0
# ---------------------------------------------------------------------------

def test_simulated_provider_is_ready_without_api_keys(monkeypatch):
    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "LLM_PROVIDER", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    readiness = provider_readiness(provider="simulated", model="simulated-deterministic")
    assert readiness["state"] == "ready"
    assert readiness["credentials"] == "not_required"


def test_simulated_profile_overrides_agent_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "simulated")
    cfg = llm.get_config(provider="openrouter", model="deepseek/deepseek-chat")
    assert cfg["provider"] == "simulated"
    assert cfg["model"] == "simulated-deterministic"


def test_simulated_harness_call_is_offline_and_zero_cost(monkeypatch):
    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    from app.services.llm_harness import run_with_harness, HarnessConfig

    result = run_with_harness(
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "hola"}],
        HarnessConfig(provider="simulated", model="simulated-deterministic", api_key=""),
    )
    assert result.ok
    assert "[SIMULATED]" in result.output
    assert result.usage.cost_usd == 0.0


# ---------------------------------------------------------------------------
# P0: first simulated mission (conciencia demo)
# ---------------------------------------------------------------------------

def _seed_local_actor(db):
    from app.models.user import User
    from passlib.context import CryptContext

    db.add(User(
        email="admin@local.test", username="admin",
        hashed_password=CryptContext(schemes=["bcrypt"], deprecated="auto").hash("local-only"),
        display_name="Local Admin", role="ceo", is_active=True,
    ))
    db.commit()


def test_demo_requires_initialized_workspace(empty_sqlite_session):
    res = runner.invoke(app, ["demo"])
    assert res.exit_code == 1
    assert "conciencia setup --local" in res.stdout
    assert "Traceback" not in res.stdout


def test_demo_runs_simulated_mission_end_to_end(db, monkeypatch):
    from app.models.setting import Setting

    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    db.add(Setting(key="LLM_PROVIDER", value="simulated"))
    db.add(Setting(key="LLM_MODEL", value="simulated-deterministic"))
    db.commit()
    _seed_local_actor(db)
    from app.services.builtin_agents import seed_builtin_agents

    seed_builtin_agents(db)

    res = runner.invoke(app, ["demo", "--actor", "admin", "--json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    assert data["ok"] is True
    assert data["mission"]["status"] == "completed"
    assert data["approvals_processed"] == 1
    assert data["simulated_steps"] >= 1
    assert float(data["cost_usd"].get("total", 0) or 0) == 0.0
    assert data["audit_events"] > 0


# ---------------------------------------------------------------------------
# DX-001 / DX-008 / DX-009: packaging & compose hygiene
# ---------------------------------------------------------------------------

def test_pyproject_ships_app_package_and_version_061():
    text = (REPO_ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "0.7.0b1"' in text
    assert 'include = ["app*"]' in text  # DX-008: wheel must include app/*


def test_docker_compose_has_no_redacted_interpolation_placeholders():
    text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "***" not in text
    assert "${POSTGRES_" + "PASSWORD}@db:5432" in text
    assert "${REDIS_" + "PASSWORD}@redis:6379/0" in text


def test_quickstart_compose_requires_secret_and_has_no_tls():
    text = (REPO_ROOT / "docker-compose.quickstart.yml").read_text(encoding="utf-8")
    assert "SECRET_KEY:?" in text
    assert "443" not in text
    assert "certs" not in text
