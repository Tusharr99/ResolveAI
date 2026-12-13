"""Focused security tests covering auth, safe user listing, CORS, sandbox boundaries, and llm_override."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.database import db_session
from backend.app.errors import ToolSandboxError
from backend.app.main import app
from backend.app.tools.sandbox_tools import SandboxToolKit
from backend.tests.test_scenarios_e2e import AnalyticalWorkflowLLM


def test_users_endpoint_requires_auth_and_hides_secrets(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    unauth = api_client.get("/api/v1/users")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "UNAUTHORIZED"

    res = api_client.get("/api/v1/users", headers=auth_tokens["requester"])
    assert res.status_code == 200
    users = res.json()
    assert len(users) == 5
    for u in users:
        assert "api_token" not in u
        assert "password_hash" not in u
        assert set(u.keys()) == {
            "id",
            "username",
            "email",
            "full_name",
            "display_name",
            "role",
            "is_active",
            "created_at",
            "updated_at",
            "last_login_at",
        }


def test_rejects_unsigned_x_user_id_and_forged_or_expired_tokens(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unsigned X-User-Id spoofing attempt must fail with 401
    spoof = api_client.get("/api/v1/requests", headers={"X-User-Id": "USR-MGR"})
    assert spoof.status_code == 401
    assert spoof.json()["error"]["code"] == "UNAUTHORIZED"

    # Tampered Bearer token rejected
    valid_token = auth_tokens["manager"]["Authorization"].split(" ", 1)[1]
    forged_token = valid_token[:-4] + ("AAAA" if not valid_token.endswith("AAAA") else "BBBB")
    forged = api_client.get("/api/v1/requests", headers={"Authorization": f"Bearer {forged_token}"})
    assert forged.status_code == 401

    # Expired token rejected
    monkeypatch.setenv("RESOLVEAI_TOKEN_TTL_SECONDS", "-10")
    expired_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "manager01@gmail.com", "password": "Manager123!"},
    )
    assert expired_login.status_code == 200
    exp_tok = expired_login.json()["access_token"]
    exp_res = api_client.get("/api/v1/requests", headers={"Authorization": f"Bearer {exp_tok}"})
    assert exp_res.status_code == 401
    assert "expired" in exp_res.json()["error"]["message"].lower()


def test_cors_restricts_to_explicit_origins(api_client: TestClient) -> None:
    allowed = api_client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = api_client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://attacker.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None


def test_sandbox_tools_block_external_db_paths_flag_injection_and_secret_leakage(
    test_workspace: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-gemini-key")
    sample_dir = test_workspace["sample_dir"]

    with db_session(test_workspace["db_path"]) as session:
        tk = SandboxToolKit(session, sample_app_dir=sample_dir, actor_user_id="USR-DEV", actor_role="developer", actor_name="Developer 01")

        # External db_path pointing to ResolveAI's own DB or tmp DB outside sample_app must be blocked
        with pytest.raises(ToolSandboxError):
            tk.reproduce_issue(
                module_path="sample_app.services.dashboard",
                callable_name="get_collection_metrics",
                kwargs={"db_path": str(test_workspace["db_path"])},
            )

        with pytest.raises(ToolSandboxError):
            tk.reproduce_issue(
                module_path="sample_app.services.dashboard",
                callable_name="get_collection_metrics",
                kwargs={"db_path": "../backend/data/resolveai.db"},
            )

        # External policy_path blocked
        with pytest.raises(ToolSandboxError):
            tk.reproduce_issue(
                module_path="sample_app.services.dialer",
                callable_name="load_dialer_policy",
                kwargs={"policy_path": "../../.env"},
            )

        # Unexpected kwargs blocked
        with pytest.raises(ToolSandboxError):
            tk.reproduce_issue(
                module_path="sample_app.services.dashboard",
                callable_name="get_collection_metrics",
                kwargs={"evil_arg": "123"},
            )

        # Pytest CLI flag injection & outside-tests targets blocked
        with pytest.raises(ToolSandboxError):
            tk.run_project_tests(request_id="REQ-SEC", test_target="--help")

        with pytest.raises(ToolSandboxError):
            tk.run_project_tests(request_id="REQ-SEC", test_target="services/dashboard.py")

        # Traversal file_glob blocked
        with pytest.raises(ToolSandboxError):
            tk.search_codebase("SECRET", file_glob="../../backend/*.py")

        # SQLite ATTACH / load_extension blocked
        with pytest.raises(ToolSandboxError):
            tk.query_sample_db("SELECT 1; ATTACH DATABASE 'x.db' AS x")

        with pytest.raises(ToolSandboxError):
            tk.query_sample_db("SELECT load_extension('evil.dll')")


def test_llm_override_disabled_outside_test_mode(
    api_client: TestClient,
    auth_tokens: dict[str, dict[str, str]],
    test_workspace: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.state.llm_override = AnalyticalWorkflowLLM(test_workspace["sample_dir"])
    monkeypatch.setenv("RESOLVEAI_TEST_MODE", "0")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "")

    # Even with app.state.llm_override populated, non-test mode ignores it and invokes GeminiLLMProvider -> 503
    res = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Test override disabled",
            "description": "Verify llm_override cannot bypass Gemini outside test mode.",
            "auto_run": True,
        },
    )
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "GEMINI_API_UNAVAILABLE"
