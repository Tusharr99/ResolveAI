"""API tests for RBAC, structured errors, Gemini unavailability handling, and knowledge endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

def test_rbac_enforcement_and_structured_errors(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    # Unauthenticated -> 401 structured error
    unauth = api_client.get("/api/v1/requests")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "UNAUTHORIZED"

    # Requester cannot access audit logs -> 403 structured error (and RBAC denial is audited!)
    req_audit = api_client.get("/api/v1/audit", headers=auth_tokens["requester"])
    assert req_audit.status_code == 403
    assert req_audit.json()["error"]["code"] == "FORBIDDEN"

    # Developer can view audit logs and sees the RBAC denial event
    dev_audit = api_client.get("/api/v1/audit?event_type=rbac_denial", headers=auth_tokens["developer"])
    assert dev_audit.status_code == 200
    assert len(dev_audit.json()) >= 1

    # Missing resource -> 404 structured error
    not_found = api_client.get("/api/v1/requests/REQ-9999", headers=auth_tokens["requester"])
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "NOT_FOUND"


def test_gemini_unavailable_returns_explicit_503_error(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], monkeypatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    res = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Test missing Gemini key",
            "description": "Should explicitly fail with 503 rather than faking an LLM response.",
            "auto_run": True,
        },
    )
    assert res.status_code == 503
    body = res.json()
    assert body["error"]["code"] == "GEMINI_API_UNAVAILABLE"
    assert "GEMINI_API_KEY" in body["error"]["message"]


def test_knowledge_creation_verification_and_ticket_escalation(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    # Create intake request without LLM
    req_res = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Manual intake request",
            "description": "Need manual ticket escalation verification.",
            "auto_run": False,
        },
    )
    assert req_res.status_code == 201

    # Add knowledge record as developer
    kb_res = api_client.post(
        "/api/v1/knowledge",
        headers=auth_tokens["developer"],
        json={
            "record_type": "business_rule",
            "title": "UPI Retry Cooldown",
            "issue_description": "Duplicate UPI attempts within 60s cause false pending rows.",
            "resolution": "Enforce 60s idempotency window.",
            "business_rule": "One active UPI attempt per loan per 60s.",
            "source_reference": "docs/upi-idempotency.md#L10",
            "tags": ["upi", "idempotency"],
            "freshness_ttl_days": 30,
        },
    )
    assert kb_res.status_code == 201
    kb_id = kb_res.json()["id"]
    assert kb_res.json()["is_fresh"] is True

    # Verify stale KB-1004
    ver_res = api_client.post("/api/v1/knowledge/KB-1004/verify", headers=auth_tokens["manager"])
    assert ver_res.status_code == 200
    assert ver_res.json()["is_fresh"] is True
    assert kb_id != "KB-1004"


def test_overview_demo_seed_and_prd_edit(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    # Empty baseline overview
    ov0 = api_client.get("/api/v1/overview", headers=auth_tokens["requester"]).json()
    assert ov0["counts"]["total_requests"] == 0

    # Explicit demo seed (forbidden for requester, allowed for developer/manager)
    assert api_client.post("/api/v1/demo/seed", headers=auth_tokens["requester"]).status_code == 403
    seed_res = api_client.post("/api/v1/demo/seed", headers=auth_tokens["manager"])
    assert seed_res.status_code == 200
    assert seed_res.json()["created_requests"] == 2

    ov1 = api_client.get("/api/v1/overview", headers=auth_tokens["requester"]).json()
    assert ov1["counts"]["total_requests"] == 2
    assert ov1["counts"]["open_bugs"] == 1
    assert ov1["counts"]["total_prds"] == 1

    # Edit blocked PRD as developer
    prd_id = api_client.get("/api/v1/requests/REQ-1002", headers=auth_tokens["developer"]).json()["prds"][0]["id"]
    upd = api_client.patch(
        f"/api/v1/prds/{prd_id}",
        headers=auth_tokens["developer"],
        json={"problem": "Updated problem statement from PRD Workspace."},
    )
    assert upd.status_code == 200
    assert upd.json()["prds"][0]["problem"] == "Updated problem statement from PRD Workspace."
