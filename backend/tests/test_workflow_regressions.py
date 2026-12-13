"""Deterministic regression tests for P1 workflow fixes and P2 retry/telemetry improvements."""

from __future__ import annotations

import json
import types
from pathlib import Path
from typing import Any, Callable, Type

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select

from backend.app.database import db_session, utc_now_iso
from backend.app.errors import LLMUnavailableError, ToolSandboxError
from backend.app.main import app
from backend.app.models import Approval, AuditLog, Investigation, PRD, PatchProposal, RequestRecord, TestRun, Ticket
from backend.app.services.llm import GeminiLLMProvider
from backend.app.services.orchestrator import (
    InvestigationReportOutput,
    PRDStructuredOutput,
    PatchSynthesisOutput,
    RequirementAndTriageOutput,
)
from backend.app.tools.sandbox_tools import SandboxToolKit


class PrematurePRDRegressionLLM:
    """Simulates an LLM that prematurely sets sufficient_context=True on vague KB-matched prompts."""

    def __init__(self, sample_dir: Path):
        self.sample_dir = sample_dir

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_model: Type[BaseModel],
    ) -> dict[str, Any]:
        if schema_model is RequirementAndTriageOutput:
            lower = user_prompt.lower()
            if "120 collection agents" not in lower:
                return RequirementAndTriageOutput(
                    classification="feature",
                    confidence=0.90,
                    rationale="Matches KB-1003 productivity baseline, though the request lacks specific scope and user metrics.",
                    supporting_evidence=["KB-1003 mentions 38% handle time spent on manual prep."],
                    kb_background_facts=["KB-1003: agents spend 38% of handle time on manual tasks."],
                    assumptions=["Assumes post-call wrap-up is primary bottleneck."],
                    preliminary_discovery_summary="Initial discovery hypothesis aligned with KB-1003; unconfirmed with stakeholders.",
                    sufficient_context=True,
                    should_generate_prd=True,
                ).model_dump()

            return RequirementAndTriageOutput(
                classification="feature",
                confidence=0.96,
                rationale="Stakeholder confirmed workflow, affected users, baseline AHT, and target reduction.",
                user_confirmed_facts=[
                    "120 collection agents spend 8.5m AHT and target 6.0m with wrap-up assistant.",
                ],
                extracted_requirements=[
                    {"key": "affected_users", "value": "120 collection agents and 12 supervisors"},
                    {"key": "baseline_aht", "value": "8.5 minutes"},
                ],
                sufficient_context=True,
                should_generate_prd=True,
            ).model_dump()

        if schema_model is PRDStructuredOutput:
            return PRDStructuredOutput(
                title="Verified Agent Productivity Copilot PRD",
                problem="120 collection agents average 8.5m AHT due to manual wrap-up notes.",
                users=["Collection Agents (120)", "Floor Supervisors (12)"],
                objectives=["Reduce AHT from 8.5m to 6.0m"],
                requirements=["Auto-draft wrap-up notes with human sign-off"],
                alternatives=["Manual templates only"],
                edge_cases=["Empty transcript fallback"],
                dependencies=["FinCollect CRM"],
                acceptance_criteria=["Wrap-up draft ready in < 5s"],
                success_metrics=["AHT reduced from 8.5m to 6.0m"],
                unresolved_assumptions=["CRM UI supports inline draft editing"],
                content_markdown="# Verified Agent Productivity Copilot PRD",
            ).model_dump()

        raise AssertionError(f"Unexpected schema in PrematurePRDRegressionLLM: {schema_model}")

    def run_tool_loop(self, **_kwargs: Any) -> dict[str, Any]:
        return {"final_text": "", "tool_trace": []}


