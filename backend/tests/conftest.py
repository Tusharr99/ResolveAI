"""Shared pytest fixtures for ResolveAI SQLAlchemy backend tests."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from backend.app import config as app_config
from backend.app.database import _ENGINES, db_session, init_db
from backend.app.main import app
from backend.app.services.seed import seed_defaults
from sample_app.data.seed_sample_db import seed_database, seed_logs


def login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def test_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    _ENGINES.clear()
    db_path = tmp_path / "resolveai_test.db"
    sample_copy = tmp_path / "sample_app"
    shutil.copytree(
        Path("sample_app"),
        sample_copy,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
    )
    seed_database(sample_copy / "data" / "collections.db")
    seed_logs(sample_copy / "logs" / "app.log")

    monkeypatch.setenv("RESOLVEAI_DB_PATH", str(db_path))
    monkeypatch.setenv("SAMPLE_APP_DIR", str(sample_copy))
    monkeypatch.setenv("RESOLVEAI_AUTH_SECRET", "test-only-ephemeral-signing-secret")
    monkeypatch.setenv("RESOLVEAI_TEST_MODE", "1")
    monkeypatch.setattr(app_config, "ENV_FILE", tmp_path / ".env")

    init_db(db_path)
    with db_session(db_path) as session:
        seed_defaults(session)

    return {"db_path": db_path, "sample_dir": sample_copy, "tmp_path": tmp_path}


@pytest.fixture()
def api_client(test_workspace: dict[str, Path]) -> Iterator[TestClient]:
    app.state.llm_override = None
    with TestClient(app) as client:
        yield client
    app.state.llm_override = None


@pytest.fixture()
def auth_tokens(api_client: TestClient) -> dict[str, dict[str, str]]:
    return {
        "requester": login_headers(api_client, "requester01@gmail.com", "Requester123!"),
        "requester2": login_headers(api_client, "requester02@gmail.com", "Requester123!"),
        "developer": login_headers(api_client, "developer01@gmail.com", "Developer123!"),
        "manager": login_headers(api_client, "manager01@gmail.com", "Manager123!"),
        "admin": login_headers(api_client, "admin01@gmail.com", "Admin123!"),
    }
