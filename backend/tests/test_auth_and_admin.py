"""Comprehensive tests for email+password auth, public registration, 4-role RBAC, Admin CRUD, and legacy DB migration."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.database import _ENGINES, db_session, init_db, utc_now_iso
from backend.app.models import AuditLog, RequestRecord, User
from backend.app.services.auth import hash_password
from backend.app.services.seed import seed_defaults
from backend.tests.conftest import login_headers


def test_public_registration_rules_and_multiple_requesters(api_client: TestClient) -> None:
    # Public users can register multiple requester accounts
    for idx in (1, 2, 3):
        res = api_client.post(
            "/api/v1/auth/register",
            json={
                "full_name": f"External Requester {idx}",
                "email": f"external.req{idx}@example.com",
                "password": "StrongReq!2026",
                "confirm_password": "StrongReq!2026",
            },
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["user"]["role"] == "requester"
        assert data["user"]["email"] == f"external.req{idx}@example.com"
        assert data["user"]["is_active"] is True
        assert "api_token" not in data["user"]

        hdr = login_headers(api_client, f"external.req{idx}@example.com", "StrongReq!2026")
        me = api_client.get("/api/v1/auth/me", headers=hdr)
        assert me.status_code == 200
        assert me.json()["email"] == f"external.req{idx}@example.com"

    # Duplicate email (case-insensitive) rejected with 409
    dup = api_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Duplicate Requester",
            "email": "EXTERNAL.REQ1@example.com",
            "password": "StrongReq!2026",
            "confirm_password": "StrongReq!2026",
        },
    )
    assert dup.status_code == 409

    # Invalid email rejected with 422
    bad_email = api_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Bad Email",
            "email": "not-an-email",
            "password": "StrongReq!2026",
            "confirm_password": "StrongReq!2026",
        },
    )
    assert bad_email.status_code == 422

    # Weak password rejected with 422
    weak_pw = api_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Weak Pw",
            "email": "weakpw@example.com",
            "password": "password",
            "confirm_password": "password",
        },
    )
    assert weak_pw.status_code == 422

    # Password confirmation mismatch rejected with 422
    mismatch = api_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Mismatch Pw",
            "email": "mismatch@example.com",
            "password": "StrongReq!2026",
            "confirm_password": "Different!2026",
        },
    )
    assert mismatch.status_code == 422

    # Public registration cannot self-assign elevated roles
    for elevated_role in ("developer", "manager", "admin"):
        attempt = api_client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "Escalation Attempt",
                "email": f"escalate.{elevated_role}@example.com",
                "password": "StrongReq!2026",
                "confirm_password": "StrongReq!2026",
                "role": elevated_role,
            },
        )
        assert attempt.status_code == 403
        assert attempt.json()["error"]["code"] == "FORBIDDEN"


def test_email_authentication_and_token_rejection(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Correct email + password succeeds and sets last_login_at
    ok = api_client.post(
        "/api/v1/auth/login",
        json={"email": "requester01@gmail.com", "password": "Requester123!"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == "requester01@gmail.com"
    assert ok.json()["user"]["last_login_at"] is not None

    # Wrong password rejected with 401
    bad_pw = api_client.post(
        "/api/v1/auth/login",
        json={"email": "requester01@gmail.com", "password": "WrongPassword!9"},
    )
    assert bad_pw.status_code == 401

    # Invalid/malformed token rejected with 401
    bad_tok = api_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.token.here"})
    assert bad_tok.status_code == 401

    # Expired token rejected with 401
    monkeypatch.setenv("RESOLVEAI_TOKEN_TTL_SECONDS", "-5")
    exp = api_client.post(
        "/api/v1/auth/login",
        json={"email": "developer01@gmail.com", "password": "Developer123!"},
    )
    assert exp.status_code == 200
    exp_res = api_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {exp.json()['access_token']}"})
    assert exp_res.status_code == 401

    # Restore TTL and deactivate requester02 -> login and existing token rejected
    monkeypatch.setenv("RESOLVEAI_TOKEN_TTL_SECONDS", "28800")
    req2_tok = auth_tokens["requester2"]
    deact = api_client.patch(
        "/api/v1/admin/users/USR-REQ-2/status",
        headers=auth_tokens["admin"],
        json={"is_active": False},
    )
    assert deact.status_code == 200

    assert api_client.get("/api/v1/auth/me", headers=req2_tok).status_code == 401
    inactive_login = api_client.post(
        "/api/v1/auth/login",
        json={"email": "requester02@gmail.com", "password": "Requester123!"},
    )
    assert inactive_login.status_code == 401


def test_four_role_rbac_and_requester_isolation(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    # Seed demo data first (when requests table is empty) so approvals exist, then test requester isolation
    seed_res = api_client.post("/api/v1/demo/seed", headers=auth_tokens["developer"])
    assert seed_res.status_code == 200
    assert seed_res.json()["created_requests"] >= 1
    all_reqs = api_client.get("/api/v1/requests", headers=auth_tokens["developer"]).json()
    apr_id = None
    for item in all_reqs:
        bundle = api_client.get(f"/api/v1/requests/{item['id']}", headers=auth_tokens["developer"]).json()
        if bundle["approvals"]:
            apr_id = bundle["approvals"][0]["id"]
            break
    assert apr_id is not None

    # Requester 01 creates a request
    r1 = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Req1 private intake",
            "description": "Only Requester 01 and staff should see this request.",
            "auto_run": False,
        },
    )
    assert r1.status_code == 201
    req_id = r1.json()["request"]["id"]

    # Requester 02 cannot view, message, follow-up, or reopen Requester 01's request
    assert api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["requester2"]).status_code == 403
    assert (
        api_client.post(
            f"/api/v1/requests/{req_id}/messages",
            headers=auth_tokens["requester2"],
            json={"content": "Unauthorized read/write", "run_agent": False},
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/requests/{req_id}/follow-up",
            headers=auth_tokens["requester2"],
            json={"content": "Unauthorized follow-up", "run_agent": False},
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/requests/{req_id}/reopen",
            headers=auth_tokens["requester2"],
            json={"reason": "Unauthorized reopen", "run_agent": False},
        ).status_code
        == 403
    )
    assert api_client.get("/api/v1/requests", headers=auth_tokens["requester2"]).json() == []

    # Requester 01 cannot access developer, manager, or admin endpoints
    assert api_client.post(f"/api/v1/requests/{req_id}/investigate", headers=auth_tokens["requester"]).status_code == 403
    assert api_client.post(f"/api/v1/requests/{req_id}/propose-fix", headers=auth_tokens["requester"], json={"target_file": "services/dashboard.py"}).status_code == 403
    assert api_client.get("/api/v1/audit", headers=auth_tokens["requester"]).status_code == 403
    assert api_client.get("/api/v1/admin/users", headers=auth_tokens["requester"]).status_code == 403

    # Developer cannot approve manager-only actions or access admin APIs
    assert (
        api_client.post(
            f"/api/v1/approvals/{apr_id}/decide",
            headers=auth_tokens["developer"],
            json={"decision": "approved", "decision_notes": "Dev bypass attempt"},
        ).status_code
        == 403
    )
    assert api_client.get("/api/v1/admin/users", headers=auth_tokens["developer"]).status_code == 403
    assert (
        api_client.post(
            "/api/v1/admin/users",
            headers=auth_tokens["developer"],
            json={"full_name": "X", "email": "x@example.com", "role": "requester", "temporary_password": "UserPass!1"},
        ).status_code
        == 403
    )

    # Manager cannot access Admin user management APIs or create Admin accounts
    assert api_client.get("/api/v1/admin/users", headers=auth_tokens["manager"]).status_code == 403
    assert (
        api_client.post(
            "/api/v1/admin/users",
            headers=auth_tokens["manager"],
            json={"full_name": "Bad Admin", "email": "bad.admin@example.com", "role": "admin", "temporary_password": "AdminPass!1"},
        ).status_code
        == 403
    )

    # Admin can inspect requests, tickets, PRDs, and audit logs, but CANNOT bypass manager-only approvals
    assert api_client.get("/api/v1/requests/REQ-1001", headers=auth_tokens["admin"]).status_code == 200
    assert api_client.get("/api/v1/tickets", headers=auth_tokens["admin"]).status_code == 200
    assert api_client.get("/api/v1/audit", headers=auth_tokens["admin"]).status_code == 200
    assert (
        api_client.post(
            f"/api/v1/approvals/{apr_id}/decide",
            headers=auth_tokens["admin"],
            json={"decision": "approved", "decision_notes": "Admin must not bypass manager approval"},
        ).status_code
        == 403
    )


def test_admin_user_lifecycle_safeguards_and_audit_trail(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    admin_hdr = auth_tokens["admin"]

    # 1. Admin creates requester, developer, and manager accounts (and cannot create admin via ordinary form)
    bad_admin = api_client.post(
        "/api/v1/admin/users",
        headers=admin_hdr,
        json={"full_name": "Extra Admin", "email": "extra.admin@gmail.com", "role": "admin", "temporary_password": "AdminPass!123"},
    )
    assert bad_admin.status_code == 403

    created_ids: dict[str, str] = {}
    for role, pw in (("requester", "TempReq!123"), ("developer", "TempDev!123"), ("manager", "TempMgr!123")):
        res = api_client.post(
            "/api/v1/admin/users",
            headers=admin_hdr,
            json={
                "full_name": f"Managed {role.title()}",
                "email": f"managed.{role}@gmail.com",
                "role": role,
                "temporary_password": pw,
            },
        )
        assert res.status_code == 201, res.text
        created_ids[role] = res.json()["user"]["id"]
        # Newly created account can immediately log in with temporary password
        login_headers(api_client, f"managed.{role}@gmail.com", pw)

    # 2. Overview summary, search, role filter, status filter, and pagination
    listing = api_client.get("/api/v1/admin/users?page=1&page_size=5", headers=admin_hdr)
    assert listing.status_code == 200
    body = listing.json()
    assert body["summary"]["total_users"] == 8
    assert body["summary"]["total_admins"] == 1
    assert len(body["items"]) == 5
    assert body["total_pages"] == 2

    search = api_client.get("/api/v1/admin/users?q=managed.developer&role=developer&status=active", headers=admin_hdr)
    assert search.status_code == 200
    assert search.json()["total"] == 1

    # 3. Edit user, change role, activate/deactivate, reset password
    dev_id = created_ids["developer"]
    edit_res = api_client.patch(
        f"/api/v1/admin/users/{dev_id}",
        headers=admin_hdr,
        json={"full_name": "Updated Managed Developer", "email": "updated.dev@gmail.com"},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["user"]["full_name"] == "Updated Managed Developer"

    role_res = api_client.patch(
        f"/api/v1/admin/users/{dev_id}/role",
        headers=admin_hdr,
        json={"role": "manager"},
    )
    assert role_res.status_code == 200
    assert role_res.json()["user"]["role"] == "manager"

    # Promoting to admin without explicit confirmation rejected
    assert (
        api_client.patch(
            f"/api/v1/admin/users/{dev_id}/role",
            headers=admin_hdr,
            json={"role": "admin", "confirm_admin_elevation": False},
        ).status_code
        == 403
    )

    reset_res = api_client.post(
        f"/api/v1/admin/users/{dev_id}/reset-password",
        headers=admin_hdr,
        json={"new_password": "ResetDev!999"},
    )
    assert reset_res.status_code == 200
    assert (
        api_client.post("/api/v1/auth/login", json={"email": "updated.dev@gmail.com", "password": "TempDev!123"}).status_code
        == 401
    )
    login_headers(api_client, "updated.dev@gmail.com", "ResetDev!999")

    # 4. Last active Admin safeguards (cannot deactivate, demote, or delete own/last active Admin)
    assert api_client.patch("/api/v1/admin/users/USR-ADM/status", headers=admin_hdr, json={"is_active": False}).status_code == 409
    assert api_client.patch("/api/v1/admin/users/USR-ADM/role", headers=admin_hdr, json={"role": "manager"}).status_code == 409
    assert api_client.delete("/api/v1/admin/users/USR-ADM", headers=admin_hdr).status_code == 409

    # 5. Soft-delete user preserves historical requests & audit logs
    req_tok = login_headers(api_client, "managed.requester@gmail.com", "TempReq!123")
    hist = api_client.post(
        "/api/v1/requests",
        headers=req_tok,
        json={"title": "Historical intake", "description": "Must survive user soft delete", "auto_run": False},
    )
    assert hist.status_code == 201
    hist_req_id = hist.json()["request"]["id"]

    del_res = api_client.delete(f"/api/v1/admin/users/{created_ids['requester']}", headers=admin_hdr)
    assert del_res.status_code == 200
    assert api_client.get("/api/v1/auth/me", headers=req_tok).status_code == 401
    assert api_client.post("/api/v1/auth/login", json={"email": "managed.requester@gmail.com", "password": "TempReq!123"}).status_code == 401
    # Historical request still intact for admin/dev/manager
    assert api_client.get(f"/api/v1/requests/{hist_req_id}", headers=admin_hdr).status_code == 200

    # 6. Audit logs captured all Admin operations
    audits = api_client.get("/api/v1/audit", headers=admin_hdr).json()
    actions = {a["action"] for a in audits}
    assert {
        "admin_user_created",
        "admin_user_updated",
        "admin_user_role_changed",
        "admin_password_reset",
        "admin_user_deleted",
    } <= actions


def test_legacy_demo_users_migration_preserves_requests_and_audit_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify legacy Alice/Bob/Carol SQLite schema migrates cleanly to email accounts without losing history."""
    _ENGINES.clear()
    db_path = tmp_path / "legacy_resolveai.db"
    monkeypatch.setenv("RESOLVEAI_DB_PATH", str(db_path))

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE users (
                id VARCHAR(32) PRIMARY KEY,
                username VARCHAR(64) NOT NULL UNIQUE,
                display_name VARCHAR(120) NOT NULL,
                role VARCHAR(32) NOT NULL,
                api_token VARCHAR(128) NOT NULL UNIQUE,
                password_hash VARCHAR(256) NOT NULL,
                is_active BOOLEAN NOT NULL DEFAULT 1,
                created_at VARCHAR(40) NOT NULL
            );
            CREATE TABLE requests (
                id VARCHAR(40) PRIMARY KEY,
                title VARCHAR(240) NOT NULL,
                description TEXT NOT NULL,
                requester_user_id VARCHAR(40) NOT NULL REFERENCES users(id),
                requester_name VARCHAR(120) NOT NULL,
                status VARCHAR(40) NOT NULL,
                priority VARCHAR(20) NOT NULL,
                current_classification VARCHAR(60),
                duplicate_of_request_id VARCHAR(40) REFERENCES requests(id),
                requirements_json TEXT NOT NULL DEFAULT '{}',
                sufficient_context BOOLEAN NOT NULL DEFAULT 0,
                escalation_reason TEXT,
                reopened_count INTEGER NOT NULL DEFAULT 0,
                created_at VARCHAR(50) NOT NULL,
                updated_at VARCHAR(50) NOT NULL
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id VARCHAR(40) NOT NULL,
                request_id VARCHAR(40) NOT NULL REFERENCES requests(id),
                sender_user_id VARCHAR(40) REFERENCES users(id),
                sender_role VARCHAR(40) NOT NULL,
                sender_name VARCHAR(120) NOT NULL,
                message_type VARCHAR(50) NOT NULL DEFAULT 'user_input',
                content TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at VARCHAR(50) NOT NULL
            );
            CREATE TABLE audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id VARCHAR(32) REFERENCES requests(id),
                actor_user_id VARCHAR(32) REFERENCES users(id),
                actor_role VARCHAR(32) NOT NULL,
                actor_name VARCHAR(120) NOT NULL,
                event_type VARCHAR(48) NOT NULL,
                action VARCHAR(120) NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                created_at VARCHAR(40) NOT NULL
            );
            """
        )
        now = utc_now_iso()
        conn.execute(
            "INSERT INTO users (id, username, display_name, role, api_token, password_hash, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("USR-REQ", "alice.requester", "Alice (Business Requester)", "requester", "tok-1", hash_password("old"), 1, now),
        )
        conn.execute(
            "INSERT INTO users (id, username, display_name, role, api_token, password_hash, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("USR-DEV", "bob.developer", "Bob (Senior Engineer)", "developer", "tok-2", hash_password("old"), 1, now),
        )
        conn.execute(
            "INSERT INTO users (id, username, display_name, role, api_token, password_hash, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("USR-MGR", "carol.manager", "Carol (Engineering & Product Manager)", "manager", "tok-3", hash_password("old"), 1, now),
        )
        conn.execute(
            "INSERT INTO requests (id, title, description, requester_user_id, requester_name, status, priority, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("REQ-1001", "Legacy Dashboard Issue", "Preserved historical bug", "USR-REQ", "Alice (Business Requester)", "awaiting_approval", "high", now, now),
        )
        conn.execute(
            "INSERT INTO audit_logs (request_id, actor_user_id, actor_role, actor_name, event_type, action, details_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("REQ-1001", "USR-REQ", "requester", "Alice", "state_transition", "request_created", "{}", now),
        )
        conn.commit()
    finally:
        conn.close()

    init_db(db_path)
    with db_session(db_path) as session:
        seed_defaults(session)
        req1 = session.get(User, "USR-REQ")
        dev1 = session.get(User, "USR-DEV")
        mgr1 = session.get(User, "USR-MGR")
        adm1 = session.get(User, "USR-ADM")
        req2 = session.get(User, "USR-REQ-2")

        assert req1 is not None and req1.email == "requester01@gmail.com"
        assert dev1 is not None and dev1.email == "developer01@gmail.com"
        assert mgr1 is not None and mgr1.email == "manager01@gmail.com"
        assert adm1 is not None and adm1.email == "admin01@gmail.com"
        assert req2 is not None and req2.email == "requester02@gmail.com"

        preserved_req = session.get(RequestRecord, "REQ-1001")
        assert preserved_req is not None
        assert preserved_req.requester_user_id == "USR-REQ"
        preserved_audit = session.query(AuditLog).filter(AuditLog.request_id == "REQ-1001").one()
        assert preserved_audit.actor_user_id == "USR-REQ"