class PrematureOperationalGateLLM:
    """Simulates an LLM that asks for legal override approval instead of running read-only verification tools."""

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_model: Type[BaseModel],
    ) -> dict[str, Any]:
        if schema_model is RequirementAndTriageOutput:
            return RequirementAndTriageOutput(
                classification="configuration_operational_issue",
                confidence=0.95,
                rationale="KB-1002 documents 7 PM calling restriction; awaiting legal override confirmation.",
                supporting_evidence=["KB-1002"],
                missing_information=["Legal approval to waive RBI-COLL-2024-7PM"],
                clarifying_questions=["Has Legal approved overriding the 7 PM cutoff?"],
                sufficient_context=False,
                needs_investigation=False,
            ).model_dump()

        if schema_model is InvestigationReportOutput:
            trace = user_prompt.lower()
            assert "dialer_policy.json" in trace
            assert "dialer_window_blocked" in trace
            return InvestigationReportOutput(
                issue_nature="compliance_restriction",
                reproduction_status="reproduced",
                reproduction_summary="Dialer blocks outbound calls after 19:00 Asia/Kolkata per dialer_policy.json.",
                evidence_summary="Verified config/dialer_policy.json (19:00), services/dialer.py, and logs/app.log (DIALER_WINDOW_BLOCKED).",
                root_cause="Outbound calling restriction after 7 PM enforces regulatory policy RBI-COLL-2024-7PM.",
                is_intended_configuration=True,
                can_propose_code_patch=False,
                target_file="config/dialer_policy.json",
                skipped_tool_rationales=[
                    {"key": "query_sample_db", "value": "Dialer policy and logs already verified root cause without SQL query."}
                ],
            ).model_dump()

        raise AssertionError(f"Unexpected schema in PrematureOperationalGateLLM: {schema_model}")

    def run_tool_loop(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tool_declarations: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_steps: int = 8,
    ) -> dict[str, Any]:
        trace: list[dict[str, Any]] = []
        calls = [
            ("get_app_config", {"config_file": "config/dialer_policy.json", "rationale": "Verify active calling hours config"}),
            ("read_file_lines", {"file_path": "services/dialer.py", "start_line": 1, "end_line": 65, "rationale": "Inspect dialer enforcement code"}),
            ("query_app_logs", {"query": "DIALER_WINDOW_BLOCKED", "rationale": "Confirm runtime log events"}),
            ("retrieve_knowledge", {"query": "7 PM outbound calling compliance rule", "rationale": "Check policy rules"}),
        ]
        for name, args in calls:
            trace.append({"tool": name, "args": args, "result": tool_executor(name, args)})
        return {"final_text": "Verified dialer config, code, logs, and compliance policy.", "tool_trace": trace}


def test_p1_scenario2_blocks_premature_prd_and_preserves_turns(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], test_workspace: dict[str, Path]
) -> None:
    app.state.llm_override = PrematurePRDRegressionLLM(test_workspace["sample_dir"])

    r1 = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Improve agent productivity with AI",
            "description": "We need AI to improve agent productivity.",
            "priority": "high",
            "auto_run": True,
        },
    )
    assert r1.status_code == 201
    b1 = r1.json()
    req_id = b1["request"]["id"]

    # Must NOT invent/generate PRD solely because KB-1003 matched!
    assert b1["request"]["status"] == "gathering_requirements"
    assert b1["request"]["sufficient_context"] is False
    assert len(b1["prds"]) == 0
    reqs_state = b1["request"]["requirements"]
    assert reqs_state["kb_background_facts"] == ["KB-1003: agents spend 38% of handle time on manual tasks."]
    assert reqs_state["assumptions"] == ["Assumes post-call wrap-up is primary bottleneck."]
    assert "Not an approved or implementation-ready PRD" in b1["messages"][-1]["content"]

    # Second turn supplies real user details -> preserves prior answers & generates PRD
    r2 = api_client.post(
        f"/api/v1/requests/{req_id}/messages",
        headers=auth_tokens["requester"],
        json={
            "content": "Business problem: 120 collection agents spend 8.5m AHT on manual wrap-up; target 6.0m with wrap-up assistant.",
            "message_type": "clarification_answer",
            "run_agent": True,
        },
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["request"]["status"] == "awaiting_approval"
    assert b2["request"]["sufficient_context"] is True
    assert len(b2["prds"]) == 1
    assert any("120 collection agents" in fact for fact in b2["request"]["requirements"]["user_confirmed_facts"])


def test_p1_scenario3_forces_readonly_operational_investigation_and_audits_tools(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]]
) -> None:
    app.state.llm_override = PrematureOperationalGateLLM()

    res = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Agents blocked from calling after 7 PM",
            "description": "The system is not allowing agents to call customers after 7 PM. Please fix this.",
            "priority": "high",
            "auto_run": True,
        },
    )
    assert res.status_code == 201
    bundle = res.json()

    # Did NOT remain stuck in gathering_requirements; executed read-only investigation tools
    assert bundle["request"]["status"] == "awaiting_approval"
    assert len(bundle["investigations"]) == 1
    inv = bundle["investigations"][0]
    assert inv["issue_nature"] == "compliance_restriction"
    assert inv["is_intended_configuration"] is True
    assert len(bundle["patches"]) == 0
    assert any(a["action_type"] == "apply_config_change" and a["required_role"] == "manager" for a in bundle["approvals"])

    # Verify tool selection & skip rationale audit event recorded
    tool_audits = [a for a in bundle["audit_logs"] if a["action"] == "investigation_tool_audit"]
    assert len(tool_audits) == 1
    selected_names = {entry["tool"] for entry in tool_audits[0]["details"]["selected_tools"]}
    skipped_map = {entry["tool"]: entry["reason"] for entry in tool_audits[0]["details"]["skipped_tools"]}
    assert {"get_app_config", "read_file_lines", "query_app_logs", "retrieve_knowledge"} <= selected_names
    assert "query_sample_db" in skipped_map
    assert "SQL query" in skipped_map["query_sample_db"]


