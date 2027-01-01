import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from pathlib import Path

_test_tmp = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Temp" / "mission-control-tests"
# parents=True: on Linux CI ~/Temp does not exist -> without it conftest import
# fails with FileNotFoundError and pytest exits with code 4 (CI backend failure).
_test_tmp.mkdir(parents=True, exist_ok=True)
os.environ["TEMP"] = str(_test_tmp)
os.environ["TMP"] = str(_test_tmp)
os.environ["TMPDIR"] = str(_test_tmp)
tempfile.tempdir = str(_test_tmp)

_default_test_db = _test_tmp / "test.db"
SQLALCHEMY_DATABASE_URL = os.getenv("TEST_DATABASE_URL", f"sqlite:///{_default_test_db.as_posix()}")
os.environ["DATABASE_URL"] = SQLALCHEMY_DATABASE_URL

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.database import Base, get_db
from app.main import app
from app.services.auth import hash_password
from app.models import activity, agent, audit, connection, context_pack, cost_record, decision, deliverable, execution, harness, metric, mission, policy, project, setting, sprint, signal, task, task_dependency, team, user, user_memory, workflow
import cli as cli_module

# A single in-memory connection is stable on Windows and is shared by the API,
# CLI and direct ORM fixtures for the duration of each test.
engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
cli_module._make_session = lambda: TestingSessionLocal()

# Routers/helpers that call `SessionLocal()` directly (costs, traces, policies,
# settings, …) imported the sessionmaker from app.database. Re-bind it to the
# same in-memory engine used by the get_db override, otherwise those endpoints
# hit the on-disk DB created at import time (which has no schema in tests).
from app import database as _app_database  # noqa: E402

_app_database.SessionLocal.configure(bind=engine)


@pytest.fixture(autouse=True)
def setup_db():
    from app.services.workspace_semantic import reset_workspace_backend

    reset_workspace_backend()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    reset_workspace_backend()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def auth_token(client):
    """Register a test user and return JWT token"""
    client.post("/api/v1/auth/register", json={
        "email": "test@test.com",
        "username": "testuser",
        "password": "test123",
        "display_name": "Test User",
    })
    res = client.post("/api/v1/auth/login", json={
        "username": "testuser",
        "password": "test123",
    })
    return res.json()["access_token"]


@pytest.fixture
def auth_headers(auth_token):
    return {"Authorization": f"Bearer {auth_token}"}


@pytest.fixture
def approver_headers(client):
    """Registered user promoted to an approver role (G1 RBAC: admin/owner/ceo).

    Approval endpoints now require an authenticated actor with approver authority,
    so approval tests use this fixture instead of the default (member) test user.
    """
    client.post("/api/v1/auth/register", json={
        "email": "approver@test.com",
        "username": "approver",
        "password": "test123",
        "display_name": "Approver",
    })
    from app.models.user import User

    s = TestingSessionLocal()
    try:
        user = s.query(User).filter(User.username == "approver").first()
        if user is not None:
            user.role = "admin"
            s.commit()
    finally:
        s.close()
    res = client.post("/api/v1/auth/login", json={
        "username": "approver",
        "password": "test123",
    })
    return {"Authorization": f"Bearer {res.json()['access_token']}"}
