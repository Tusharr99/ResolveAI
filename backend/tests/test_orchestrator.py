"""End-to-end orchestrator workflow tests covering all 12 requirements."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Type

from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.app.main import app
from backend.app.services.orchestrator import (
    FailureHypothesisRevision,
    InvestigationReportOutput,
    PRDStructuredOutput,
    PatchSynthesisOutput,
    RequirementAndTriageOutput,
)


class ScriptedOrchestratorLLM:
    """Test-only LLM double driving real SQLAlchemy persistence and SandboxToolKit calls."""

    def __init__(self, sample_dir: Path):
        self.sample_dir = sample_dir
        self.patch_attempts: dict[str, int] = {}

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_model: Type[BaseModel],
    ) -> dict[str, Any]:
        lower = user_prompt.lower()
        conv_section = lower.split("other recent requests")[0]
        title_line = next((line for line in lower.splitlines() if line.startswith("title:")), "")

        if schema_model is RequirementAndTriageOutput:
            if "exact duplicate of req-" in conv_section:
                return RequirementAndTriageOutput(
                    classification="duplicate",
                    confidence=0.96,
                    rationale="Matches previously logged dashboard mismatch request.",
                    supporting_evidence=["Matching symptom and ledger totals"],
                    duplicate_of_request_id="REQ-1001",
                    sufficient_context=True,
                ).model_dump()

            if "actually a config issue" in conv_section:
                return RequirementAndTriageOutput(
                    classification="configuration_operational_issue",
                    confidence=0.94,
                    rationale="Follow-up clarified this is driven by dialer_policy.json config rather than code bug.",
                    supporting_evidence=["Follow-up message mentioning dialer_policy.json"],
                    sufficient_context=True,
                    needs_investigation=True,
                ).model_dump()

            if "conflicting demand:" in conv_section or ("9 pm" in conv_section and "7 pm" in conv_section):
                has_prior_prd = "prior approved prd: prd-" in lower
                return RequirementAndTriageOutput(
                    classification="enhancement",
                    confidence=0.92,
                    rationale="Conflicting stakeholder preferences detected.",
                    supporting_evidence=["Ops vs Legal conflict in conversation history"],
                    priority="high",
                    sufficient_context=True,
                    should_generate_prd=True,
                    detected_conflicts=[
                        {
                            "title": "Calling Cutoff & AI Promise Automation Conflict",
                            "description": "Operations demands 9 PM calls and autonomous promises vs Legal 7 PM cutoff and human review.",
                            "party_a_name": "Collections Ops",
                            "party_a_position": "Allow calls until 21:00 and autonomous AI promises.",
                            "party_b_name": "Legal & Compliance",
                            "party_b_position": "Enforce 19:00 cutoff and mandatory human review.",
                            "impact_dimensions": ["compliance", "revenue"],
                            "ai_tradeoff_analysis": "Keep 19:00 cutoff per RBI-COLL-2024-7PM; provide 1-click agent approval for AI drafts.",
                            "recommended_resolution": "Enforce 19:00 cutoff and require human approval.",
                            "affects_approved_decision": has_prior_prd,
                        }
                    ],
                ).model_dump()

            if "productivity" in title_line:
                if "pre-call brief" not in lower:
                    return RequirementAndTriageOutput(
                        classification="feature",
                        confidence=0.91,
                        rationale="Broad AI productivity feature needs scope, KPIs, and compliance constraints.",
                        supporting_evidence=["Initial request lacks workflow and KPI definitions"],
                        priority="high",
                        missing_information=["target_workflow", "success_kpi", "human_guardrail"],
                        clarifying_questions=[
                            "Which agent workflow should launch first?",
                            "What target AHT reduction defines success?",
                            "Should borrower offers require human approval?",
                        ],
                        sufficient_context=False,
                        should_generate_prd=True,
                    ).model_dump()
                return RequirementAndTriageOutput(
                    classification="feature",
                    confidence=0.97,
                    rationale="All requirements gathered for AI Agent Productivity Copilot.",
                    supporting_evidence=["User specified pre-call brief, 25% AHT KPI, and human review"],
                    priority="high",
                    extracted_requirements=[
                        {"key": "workflow", "value": "Pre-call brief & wrap-up notes"},
                        {"key": "kpi", "value": "25% handle time reduction"},
                    ],
                    sufficient_context=True,
                    should_generate_prd=True,
                ).model_dump()

            if "7 pm" in title_line or "cannot call" in title_line:
                return RequirementAndTriageOutput(
                    classification="configuration_operational_issue",
                    confidence=0.93,
                    rationale="Calling block after 7 PM corresponds to dialer compliance configuration.",
                    supporting_evidence=["7 PM cutoff matches KB-1002"],
                    sufficient_context=True,
                    needs_investigation=True,
                ).model_dump()

            if "settlement" in title_line or "hardship" in title_line:
                return RequirementAndTriageOutput(
                    classification="bug",
                    confidence=0.91,
                    rationale="Hardship settlement formula violates 85% principal floor.",
                    supporting_evidence=["Reported 50% flat discount on principal + fee"],
                    priority="critical",
                    sufficient_context=True,
                    needs_investigation=True,
                ).model_dump()

            return RequirementAndTriageOutput(
                classification="bug",
                confidence=0.95,
                rationale="Dashboard totals exceed settled ledger.",
                supporting_evidence=["Reported 238,500 vs 145,000 settled"],
                priority="high",
                sufficient_context=True,
                needs_investigation=True,
            ).model_dump()

        if schema_model is InvestigationReportOutput:
            trace_section = lower.split("tool execution trace:")[-1]
            if "dialer_policy.json" in trace_section or "dialer_window_blocked" in trace_section:
                return InvestigationReportOutput(
                    reproduction_status="reproduced",
                    reproduction_summary="Reproduced DIALER_WINDOW_BLOCKED at 19:05 via sample_app.services.dialer.can_place_outbound_call.",
                    evidence_summary="Inspected config/dialer_policy.json (19:00 cutoff), services/dialer.py, app.log, and KB-1002.",
                    root_cause="Intended compliance policy RBI-COLL-2024-7PM blocks calls after 19:00 Asia/Kolkata.",
                    is_intended_configuration=True,
                    refined_classification="configuration_operational_issue",
                    can_propose_code_patch=False,
                ).model_dump()

            if "services/settlement.py" in trace_section:
                return InvestigationReportOutput(
                    reproduction_status="reproduced",
                    reproduction_summary="Reproduced compute_settlement_payoff(1000, 200, 0.50) returning 600.0 (< 850.0 floor).",
                    evidence_summary="Inspected services/settlement.py and KB-1004 postmortem.",
                    root_cause="compute_settlement_payoff lacks 85% principal floor enforcement.",
                    can_propose_code_patch=True,
                    target_file="services/settlement.py",
                    test_target="tests/test_settlement.py",
                    suggested_fix_approach="Enforce 85% principal floor.",
                ).model_dump()

            return InvestigationReportOutput(
                reproduction_status="reproduced",
                reproduction_summary="Reproduced get_collection_metrics() returning 238500.0 vs 145000.0 settled.",
                evidence_summary="Inspected services/dashboard.py, queried collections.db, and checked METRICS_RECONCILIATION_MISMATCH log.",
                root_cause="services/dashboard.py sums non-settled payment_attempts.",
                can_propose_code_patch=True,
                target_file="services/dashboard.py",
                test_target="tests/test_dashboard.py",
                suggested_fix_approach="Add AND pa.status = 'settled' to JOIN clause.",
            ).model_dump()

        if schema_model is PRDStructuredOutput:
            return PRDStructuredOutput(
                title="AI Agent Productivity Copilot PRD",
                problem="Agents spend excessive time manually summarizing borrower context and wrap-up notes.",
                users=["Collection Agents", "Team Supervisors", "Compliance Officers"],
                objectives=["Reduce average handle time by 25%", "Maintain 100% compliance review on offers"],
                requirements=["Pre-call loan summary card", "AI-drafted wrap-up notes with 1-click confirmation"],
                alternatives=["Manual templates only (rejected: slow)", "Full auto-send AI (rejected: compliance risk)"],
                edge_cases=["Partial settlement history", "Borrower opt-out flag"],
                dependencies=["FinCollect CRM DB", "AuditLog service"],
                acceptance_criteria=["Summary renders in < 2s", "No offer sent without explicit agent approval"],
                success_metrics=["-25% Average Handle Time", "0 compliance violations"],
                content_markdown="# AI Agent Productivity Copilot PRD\n\nFull implementation-ready specification.",
            ).model_dump()

        if schema_model is PatchSynthesisOutput:
            if "services/settlement.py" in user_prompt:
                attempt = self.patch_attempts.get("settlement", 0) + 1
                self.patch_attempts["settlement"] = attempt
                orig = (self.sample_dir / "services" / "settlement.py").read_text(encoding="utf-8")
                patched = orig.replace(
                    "return round(total_due * (1.0 - hardship_discount_pct), 2)",
                    f"# Attempt {attempt}\n    return max(round(total_due * (1.0 - hardship_discount_pct), 2), round(principal_due * 0.85, 2))",
                )
                return PatchSynthesisOutput(
                    target_file="services/settlement.py",
                    summary=f"Enforce 85% principal floor (attempt {attempt})",
                    proposed_content=patched,
                    test_target="tests/test_settlement.py",
                ).model_dump()

            orig_dash = (self.sample_dir / "services" / "dashboard.py").read_text(encoding="utf-8")
            fixed_dash = orig_dash.replace(
                "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id",
                "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id AND pa.status = 'settled'",
            )
            return PatchSynthesisOutput(
                target_file="services/dashboard.py",
                summary="Filter payment_attempts by status = 'settled'",
                proposed_content=fixed_dash,
                test_target="tests/test_dashboard.py",
            ).model_dump()

        if schema_model is FailureHypothesisRevision:
            return FailureHypothesisRevision(
                failure_analysis="Isolated pytest reported a failing contract assertion after the candidate patch.",
                revised_hypothesis="Partner API v1 flat-discount test conflicts with 85% regulatory principal floor invariant.",
                should_retry=True,
            ).model_dump()

        raise AssertionError(f"Unexpected schema_model: {schema_model}")

    def run_tool_loop(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tool_declarations: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_steps: int = 8,
    ) -> dict[str, Any]:
        lower = user_prompt.lower()
        title_line = next((line for line in lower.splitlines() if line.startswith("title:")), "")
        trace: list[dict[str, Any]] = []

        def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
            res = tool_executor(name, args)
            trace.append({"tool": name, "args": args, "result": res})
            return res

        if "7 pm" in title_line or "cannot call" in title_line or "actually a config issue" in lower:
            call("get_app_config", {"config_file": "config/dialer_policy.json"})
            call("read_file_lines", {"file_path": "services/dialer.py", "start_line": 1, "end_line": 60})
            call("query_app_logs", {"query": "DIALER_WINDOW_BLOCKED"})
            call(
                "reproduce_issue",
                {
                    "module_path": "sample_app.services.dialer",
                    "callable_name": "can_place_outbound_call",
                    "kwargs": {"current_local_dt": "2026-12-12T19:05:00", "daily_attempts_today": 0},
                },
            )
            call("retrieve_knowledge", {"query": "7pm calling hours"})
            return {"final_text": "Reproduced and verified RBI-COLL-2024-7PM.", "tool_trace": trace}

        if "settlement" in title_line or "hardship" in title_line:
            call("read_file_lines", {"file_path": "services/settlement.py", "start_line": 1, "end_line": 40})
            call(
                "reproduce_issue",
                {
                    "module_path": "sample_app.services.settlement",
                    "callable_name": "compute_settlement_payoff",
                    "kwargs": {"principal_due": 1000.0, "accrued_fee": 200.0, "hardship_discount_pct": 0.50},
                },
            )
            return {"final_text": "Reproduced settlement payoff below 85% floor.", "tool_trace": trace}

        call("search_codebase", {"query": "payment_attempts"})
        call("read_file_lines", {"file_path": "services/dashboard.py", "start_line": 1, "end_line": 60})
        call("query_sample_db", {"sql_query": "SELECT status, SUM(amount) AS total FROM payment_attempts GROUP BY status"})
        call("query_app_logs", {"query": "METRICS_RECONCILIATION_MISMATCH"})
        call(
            "reproduce_issue",
            {
                "module_path": "sample_app.services.dashboard",
                "callable_name": "get_collection_metrics",
                "kwargs": {"db_path": str(self.sample_dir / "data" / "collections.db")},
            },
        )
        return {"final_text": "Reproduced dashboard bug in sample_app.", "tool_trace": trace}


def test_dashboard_bug_reproduce_patch_reopen_and_followup(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], test_workspace: dict[str, Path]
) -> None:
    app.state.llm_override = ScriptedOrchestratorLLM(test_workspace["sample_dir"])

    res = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Incorrect collection dashboard numbers",
            "description": "Dashboard shows 238,500 instead of 145,000 settled.",
            "priority": "high",
        },
    )
    assert res.status_code == 201
    detail = res.json()
    req_id = detail["request"]["id"]
    assert detail["request"]["current_classification"] == "bug"
    assert detail["investigations"][0]["reproduction_status"] == "reproduced"
    assert detail["test_runs"][0]["passed"] is True

    # Developer cannot approve manager-gated patch
    apr_id = detail["approvals"][0]["id"]
    denied = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["developer"],
        json={"decision": "approved", "decision_notes": "Dev trying to self-approve"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    # Manager approves patch
    approved = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Approved after isolated verification"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # Requester reopens resolved request & adds follow-up that triggers reclassification
    reopened = api_client.post(
        f"/api/v1/requests/{req_id}/reopen",
        headers=auth_tokens["requester"],
        json={"reason": "Regional breakdown still needs check", "run_agent": False},
    )
    assert reopened.status_code == 200
    assert reopened.json()["request"]["status"] == "reopened"
    assert reopened.json()["request"]["reopened_count"] == 1

    followup = api_client.post(
        f"/api/v1/requests/{req_id}/follow-up",
        headers=auth_tokens["developer"],
        json={"content": "Actually a config issue in dialer_policy.json as well.", "run_agent": True},
    )
    assert followup.status_code == 200
    classifications = followup.json()["classifications"]
    assert len(classifications) >= 2
    assert classifications[0]["is_reclassification"] is True
    assert classifications[0]["category"] == "configuration_operational_issue"


def test_prd_all_sections_and_preserve_approved_decision_on_conflict(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], test_workspace: dict[str, Path]
) -> None:
    app.state.llm_override = ScriptedOrchestratorLLM(test_workspace["sample_dir"])

    # Step 1: Broad productivity request -> dynamic clarifying questions
    r1 = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Improve agent productivity using AI",
            "description": "Use AI to help collection agents.",
        },
    )
    assert r1.status_code == 201
    req_id = r1.json()["request"]["id"]
    assert r1.json()["request"]["status"] == "gathering_requirements"
    assert r1.json()["request"]["sufficient_context"] is False

    # Step 2: Answer clarifying questions -> full PRD generated
    r2 = api_client.post(
        f"/api/v1/requests/{req_id}/messages",
        headers=auth_tokens["requester"],
        json={
            "content": "Start with pre-call brief and wrap-up notes. Target 25% AHT reduction with human review.",
            "message_type": "clarification_answer",
        },
    )
    assert r2.status_code == 200
    prd = r2.json()["prds"][0]
    for field in (
        "problem",
        "users",
        "objectives",
        "requirements",
        "alternatives",
        "edge_cases",
        "dependencies",
        "acceptance_criteria",
        "success_metrics",
    ):
        assert prd[field], f"Missing PRD field: {field}"

    # Manager approves PRD v1
    apr1 = r2.json()["approvals"][0]["id"]
    assert api_client.post(
        f"/api/v1/approvals/{apr1}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "PRD v1 approved"},
    ).status_code == 200

    # Step 3: Conflicting stakeholder input arrives -> prior approved PRD v1 MUST remain preserved!
    r3 = api_client.post(
        f"/api/v1/requests/{req_id}/messages",
        headers=auth_tokens["requester"],
        json={
            "content": "Conflicting demand: Ops wants 9 PM calling and auto-send AI promises vs Legal 7 PM cutoff.",
            "message_type": "follow_up",
        },
    )
    assert r3.status_code == 200
    bundle = r3.json()
    assert bundle["request"]["status"] == "conflict_review"
    conf = bundle["conflicts"][0]
    assert conf["affects_approved_decision"] is True
    assert conf["prior_approved_prd_id"] == prd["id"]
    assert next(p for p in bundle["prds"] if p["id"] == prd["id"])["status"] == "approved"

    # Developer cannot unilaterally replace an approved decision; queues manager approval
    dev_res = api_client.post(
        f"/api/v1/conflicts/{conf['id']}/resolve",
        headers=auth_tokens["developer"],
        json={
            "chosen_direction": "Keep 7 PM cutoff and human review",
            "resolution_notes": "Proposing resolution for manager sign-off",
            "replace_approved_decision": True,
        },
    )
    assert dev_res.status_code == 200
    assert dev_res.json()["requires_manager_approval"] is True
    override_apr_id = dev_res.json()["approval_id"]

    # Manager approves conflict override -> prior PRD becomes superseded
    mgr_approve = api_client.post(
        f"/api/v1/approvals/{override_apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Authorized decision replacement"},
    )
    assert mgr_approve.status_code == 200
    final_bundle = api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["manager"]).json()
    assert next(p for p in final_bundle["prds"] if p["id"] == prd["id"])["status"] == "superseded"


def test_escalation_on_failed_tests_and_manual_ticket_escalation(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], test_workspace: dict[str, Path]
) -> None:
    app.state.llm_override = ScriptedOrchestratorLLM(test_workspace["sample_dir"])

    res = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Hardship settlement payoff drops below 85% floor",
            "description": "Settlement calculator violates regulatory 85% principal floor.",
            "priority": "critical",
        },
    )
    assert res.status_code == 201
    bundle = res.json()
    assert bundle["request"]["status"] == "escalated"
    assert bundle["tickets"][0]["status"] == "escalated"
    assert len(bundle["patches"]) == 2
    assert all(not tr["passed"] for tr in bundle["test_runs"])
    assert any(a["action"] == "escalated" for a in bundle["audit_logs"])