def _seed_patch_and_approval(
    db_path: Path,
    sample_dir: Path,
    *,
    patch_content: str,
    patch_status: str = "tests_passed",
    test_passed: bool = True,
    passed_tests: int = 1,
) -> tuple[str, str, str]:
    orig_dash = (sample_dir / "services" / "dashboard.py").read_text(encoding="utf-8")
    now = utc_now_iso()
    with db_session(db_path) as s:
        s.add(
            RequestRecord(
                id="REQ-9001",
                title="Sync status test",
                description="Dashboard total mismatch",
                requester_user_id="USR-REQ",
                requester_name="Requester 01",
                status="awaiting_approval",
                priority="high",
                current_classification="bug",
                sufficient_context=True,
                created_at=now,
                updated_at=now,
            )
        )
        s.flush()
        s.add(
            Ticket(
                id="TKT-9001",
                request_id="REQ-9001",
                title="Sync status test",
                ticket_type="bug",
                status="awaiting_approval",
                priority="high",
                created_at=now,
                updated_at=now,
            )
        )
        s.add(
            PatchProposal(
                id="PATCH-9001",
                request_id="REQ-9001",
                attempt_number=1,
                target_file="services/dashboard.py",
                summary="Filter settled payments",
                original_content=orig_dash,
                proposed_content=patch_content,
                unified_diff="--- a/services/dashboard.py\n+++ b/services/dashboard.py",
                status=patch_status,
                created_at=now,
            )
        )
        s.flush()
        s.add(
            TestRun(
                id="TEST-9001",
                request_id="REQ-9001",
                patch_id="PATCH-9001",
                workspace_path=str(sample_dir),
                command="pytest sample_app/tests/test_dashboard.py -v",
                passed=test_passed,
                total_tests=1,
                passed_tests=passed_tests,
                failed_tests=0 if test_passed else 1,
                exit_code=0 if test_passed else 1,
                stdout="",
                stderr="",
                duration_ms=10,
                created_at=now,
            )
        )
        s.add(
            Approval(
                id="APR-9001",
                request_id="REQ-9001",
                ticket_id="TKT-9001",
                action_type="apply_patch",
                target_id="PATCH-9001",
                summary="Approve PATCH-9001",
                required_role="manager",
                risk_level="medium",
                status="pending",
                requested_by_user_id="USR-DEV",
                created_at=now,
            )
        )
    return "REQ-9001", "PATCH-9001", "APR-9001"


def test_p1_scenario1_status_sync_success_failed_tests_and_failed_apply(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], test_workspace: dict[str, Path], monkeypatch
) -> None:
    sample_dir = test_workspace["sample_dir"]
    db_path = test_workspace["db_path"]
    orig = (sample_dir / "services" / "dashboard.py").read_text(encoding="utf-8")
    fixed = orig.replace(
        "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id",
        "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id AND pa.status = 'settled'",
    )

    # 1. Successful approval & successful application -> both request and ticket become 'resolved'
    req_id, patch_id, apr_id = _seed_patch_and_approval(db_path, sample_dir, patch_content=fixed)
    ok_res = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Ship to working copy"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["request_status"] == "resolved"
    assert ok_res.json()["ticket_status"] == "resolved"

    bundle = api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["manager"]).json()
    assert bundle["request"]["status"] == "resolved"
    assert bundle["tickets"][0]["status"] == "resolved"
    assert bundle["tickets"][0]["linked_patch_id"] == patch_id
    assert bundle["patches"][0]["status"] == "applied"

    # 2. Pre-approval failed tests -> blocked with 409; statuses never become 'resolved'
    with db_session(db_path) as s:
        p = s.execute(select(PatchProposal).where(PatchProposal.id == patch_id)).scalar_one()
        p.status = "tests_failed"
        a = s.execute(select(Approval).where(Approval.id == apr_id)).scalar_one()
        a.status = "pending"
        r = s.execute(select(RequestRecord).where(RequestRecord.id == req_id)).scalar_one()
        r.status = "awaiting_approval"
        t = s.execute(select(Ticket).where(Ticket.request_id == req_id)).scalar_one()
        t.status = "awaiting_approval"

    fail_pre = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Should reject tests_failed"},
    )
    assert fail_pre.status_code == 409
    after_pre = api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["manager"]).json()
    assert after_pre["request"]["status"] == "awaiting_approval"
    assert after_pre["patches"][0]["status"] == "tests_failed"

    # 3. Failed post-apply tests -> request & ticket escalated, patch marked tests_failed
    with db_session(db_path) as s:
        p = s.execute(select(PatchProposal).where(PatchProposal.id == patch_id)).scalar_one()
        p.status = "tests_passed"
        p.proposed_content = orig  # Unpatched -> fails test_dashboard_excludes_non_settled_payments on apply!

    fail_post = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Apply unpatched to test escalation"},
    )
    assert fail_post.status_code == 200
    assert fail_post.json()["request_status"] == "escalated"
    assert fail_post.json()["ticket_status"] == "escalated"

    after_post = api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["manager"]).json()
    assert after_post["request"]["status"] == "escalated"
    assert after_post["tickets"][0]["status"] == "escalated"
    assert after_post["patches"][0]["status"] == "tests_failed"

    # 4. Failed application (ToolSandboxError) -> transactional rollback preserves awaiting_approval & pending approval
    with db_session(db_path) as s:
        p = s.execute(select(PatchProposal).where(PatchProposal.id == patch_id)).scalar_one()
        p.status = "tests_passed"
        a = s.execute(select(Approval).where(Approval.id == apr_id)).scalar_one()
        a.status = "pending"
        r = s.execute(select(RequestRecord).where(RequestRecord.id == req_id)).scalar_one()
        r.status = "awaiting_approval"
        t = s.execute(select(Ticket).where(Ticket.request_id == req_id)).scalar_one()
        t.status = "awaiting_approval"
        s.add(
            TestRun(
                id="TEST-9099",
                request_id=req_id,
                patch_id=patch_id,
                workspace_path=str(sample_dir),
                command="pytest sample_app/tests/test_dashboard.py -v",
                passed=True,
                total_tests=1,
                passed_tests=1,
                failed_tests=0,
                exit_code=0,
                stdout="",
                stderr="",
                duration_ms=10,
                created_at=utc_now_iso(),
            )
        )

    def _boom(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise ToolSandboxError("Simulated working-copy write failure")

    monkeypatch.setattr(SandboxToolKit, "apply_patch_to_working_copy", _boom)
    fail_apply = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Trigger apply error"},
    )
    assert fail_apply.status_code == 400
    after_boom = api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["manager"]).json()
    assert after_boom["request"]["status"] == "awaiting_approval"
    assert after_boom["tickets"][0]["status"] == "awaiting_approval"
    assert after_boom["approvals"][0]["status"] == "pending"


def test_p2_gemini_429_retry_after_and_token_usage_capture(monkeypatch) -> None:
    sleep_calls: list[float] = []
    monkeypatch.setattr("backend.app.services.llm.time.sleep", lambda s: sleep_calls.append(float(s)))

    provider = GeminiLLMProvider(api_key="dummy-key-for-mock", model_name="gemini-3.1-flash-lite")

    attempts = {"count": 0}

    def _fake_generate_content(**_kwargs: Any) -> Any:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 3.5s.")
        return types.SimpleNamespace(
            text=json.dumps({"ok": True}),
            usage_metadata=types.SimpleNamespace(
                prompt_token_count=120,
                candidates_token_count=45,
                total_token_count=165,
            ),
        )

    provider.client = types.SimpleNamespace(models=types.SimpleNamespace(generate_content=_fake_generate_content))

    class _SimpleSchema(BaseModel):
        ok: bool

    out = provider.generate_structured(system_prompt="sys", user_prompt="usr", schema_model=_SimpleSchema)
    assert out == {"ok": True}
    assert attempts["count"] == 2
    assert len(sleep_calls) == 1
    assert sleep_calls[0] == pytest.approx(4.5, abs=0.01)

    events = provider.consume_usage_events()
    assert len(events) == 1
    assert events[0]["usage"] == {
        "prompt_token_count": 120,
        "candidates_token_count": 45,
        "total_token_count": 165,
    }
    assert provider.consume_usage_events() == []

    # Non-retryable auth errors fail immediately without sleeping
    def _auth_fail(**_kwargs: Any) -> Any:
        raise RuntimeError("401 UNAUTHORIZED INVALID_API_KEY")

    provider.client = types.SimpleNamespace(models=types.SimpleNamespace(generate_content=_auth_fail))
    sleep_before = len(sleep_calls)
    with pytest.raises(LLMUnavailableError):
        provider.generate_structured(system_prompt="sys", user_prompt="usr", schema_model=_SimpleSchema)
    assert len(sleep_calls) == sleep_before
