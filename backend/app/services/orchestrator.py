"""Autonomous Product & Engineering Orchestrator built on SQLAlchemy + Gemini + SandboxToolKit."""

from __future__ import annotations

import json
from typing import Any, Literal
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.config import get_config
from backend.app.database import next_prefixed_id, utc_now_iso
from backend.app.errors import ConflictStateError, NotFoundError, ToolSandboxError
from backend.app.models import (
    Approval,
    Classification,
    Conflict,
    Conversation,
    Investigation,
    Message,
    PRD,
    RequestRecord,
    Ticket,
    User,
)
from backend.app.services.audit import log_audit
from backend.app.services.knowledge import retrieve_knowledge_records
from backend.app.services.llm import LLMProvider, get_llm_provider
from backend.app.tools.sandbox_tools import SandboxToolKit


# ---------------------------------------------------------------------------
# Strict Pydantic Schemas for Structured Gemini Reasoning
# ---------------------------------------------------------------------------


class KeyValueItem(BaseModel):
    key: str
    value: str


class DetectedConflictOutput(BaseModel):
    title: str
    description: str
    party_a_name: str
    party_a_position: str
    party_b_name: str
    party_b_position: str
    impact_dimensions: list[str]
    ai_tradeoff_analysis: str
    recommended_resolution: str
    affects_approved_decision: bool = False


class RequirementAndTriageOutput(BaseModel):
    classification: Literal[
        "bug",
        "feature",
        "enhancement",
        "configuration_operational_issue",
        "duplicate",
    ]
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    supporting_evidence: list[str] = Field(default_factory=list)
    duplicate_of_request_id: str | None = None
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    extracted_requirements: list[KeyValueItem] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    user_confirmed_facts: list[str] = Field(default_factory=list)
    kb_background_facts: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    preliminary_discovery_summary: str = ""
    sufficient_context: bool = True
    needs_investigation: bool = False
    should_generate_prd: bool = False
    detected_conflicts: list[DetectedConflictOutput] = Field(default_factory=list)


class InvestigationReportOutput(BaseModel):
    issue_nature: Literal[
        "software_bug",
        "configuration_problem",
        "compliance_restriction",
        "ambiguous",
    ] = "software_bug"
    reproduction_status: Literal["reproduced", "not_reproduced", "not_applicable", "failed"] = "reproduced"
    reproduction_summary: str = ""
    evidence_summary: str
    root_cause: str
    is_intended_configuration: bool = False
    refined_classification: Literal[
        "bug",
        "feature",
        "enhancement",
        "configuration_operational_issue",
        "duplicate",
    ] | None = None
    reclassification_rationale: str = ""
    can_propose_code_patch: bool = False
    target_file: str | None = None
    test_target: str = "tests"
    suggested_fix_approach: str = ""
    should_generate_prd: bool = False
    skipped_tool_rationales: list[KeyValueItem] = Field(default_factory=list)


class PRDStructuredOutput(BaseModel):
    title: str
    problem: str
    users: list[str]
    objectives: list[str]
    requirements: list[str]
    alternatives: list[str]
    edge_cases: list[str]
    dependencies: list[str]
    acceptance_criteria: list[str]
    success_metrics: list[str]
    unresolved_assumptions: list[str] = Field(default_factory=list)
    content_markdown: str


class CodeEditItem(BaseModel):
    old_text: str
    new_text: str


class PatchSynthesisOutput(BaseModel):
    cannot_resolve_safely: bool = False
    escalation_reason: str = ""
    target_file: str
    summary: str
    edits: list[CodeEditItem] = Field(default_factory=list)
    proposed_content: str = ""
    test_target: str = "tests"


class FailureHypothesisRevision(BaseModel):
    failure_analysis: str
    revised_hypothesis: str
    should_retry: bool = True
    escalation_reason: str = ""


INVESTIGATION_TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "list_sample_files",
        "description": "List files inside the safe local sample application (sample_app).",
        "parameters": {
            "type": "object",
            "properties": {"rationale": {"type": "string", "description": "Why this tool is selected now."}},
        },
    },
    {
        "name": "search_codebase",
        "description": "Search sample_app files for a keyword or symbol.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "file_glob": {"type": "string"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "read_file_lines",
        "description": "Read bounded lines from a file inside sample_app.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "query_app_logs",
        "description": "Search structured JSONL logs in sample_app/logs/app.log.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "level": {"type": "string"},
                "limit": {"type": "integer"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
        },
    },
    {
        "name": "query_sample_db",
        "description": "Run read-only SELECT/PRAGMA query against sample_app/data/collections.db.",
        "parameters": {
            "type": "object",
            "properties": {
                "sql_query": {"type": "string"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
            "required": ["sql_query"],
        },
    },
    {
        "name": "get_app_config",
        "description": "Read configuration file inside sample_app (e.g. config/dialer_policy.json).",
        "parameters": {
            "type": "object",
            "properties": {
                "config_file": {"type": "string"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
        },
    },
    {
        "name": "reproduce_issue",
        "description": "Reproduce an issue in an isolated clone of sample_app by invoking a whitelisted service function.",
        "parameters": {
            "type": "object",
            "properties": {
                "module_path": {"type": "string"},
                "callable_name": {"type": "string"},
                "kwargs": {"type": "object"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
            "required": ["module_path", "callable_name"],
        },
    },
    {
        "name": "retrieve_knowledge",
        "description": "Retrieve historical issues, resolutions, and business rules with source references and freshness status.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "run_project_tests",
        "description": "Run sample_app automated pytest suite in an isolated sandbox copy (without modifying original files).",
        "parameters": {
            "type": "object",
            "properties": {
                "test_target": {"type": "string", "description": "Relative test file or directory inside sample_app, e.g. 'tests/test_dashboard.py'."},
                "rationale": {"type": "string", "description": "Why this tool is selected now."},
            },
        },
    },
]


class ResolveOrchestrator:
    """Reusable autonomous workflows for ResolveAI."""

    def __init__(
        self,
        session: Session,
        *,
        actor_user: User,
        llm: LLMProvider | None = None,
        toolkit: SandboxToolKit | None = None,
    ):
        self.session = session
        self.actor_user = actor_user
        self.llm = llm or get_llm_provider()
        self.toolkit = toolkit or SandboxToolKit(
            session,
            actor_user_id=actor_user.id,
            actor_role=actor_user.role,
            actor_name=actor_user.display_name,
        )
        self.cfg = get_config()

    def _get_request_and_conv(self, request_id: str) -> tuple[RequestRecord, Conversation]:
        req = self.session.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
        if not req:
            raise NotFoundError("Request", request_id)
        conv = self.session.execute(select(Conversation).where(Conversation.request_id == request_id)).scalar_one_or_none()
        if not conv:
            conv = Conversation(
                id=next_prefixed_id(self.session, Conversation, "CONV"),
                request_id=request_id,
                title=req.title,
                status="active",
                created_at=utc_now_iso(),
                updated_at=utc_now_iso(),
            )
            self.session.add(conv)
            self.session.flush()
        return req, conv

    def _add_message(
        self,
        *,
        req: RequestRecord,
        conv: Conversation,
        sender_user_id: str | None,
        sender_role: str,
        sender_name: str,
        message_type: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> Message:
        msg = Message(
            conversation_id=conv.id,
            request_id=req.id,
            sender_user_id=sender_user_id,
            sender_role=sender_role,
            sender_name=sender_name,
            message_type=message_type,
            content=content,
            metadata_json=json.dumps(metadata or {}),
            created_at=utc_now_iso(),
        )
        self.session.add(msg)
        conv.updated_at = utc_now_iso()
        self.session.flush()
        return msg

    def _record_classification(
        self,
        *,
        req: RequestRecord,
        category: str,
        confidence: float,
        rationale: str,
        supporting_evidence: list[str],
        duplicate_of_request_id: str | None = None,
        created_by: str = "resolveai",
    ) -> Classification:
        prev_current = self.session.execute(
            select(Classification).where(Classification.request_id == req.id, Classification.is_current.is_(True))
        ).scalar_one_or_none()

        is_reclass = prev_current is not None and prev_current.category != category
        if prev_current is not None:
            if prev_current.category == category and prev_current.rationale == rationale:
                return prev_current
            prev_current.is_current = False

        cls_obj = Classification(
            id=next_prefixed_id(self.session, Classification, "CLS"),
            request_id=req.id,
            category=category,
            confidence=confidence,
            rationale=rationale,
            supporting_evidence_json=json.dumps(supporting_evidence),
            duplicate_of_request_id=duplicate_of_request_id,
            is_reclassification=is_reclass,
            is_current=True,
            created_by=created_by,
            created_at=utc_now_iso(),
        )
        self.session.add(cls_obj)
        req.current_classification = category
        req.duplicate_of_request_id = duplicate_of_request_id
        req.updated_at = utc_now_iso()
        self.session.flush()

        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=self.actor_user.id if created_by != "resolveai" else None,
            actor_role="agent" if created_by == "resolveai" else self.actor_user.role,
            actor_name="ResolveAI" if created_by == "resolveai" else self.actor_user.display_name,
            event_type="ai_decision",
            action="reclassified" if is_reclass else "classified",
            details={
                "classification_id": cls_obj.id,
                "previous_category": prev_current.category if prev_current else None,
                "category": category,
                "confidence": confidence,
                "rationale": rationale,
                "supporting_evidence": supporting_evidence,
            },
        )
        return cls_obj

    def _ensure_ticket(self, req: RequestRecord, classification: str, priority: str) -> Ticket:
        existing = self.session.execute(
            select(Ticket).where(Ticket.request_id == req.id).order_by(desc(Ticket.created_at))
        ).scalars().first()
        type_map = {
            "bug": "bug",
            "feature": "feature",
            "enhancement": "enhancement",
            "configuration_operational_issue": "operational",
            "duplicate": "operational",
        }
        tkt_type = type_map.get(classification, "operational")
        now = utc_now_iso()
        if existing:
            existing.ticket_type = tkt_type
            existing.priority = priority
            existing.updated_at = now
            self.session.flush()
            return existing

        tkt = Ticket(
            id=next_prefixed_id(self.session, Ticket, "TKT"),
            request_id=req.id,
            title=req.title,
            ticket_type=tkt_type,
            status="open",
            priority=priority,
            created_at=now,
            updated_at=now,
        )
        self.session.add(tkt)
        self.session.flush()
        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=None,
            actor_role="agent",
            actor_name="ResolveAI",
            event_type="state_transition",
            action="ticket_created",
            details={"ticket_id": tkt.id, "ticket_type": tkt_type, "priority": priority},
        )
        return tkt

    def _create_approval(
        self,
        *,
        req: RequestRecord,
        ticket: Ticket | None,
        action_type: str,
        target_id: str,
        summary: str,
        required_role: str = "manager",
        risk_level: str = "medium",
    ) -> Approval:
        existing = self.session.execute(
            select(Approval).where(
                Approval.request_id == req.id,
                Approval.action_type == action_type,
                Approval.target_id == target_id,
                Approval.status == "pending",
            )
        ).scalar_one_or_none()
        if existing:
            return existing

        apr = Approval(
            id=next_prefixed_id(self.session, Approval, "APR"),
            request_id=req.id,
            ticket_id=ticket.id if ticket else None,
            action_type=action_type,
            target_id=target_id,
            summary=summary,
            required_role=required_role,
            risk_level=risk_level,
            status="pending",
            requested_by_user_id=self.actor_user.id,
            created_at=utc_now_iso(),
        )
        self.session.add(apr)
        self.session.flush()
        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=self.actor_user.id,
            actor_role="agent",
            actor_name="ResolveAI",
            event_type="approval",
            action="approval_requested",
            details={
                "approval_id": apr.id,
                "action_type": action_type,
                "target_id": target_id,
                "required_role": required_role,
                "risk_level": risk_level,
            },
        )
        return apr

    def _build_context(self, req: RequestRecord, conv: Conversation) -> str:
        messages = self.session.execute(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)
        ).scalars().all()
        recent_requests = self.session.execute(
            select(RequestRecord).where(RequestRecord.id != req.id).order_by(desc(RequestRecord.created_at)).limit(15)
        ).scalars().all()
        kb_records = retrieve_knowledge_records(
            self.session,
            query=f"{req.title} {req.description}",
            include_stale=True,
            limit=5,
        )
        approved_prd = self.session.execute(
            select(PRD).where(PRD.request_id == req.id, PRD.status == "approved").order_by(desc(PRD.version))
        ).scalars().first()
        conflicts = self.session.execute(
            select(Conflict).where(Conflict.request_id == req.id)
        ).scalars().all()

        lines = [
            f"REQUEST ID: {req.id}",
            f"TITLE: {req.title}",
            f"REQUESTER: {req.requester_name}",
            f"STATUS: {req.status}",
            f"CURRENT CLASSIFICATION: {req.current_classification or 'unclassified'}",
            f"DESCRIPTION: {req.description}",
            f"REQUIREMENTS STATE: {req.requirements_json}",
            f"PRIOR APPROVED PRD: {approved_prd.id + ' v' + str(approved_prd.version) + ' - ' + approved_prd.title if approved_prd else 'None'}",
            "\nCONVERSATION HISTORY:",
            *[f"- [{m.sender_role} | {m.sender_name} | {m.message_type}]: {m.content}" for m in messages],
            "\nCONFLICTS ON THIS REQUEST:",
            *([f"- {c.id} ({c.status}): {c.title}" for c in conflicts] or ["- None"]),
            "\nOTHER RECENT REQUESTS (duplicate candidates):",
            *([f"- {r.id}: {r.title} [{r.current_classification} | {r.status}]" for r in recent_requests] or ["- None"]),
            "\nRETRIEVED KNOWLEDGE RECORDS (Reference Only — NOT user-confirmed requirements or verified runtime proof):",
            *(
                [
                    f"- {k['id']} [{k['record_type']} | {k['freshness_status']} | src={k['source_reference']}] "
                    f"{k['title']}: Issue={k['issue_description']} | Resolution={k['resolution']} | Rule={k['business_rule']}"
                    for k in kb_records
                ]
                or ["- None"]
            ),
        ]
        return "\n".join(lines)

    def _record_llm_usage_audits(self, request_id: str, *, stage: str) -> None:
        """Persist actual SDK token usage metadata if returned by the LLM provider; never invent counts."""
        consumer = getattr(self.llm, "consume_usage_events", None)
        if not callable(consumer):
            return
        events = consumer() or []
        for ev in events:
            usage = ev.get("usage")
            if not usage:
                continue
            log_audit(
                self.session,
                request_id=request_id,
                actor_user_id=None,
                actor_role="agent",
                actor_name="ResolveAI",
                event_type="telemetry",
                action="llm_token_usage",
                details={"stage": stage, "model": ev.get("model"), "call_kind": ev.get("call_kind"), **usage},
            )

    def _enforce_requirement_gathering_discipline(
        self,
        req: RequestRecord,
        conv: Conversation,
        triage: RequirementAndTriageOutput,
    ) -> dict[str, Any]:
        """Distinguish confirmed user inputs vs KB reference vs assumptions and prevent premature PRDs."""
        msgs = self.session.execute(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)
        ).scalars().all()
        user_msgs = [m for m in msgs if m.sender_role != "agent"]
        user_text_lower = " ".join(m.content for m in user_msgs).lower()

        prior_req = json.loads(req.requirements_json or "{}")
        prior_captured = dict(prior_req.get("captured") or {})
        merged_captured = {**prior_captured, **{kv.key: kv.value for kv in triage.extracted_requirements}}

        prior_confirmed = list(prior_req.get("user_confirmed_facts") or [])
        for fact in list(triage.user_confirmed_facts) + [m.content for m in user_msgs if m.message_type in {"clarification_answer", "follow_up"}]:
            if fact and fact not in prior_confirmed:
                prior_confirmed.append(fact)

        if triage.classification in {"feature", "enhancement"} and not triage.detected_conflicts:
            rationale_lower = triage.rationale.lower()
            llm_admits_gap = bool(triage.missing_information or triage.clarifying_questions) or any(
                marker in rationale_lower
                for marker in ("lacks ", "too vague", "too high-level", "insufficient", "unclear", "not enough detail", "missing ")
            )
            has_clarification_turn = len(user_msgs) >= 2
            word_count = len(user_text_lower.split())
            has_problem_signal = any(k in user_text_lower for k in ("problem", "bottleneck", "spend", "manual", "handle time", "workflow", "delay"))
            has_user_signal = any(k in user_text_lower for k in ("users", "collection agents", "supervisors", "roles", "team", "staff"))
            has_baseline_outcome = any(k in user_text_lower for k in ("baseline", "currently", "minutes", "aht", "expected outcome", "target", "reduce"))
            dimensions_covered = sum([has_problem_signal, has_user_signal, has_baseline_outcome])

            if (not has_clarification_turn and (llm_admits_gap or (word_count < 18 and dimensions_covered < 3))):
                triage.sufficient_context = False
                triage.should_generate_prd = False
                if not triage.missing_information:
                    triage.missing_information = [
                        "business_problem_and_bottleneck",
                        "affected_users",
                        "current_baseline",
                        "expected_measurable_outcome",
                    ]
                if not triage.clarifying_questions:
                    triage.clarifying_questions = [
                        "What specific operational bottleneck or agent workflow problem are you targeting?",
                        "Which user roles/teams are affected, and approximately how many users?",
                        "What is the current measured baseline and the desired measurable outcome?",
                    ]
                if not triage.preliminary_discovery_summary:
                    triage.preliminary_discovery_summary = (
                        "Preliminary Discovery Summary (NOT an approved or implementation-ready PRD): "
                        f"Initial request expresses goal '{req.description}'. Historical KB context is reference-only until user scope, baseline, and outcomes are confirmed."
                    )

        if not triage.sufficient_context:
            triage.should_generate_prd = False
            if triage.classification in {"feature", "enhancement"} and not triage.clarifying_questions:
                triage.clarifying_questions = [
                    "Please clarify the concrete business problem, affected users, baseline metrics, and expected outcome."
                ]

        return {
            "captured": merged_captured,
            "user_confirmed_facts": prior_confirmed,
            "kb_background_facts": list(triage.kb_background_facts),
            "assumptions": list(triage.assumptions),
            "preliminary_discovery_summary": triage.preliminary_discovery_summary,
            "missing_information": list(triage.missing_information),
            "clarifying_questions": list(triage.clarifying_questions),
        }

    def _should_force_readonly_operational_investigation(
        self,
        req: RequestRecord,
        conv: Conversation,
        triage: RequirementAndTriageOutput,
    ) -> bool:
        """Allow safe read-only verification before halting operational/policy restriction requests in gathering_requirements."""
        if triage.classification == "duplicate" or triage.detected_conflicts:
            return False
        existing_inv = self.session.execute(
            select(func.count(Investigation.id)).where(Investigation.request_id == req.id)
        ).scalar_one()
        if existing_inv > 0:
            return False

        msgs = self.session.execute(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)
        ).scalars().all()
        user_text = " ".join(m.content for m in msgs if m.sender_role != "agent").lower()
        op_signals = ("not allowing", "blocked", "after 7 pm", "7 pm", "19:00", "dialer", "calling", "cutoff", "restriction", "window")
        return triage.classification == "configuration_operational_issue" or (
            triage.classification == "bug" and any(sig in user_text for sig in op_signals)
        )

    def run_workflow(self, request_id: str) -> dict[str, Any]:
        """Run or resume dynamic requirement gathering, classification/reclassification, conflict review, investigation, PRD, and sandbox fix."""
        req, conv = self._get_request_and_conv(request_id)
        context_text = self._build_context(req, conv)

        triage_raw = self.llm.generate_structured(
            system_prompt=(
                "You are ResolveAI, an autonomous AI Product & Engineering Agent.\n"
                "Inspect the user-supplied conversation history, prior approved decisions, and historical knowledge records.\n"
                "CRITICAL RULES:\n"
                "1. Dynamic requirement gathering (do NOT invent user requirements from KB matches):\n"
                "   - Historical KB records are reference context ONLY. Matching a KB record NEVER proves the user's business problem, "
                "     affected users, baseline, or desired outcome.\n"
                "   - Explicitly separate user_confirmed_facts, kb_background_facts, assumptions, missing_information, and clarifying_questions.\n"
                "   - For feature/enhancement requests: unless USER messages explicitly state business problem/bottleneck, affected users, "
                "     current baseline/scope, and measurable expected outcome, set sufficient_context=false, should_generate_prd=false, and ask contextual questions. "
                "     You may provide a brief preliminary_discovery_summary (clearly marked preliminary, NOT an approved PRD).\n"
                "   - For vague bug reports lacking specific affected metrics, observed vs expected values, or timeframe "
                "     (e.g. 'dashboard showing incorrect numbers' with no details), set sufficient_context=false and ask 2-3 contextual questions.\n"
                "2. Operational/compliance restrictions MUST trigger read-only verification first:\n"
                "   - For operational/configuration restrictions (e.g. 'system is not allowing agents to call customers after 7 PM'), "
                "     NEVER assume a KB record proves runtime config/code is correct, and NEVER stall in gathering_requirements asking for "
                "     policy-override approval before inspecting the app! Set sufficient_context=true and needs_investigation=true so read-only tools verify config, code, and logs.\n"
                "3. Classify into bug, feature, enhancement, configuration_operational_issue, or duplicate with rationale and supporting_evidence. "
                "If new messages change the true nature of the request, reclassify accordingly.\n"
                "4. Detect stakeholder or policy conflicts. If a new stakeholder demand contradicts another stakeholder or an existing approved PRD, "
                "flag detected_conflicts (and set affects_approved_decision=true when a prior approved PRD exists).\n"
                "5. Set needs_investigation=true when sufficient context exists for bugs or operational/configuration issues; "
                "set should_generate_prd=true for feature/enhancement ONLY when sufficient_context=true."
            ),
            user_prompt=context_text,
            schema_model=RequirementAndTriageOutput,
        )
        self._record_llm_usage_audits(req.id, stage="triage")
        triage = RequirementAndTriageOutput.model_validate(triage_raw)

        req_payload = self._enforce_requirement_gathering_discipline(req, conv, triage)
        if self._should_force_readonly_operational_investigation(req, conv, triage):
            triage.sufficient_context = True
            triage.needs_investigation = True

        req.requirements_json = json.dumps(req_payload)
        req.sufficient_context = triage.sufficient_context
        req.priority = triage.priority
        req.updated_at = utc_now_iso()

        self._record_classification(
            req=req,
            category=triage.classification,
            confidence=triage.confidence,
            rationale=triage.rationale,
            supporting_evidence=triage.supporting_evidence,
            duplicate_of_request_id=triage.duplicate_of_request_id,
        )
        ticket = self._ensure_ticket(req, triage.classification, triage.priority)

        # Duplicate resolution
        if triage.classification == "duplicate" and triage.duplicate_of_request_id:
            req.status = "resolved"
            ticket.status = "resolved"
            self._add_message(
                req=req,
                conv=conv,
                sender_user_id=None,
                sender_role="agent",
                sender_name="ResolveAI",
                message_type="agent_update",
                content=(
                    f"Classified as **duplicate** of `{triage.duplicate_of_request_id}` "
                    f"({triage.confidence:.0%} confidence). Rationale: {triage.rationale}"
                ),
            )
            return {"request_id": req.id, "status": req.status, "classification": "duplicate"}

        # Check approved PRD preservation if conflicts detected
        prior_approved_prd = self.session.execute(
            select(PRD).where(PRD.request_id == req.id, PRD.status == "approved").order_by(desc(PRD.version))
        ).scalars().first()

        if triage.detected_conflicts:
            existing_titles = {
                c.title.lower()
                for c in self.session.execute(
                    select(Conflict).where(Conflict.request_id == req.id, Conflict.status != "resolved")
                ).scalars().all()
            }
            created_conf_ids: list[str] = []
            for item in triage.detected_conflicts:
                if item.title.lower() in existing_titles:
                    continue
                affects_approved = item.affects_approved_decision or (prior_approved_prd is not None)
                conf = Conflict(
                    id=next_prefixed_id(self.session, Conflict, "CONF"),
                    request_id=req.id,
                    title=item.title,
                    description=item.description,
                    party_a_name=item.party_a_name,
                    party_a_position=item.party_a_position,
                    party_b_name=item.party_b_name,
                    party_b_position=item.party_b_position,
                    impact_dimensions_json=json.dumps(item.impact_dimensions),
                    ai_tradeoff_analysis=item.ai_tradeoff_analysis,
                    recommended_resolution=item.recommended_resolution,
                    affects_approved_decision=affects_approved,
                    prior_approved_prd_id=prior_approved_prd.id if prior_approved_prd else None,
                    status="open",
                    created_at=utc_now_iso(),
                )
                self.session.add(conf)
                self.session.flush()
                created_conf_ids.append(conf.id)
                log_audit(
                    self.session,
                    request_id=req.id,
                    actor_user_id=None,
                    actor_role="agent",
                    actor_name="ResolveAI",
                    event_type="conflict",
                    action="conflict_detected",
                    details={
                        "conflict_id": conf.id,
                        "title": conf.title,
                        "affects_approved_decision": affects_approved,
                        "prior_approved_prd_id": conf.prior_approved_prd_id,
                    },
                )

            req.status = "conflict_review"
            ticket.status = "blocked"
            # Preserve prior approved PRD untouched; only block unapproved drafts
            draft_prds = self.session.execute(
                select(PRD).where(PRD.request_id == req.id, PRD.status.in_(["draft", "pending_approval"]))
            ).scalars().all()
            for dp in draft_prds:
                dp.status = "blocked_by_conflict"
                dp.updated_at = utc_now_iso()

            if created_conf_ids:
                self._add_message(
                    req=req,
                    conv=conv,
                    sender_user_id=None,
                    sender_role="agent",
                    sender_name="ResolveAI",
                    message_type="agent_update",
                    content=(
                        "Stakeholder/policy conflict detected. Execution is paused while preserving any previously approved decisions:\n"
                        + "\n".join(
                            f"- **{c.title}**: {c.party_a_name} ({c.party_a_position}) vs {c.party_b_name} ({c.party_b_position})"
                            for c in triage.detected_conflicts
                        )
                    ),
                )
            return {"request_id": req.id, "status": "conflict_review", "conflict_ids": created_conf_ids}

        # Block if unresolved conflicts already exist
        open_conflicts = self.session.execute(
            select(Conflict).where(Conflict.request_id == req.id, Conflict.status.in_(["open", "pending_manager_approval"]))
        ).scalars().all()
        if open_conflicts:
            req.status = "conflict_review"
            return {"request_id": req.id, "status": "conflict_review"}

        # Dynamic requirement gathering gate
        if not triage.sufficient_context and triage.clarifying_questions:
            req.status = "gathering_requirements"
            q_lines = "\n".join(f"{i}. {q}" for i, q in enumerate(triage.clarifying_questions, start=1))
            sections = [
                f"Classified as **{triage.classification}** ({triage.confidence:.0%} confidence). "
                f"Missing information: {', '.join(triage.missing_information) or 'scope/criteria'}."
            ]
            if req_payload.get("user_confirmed_facts"):
                sections.append("User-confirmed facts:\n" + "\n".join(f"- {f}" for f in req_payload["user_confirmed_facts"]))
            if req_payload.get("assumptions"):
                sections.append("Open assumptions (unconfirmed):\n" + "\n".join(f"- {a}" for a in req_payload["assumptions"]))
            if req_payload.get("preliminary_discovery_summary"):
                sections.append(
                    f"**Preliminary Discovery Summary (Not an approved or implementation-ready PRD):**\n"
                    f"{req_payload['preliminary_discovery_summary']}"
                )
            sections.append(f"Please clarify:\n{q_lines}")
            self._add_message(
                req=req,
                conv=conv,
                sender_user_id=None,
                sender_role="agent",
                sender_name="ResolveAI",
                message_type="clarifying_questions",
                content="\n\n".join(sections),
                metadata={
                    "questions": triage.clarifying_questions,
                    "missing": triage.missing_information,
                    "user_confirmed_facts": req_payload.get("user_confirmed_facts", []),
                    "assumptions": req_payload.get("assumptions", []),
                    "preliminary_discovery_summary": req_payload.get("preliminary_discovery_summary", ""),
                },
            )
            log_audit(
                self.session,
                request_id=req.id,
                actor_user_id=None,
                actor_role="agent",
                actor_name="ResolveAI",
                event_type="ai_decision",
                action="clarifying_questions_asked",
                details={
                    "questions": triage.clarifying_questions,
                    "missing": triage.missing_information,
                    "assumptions": req_payload.get("assumptions", []),
                },
            )
            return {"request_id": req.id, "status": req.status, "questions": triage.clarifying_questions}

        # Investigation workflow
        investigation_report: InvestigationReportOutput | None = None
        if triage.needs_investigation:
            investigation_report = self.investigate_request(req.id)

        effective_class = req.current_classification or triage.classification
        is_bug_with_patch_or_recovery = (
            effective_class == "bug"
            and investigation_report is not None
            and (investigation_report.can_propose_code_patch or investigation_report.issue_nature == "software_bug")
        )
        if (
            triage.sufficient_context
            and not is_bug_with_patch_or_recovery
            and (
                triage.should_generate_prd
                or (investigation_report and investigation_report.should_generate_prd)
                or effective_class in {"feature", "enhancement"}
            )
        ):
            self.generate_prd(req.id)

        if (
            investigation_report
            and investigation_report.can_propose_code_patch
            and investigation_report.target_file
            and investigation_report.issue_nature != "compliance_restriction"
            and not investigation_report.is_intended_configuration
        ):
            return self.propose_and_test_fix(
                request_id=req.id,
                target_file=investigation_report.target_file,
                test_target=investigation_report.test_target,
                fix_guidance=investigation_report.suggested_fix_approach,
            )

        if investigation_report and (
            investigation_report.issue_nature == "compliance_restriction"
            or investigation_report.is_intended_configuration
            or effective_class == "configuration_operational_issue"
        ):
            req.status = "awaiting_approval"
            ticket.status = "awaiting_approval"
            apr = self._create_approval(
                req=req,
                ticket=ticket,
                action_type="apply_config_change",
                target_id=req.id,
                summary=(
                    f"Compliance/config review ({investigation_report.issue_nature}): "
                    f"{investigation_report.root_cause}"
                ),
                required_role="manager",
                risk_level="high" if investigation_report.issue_nature == "compliance_restriction" else "low",
            )
            self._add_message(
                req=req,
                conv=conv,
                sender_user_id=None,
                sender_role="agent",
                sender_name="ResolveAI",
                message_type="agent_update",
                content=(
                    f"**Policy / Configuration Decision ({investigation_report.issue_nature})**\n\n"
                    f"Verified from application artifacts (`{investigation_report.target_file or 'sample_app/config'}`): "
                    f"{investigation_report.root_cause} No automated bypass or code patch was proposed. "
                    f"Authorized stakeholder approval **{apr.id}** is required before changing policy or configuration."
                ),
                metadata={"approval_id": apr.id, "issue_nature": investigation_report.issue_nature},
            )
            return {"request_id": req.id, "status": req.status, "approval_id": apr.id}

        return {"request_id": req.id, "status": req.status}

    def investigate_request(self, request_id: str) -> InvestigationReportOutput:
        """Investigate issue using codebase, log, DB, config, reproduction, and knowledge tools."""
        req, conv = self._get_request_and_conv(request_id)
        req.status = "investigating"
        req.updated_at = utc_now_iso()
        context_text = self._build_context(req, conv)

        has_app_log = (self.toolkit.sample_app_dir / "logs" / "app.log").exists()
        selected_tool_records: list[dict[str, Any]] = []

        def execute_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
            rationale = str(args.get("rationale") or "").strip()
            dispatch = {
                "list_sample_files": lambda _a: self.toolkit.list_sample_files(request_id=req.id),
                "search_codebase": lambda a: self.toolkit.search_codebase(
                    query=str(a.get("query", "")),
                    file_glob=str(a.get("file_glob", "*.py")),
                    request_id=req.id,
                ),
                "read_file_lines": lambda a: self.toolkit.read_file_lines(
                    file_path=str(a["file_path"]),
                    start_line=int(a.get("start_line", 1)),
                    end_line=int(a.get("end_line", 150)),
                    request_id=req.id,
                ),
                "query_app_logs": lambda a: self.toolkit.query_app_logs(
                    query=str(a.get("query", "")),
                    level=a.get("level"),
                    limit=int(a.get("limit", 25)),
                    request_id=req.id,
                ),
                "query_sample_db": lambda a: self.toolkit.query_sample_db(
                    sql_query=str(a["sql_query"]),
                    request_id=req.id,
                ),
                "get_app_config": lambda a: self.toolkit.get_app_config(
                    config_file=str(a.get("config_file", "config/dialer_policy.json")),
                    request_id=req.id,
                ),
                "reproduce_issue": lambda a: self.toolkit.reproduce_issue(
                    module_path=str(a["module_path"]),
                    callable_name=str(a["callable_name"]),
                    kwargs=dict(a.get("kwargs") or {}),
                    request_id=req.id,
                ),
                "retrieve_knowledge": lambda a: self.toolkit.retrieve_knowledge(
                    query=str(a.get("query", "")),
                    limit=int(a.get("limit", 5)),
                    request_id=req.id,
                ),
                "run_project_tests": lambda a: self.toolkit.run_project_tests(
                    request_id=req.id,
                    test_target=str(a.get("test_target", "tests")),
                ),
            }
            if name not in dispatch:
                raise ToolSandboxError(f"Unknown investigation tool: {name}")
            selected_tool_records.append(
                {
                    "tool": name,
                    "rationale": rationale or f"Selected during investigation with args={list(args.keys())}",
                }
            )
            return dispatch[name](args)

        log_guidance = (
            "IMPORTANT: sample_app/logs/app.log exists — inspect relevant application logs using `query_app_logs` during bug or operational block investigations. "
            if has_app_log
            else ""
        )
        loop_result = self.llm.run_tool_loop(
            system_prompt=(
                "You are ResolveAI's principal investigator. Never rely solely on knowledge-base matches without inspecting the live sandbox artifacts. "
                "Inspect source code (`read_file_lines`/`search_codebase`), configuration (`get_app_config` / `BUSINESS_RULES.md`), "
                f"{log_guidance}"
                "sample database (`query_sample_db` for data/metrics), knowledge records (`retrieve_knowledge`), `reproduce_issue`, and `run_project_tests`. "
                "Pass a concise `rationale` argument explaining why each selected tool is needed."
            ),
            user_prompt=context_text,
            tool_declarations=INVESTIGATION_TOOL_DECLARATIONS,
            tool_executor=execute_tool,
            max_steps=self.cfg.max_tool_steps,
        )
        self._record_llm_usage_audits(req.id, stage="investigation_tools")

        trace_json = json.dumps(loop_result["tool_trace"], indent=2)
        report_raw = self.llm.generate_structured(
            system_prompt=(
                "Synthesize the investigation strictly from observed tool outputs. "
                "Classify `issue_nature` carefully:\n"
                "- `compliance_restriction`: the system is ALREADY intentionally blocking a prohibited action to uphold compliance "
                "(e.g. dialer 7 PM window block in config/dialer_policy.json); set is_intended_configuration=true, can_propose_code_patch=false.\n"
                "- `configuration_problem`: unintended misconfiguration in config/settings.\n"
                "- `software_bug`: the codebase currently violates expected behavior or fails a test invariant (e.g. services/settlement.py or services/dashboard.py), "
                "even if competing contracts might require escalation after testing; set can_propose_code_patch=true and should_generate_prd=false.\n"
                "NEVER recommend removing or bypassing a `compliance_restriction` automatically. "
                "Include reproduction_status, evidence_summary, root_cause, refined_classification (if evidence changed classification), "
                "can_propose_code_patch, target_file, test_target (e.g. 'tests/test_dashboard.py' or 'tests/test_settlement.py'), and `skipped_tool_rationales` "
                "(listing `{key: tool_name, value: reason}` for any declared tools not called)."
            ),
            user_prompt=f"{context_text}\n\nTOOL EXECUTION TRACE:\n{trace_json}\n\nSUMMARY:\n{loop_result['final_text']}",
            schema_model=InvestigationReportOutput,
        )
        self._record_llm_usage_audits(req.id, stage="investigation_synthesis")
        report = InvestigationReportOutput.model_validate(report_raw)

        executed_tool_names = {entry["tool"] for entry in selected_tool_records}
        llm_skip_reasons = {kv.key: kv.value for kv in report.skipped_tool_rationales}
        skipped_tool_records = [
            {
                "tool": decl["name"],
                "reason": llm_skip_reasons.get(
                    decl["name"],
                    "Skipped: primary evidence already obtained from selected tools",
                ),
            }
            for decl in INVESTIGATION_TOOL_DECLARATIONS
            if decl["name"] not in executed_tool_names
        ]
        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=None,
            actor_role="agent",
            actor_name="ResolveAI",
            event_type="ai_decision",
            action="investigation_tool_audit",
            details={
                "selected_tools": selected_tool_records,
                "skipped_tools": skipped_tool_records,
            },
        )

        # Safety invariant: never permit automated patching of a compliance restriction
        if report.issue_nature == "compliance_restriction":
            report.is_intended_configuration = True
            report.can_propose_code_patch = False

        inv = Investigation(
            id=next_prefixed_id(self.session, Investigation, "INV"),
            request_id=req.id,
            issue_nature=report.issue_nature,
            reproduction_status=report.reproduction_status,
            reproduction_summary=report.reproduction_summary,
            evidence_summary=report.evidence_summary,
            root_cause=report.root_cause,
            is_intended_configuration=report.is_intended_configuration,
            target_file=report.target_file,
            tool_trace_json=trace_json,
            created_at=utc_now_iso(),
        )
        self.session.add(inv)

        if report.refined_classification and report.refined_classification != req.current_classification:
            self._record_classification(
                req=req,
                category=report.refined_classification,
                confidence=0.95,
                rationale=report.reclassification_rationale or report.root_cause,
                supporting_evidence=[report.evidence_summary],
            )
            self._ensure_ticket(req, report.refined_classification, req.priority)

        self._add_message(
            req=req,
            conv=conv,
            sender_user_id=None,
            sender_role="agent",
            sender_name="ResolveAI",
            message_type="agent_update",
            content=(
                f"**Investigation {inv.id}** (reproduction: `{report.reproduction_status}`)\n\n"
                f"{report.evidence_summary}\n\n**Root Cause:** {report.root_cause}"
            ),
            metadata={"investigation_id": inv.id, "tool_calls": len(loop_result["tool_trace"])},
        )
        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=None,
            actor_role="agent",
            actor_name="ResolveAI",
            event_type="ai_decision",
            action="investigation_completed",
            details={
                "investigation_id": inv.id,
                "reproduction_status": report.reproduction_status,
                "target_file": report.target_file,
                "is_intended_configuration": report.is_intended_configuration,
            },
        )
        return report

    def generate_prd(self, request_id: str) -> dict[str, Any]:
        """Generate an implementation-ready PRD preserving any prior approved version."""
        req, conv = self._get_request_and_conv(request_id)
        context_text = self._build_context(req, conv)
        latest_inv = self.session.execute(
            select(Investigation).where(Investigation.request_id == req.id).order_by(desc(Investigation.created_at))
        ).scalars().first()

        prd_raw = self.llm.generate_structured(
            system_prompt=(
                "You are ResolveAI's Principal Product Manager. Produce a complete implementation-ready PRD "
                "including problem, users, objectives, requirements, alternatives, edge_cases, dependencies, "
                "acceptance_criteria, success_metrics, unresolved_assumptions (explicitly labeling any remaining assumptions), "
                "and formatted content_markdown."
            ),
            user_prompt=(
                f"{context_text}\n\nLATEST INVESTIGATION: {latest_inv.evidence_summary if latest_inv else 'N/A'}\n"
                f"ROOT CAUSE: {latest_inv.root_cause if latest_inv else 'N/A'}"
            ),
            schema_model=PRDStructuredOutput,
        )
        prd_out = PRDStructuredOutput.model_validate(prd_raw)
        self._record_llm_usage_audits(req.id, stage="prd_generation")

        latest_prd = self.session.execute(
            select(PRD).where(PRD.request_id == req.id).order_by(desc(PRD.version))
        ).scalars().first()
        prior_approved = self.session.execute(
            select(PRD).where(PRD.request_id == req.id, PRD.status == "approved").order_by(desc(PRD.version))
        ).scalars().first()

        next_version = (latest_prd.version + 1) if latest_prd else 1
        open_conflicts = self.session.execute(
            select(Conflict).where(Conflict.request_id == req.id, Conflict.status.in_(["open", "pending_manager_approval"]))
        ).scalars().all()
        prd_status = "blocked_by_conflict" if open_conflicts else "pending_approval"
        now = utc_now_iso()

        prd = PRD(
            id=next_prefixed_id(self.session, PRD, "PRD"),
            request_id=req.id,
            version=next_version,
            title=prd_out.title,
            status=prd_status,
            problem=prd_out.problem,
            users_json=json.dumps(prd_out.users),
            objectives_json=json.dumps(prd_out.objectives),
            requirements_json=json.dumps(prd_out.requirements),
            alternatives_json=json.dumps(prd_out.alternatives),
            edge_cases_json=json.dumps(prd_out.edge_cases),
            dependencies_json=json.dumps(prd_out.dependencies),
            acceptance_criteria_json=json.dumps(prd_out.acceptance_criteria),
            success_metrics_json=json.dumps(prd_out.success_metrics),
            unresolved_assumptions_json=json.dumps(prd_out.unresolved_assumptions),
            content_markdown=prd_out.content_markdown,
            supersedes_prd_id=prior_approved.id if prior_approved else None,
            created_at=now,
            updated_at=now,
        )
        self.session.add(prd)
        self.session.flush()

        ticket = self._ensure_ticket(req, req.current_classification or "feature", req.priority)
        ticket.linked_prd_id = prd.id
        ticket.status = "blocked" if open_conflicts else "awaiting_approval"
        ticket.updated_at = now

        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=None,
            actor_role="agent",
            actor_name="ResolveAI",
            event_type="ai_decision",
            action="prd_generated",
            details={
                "prd_id": prd.id,
                "version": next_version,
                "status": prd_status,
                "supersedes_prd_id": prd.supersedes_prd_id,
            },
        )

        if not open_conflicts:
            req.status = "awaiting_approval"
            action_type = "supersede_approved_prd" if prior_approved else "approve_prd"
            summary = (
                f"Manager approval required to supersede {prior_approved.id} with {prd.id} (v{next_version}): {prd.title}"
                if prior_approved
                else f"Approve PRD {prd.id} (v{next_version}): {prd.title}"
            )
            self._create_approval(
                req=req,
                ticket=ticket,
                action_type=action_type,
                target_id=prd.id,
                summary=summary,
                required_role="manager",
                risk_level="high" if prior_approved else "medium",
            )
            self._add_message(
                req=req,
                conv=conv,
                sender_user_id=None,
                sender_role="agent",
                sender_name="ResolveAI",
                message_type="agent_update",
                content=f"Generated PRD **{prd.id} (v{next_version})**: *{prd.title}*. Pending authorized manager approval.",
            )

        return {"prd_id": prd.id, "version": next_version, "status": prd_status}

    def propose_and_test_fix(
        self,
        *,
        request_id: str,
        target_file: str,
        test_target: str = "tests",
        fix_guidance: str = "",
    ) -> dict[str, Any]:
        """Synthesize patch, test in isolated sandbox, recover on failure, or escalate."""
        req, conv = self._get_request_and_conv(request_id)
        ticket = self._ensure_ticket(req, req.current_classification or "bug", req.priority)
        latest_inv = self.session.execute(
            select(Investigation).where(Investigation.request_id == req.id).order_by(desc(Investigation.created_at))
        ).scalars().first()

        snapshot = self.toolkit.read_file_lines(target_file, 1, 500, request_id=req.id)
        raw_source = (self.toolkit.sample_app_dir / snapshot["file"]).read_text(encoding="utf-8")

        max_attempts = max(1, self.cfg.max_recovery_attempts)
        previous_failures: list[dict[str, Any]] = []

        for attempt in range(1, max_attempts + 1):
            req.status = "testing"
            req.updated_at = utc_now_iso()
            failure_context = ""
            if previous_failures:
                failure_context = "\n\nPREVIOUS FAILED PATCH ATTEMPTS & PYTEST OUTPUTS:\n" + "\n---\n".join(
                    f"Attempt {f['attempt']} ({f['patch_id']}): {f['summary']}\nSTDOUT:\n{f['stdout']}\nSTDERR:\n{f['stderr']}"
                    for f in previous_failures
                )

            patch_raw = self.llm.generate_structured(
                system_prompt=(
                    "You are ResolveAI's automated software engineer. Prefer supplying exact search-and-replace `edits` "
                    "(old_text -> new_text matching exact lines in CURRENT FILE SOURCE) to preserve formatting and newlines; "
                    "only use `proposed_content` with full multi-line formatting if `edits` is empty. "
                    "Never edit test files. If prior test failures show incompatible invariants/contracts requiring a human "
                    "engineering decision, set cannot_resolve_safely=true and explain escalation_reason."
                ),
                user_prompt=(
                    f"REQUEST: {req.title}\nDESCRIPTION: {req.description}\n"
                    f"ROOT CAUSE: {latest_inv.root_cause if latest_inv else fix_guidance}\n"
                    f"TARGET FILE: {snapshot['file']}\nTEST TARGET: {test_target}\n"
                    f"CURRENT FILE SOURCE:\n```python\n{raw_source}\n```"
                    f"{failure_context}"
                ),
                schema_model=PatchSynthesisOutput,
            )
            plan = PatchSynthesisOutput.model_validate(patch_raw)
            self._record_llm_usage_audits(req.id, stage=f"patch_synthesis_attempt_{attempt}")

            if plan.cannot_resolve_safely:
                return self._escalate_request(
                    req=req,
                    conv=conv,
                    ticket=ticket,
                    reason=plan.escalation_reason or "Automated fix halted due to conflicting contracts.",
                    failed_attempts=previous_failures,
                )

            new_content = raw_source
            if plan.edits:
                for ed in plan.edits:
                    if ed.old_text and ed.old_text in new_content:
                        new_content = new_content.replace(ed.old_text, ed.new_text)
            elif plan.proposed_content:
                new_content = plan.proposed_content

            patch = self.toolkit.propose_patch(
                request_id=req.id,
                target_file=plan.target_file or snapshot["file"],
                proposed_content=new_content,
                summary=plan.summary,
                attempt_number=attempt,
            )
            effective_test_target = test_target if (test_target and test_target != "tests") else (plan.test_target or test_target)
            test_res = self.toolkit.run_isolated_tests(
                request_id=req.id,
                test_target=effective_test_target,
                patch_id=patch["patch_id"],
            )

            if test_res["passed"]:
                req.status = "awaiting_approval"
                req.updated_at = utc_now_iso()
                ticket.linked_patch_id = patch["patch_id"]
                ticket.status = "awaiting_approval"
                ticket.updated_at = utc_now_iso()
                apr = self._create_approval(
                    req=req,
                    ticket=ticket,
                    action_type="apply_patch",
                    target_id=patch["patch_id"],
                    summary=f"Apply tested patch {patch['patch_id']} to {patch['target_file']} ({test_res['passed_tests']} tests passed)",
                    required_role="manager",
                    risk_level="medium",
                )
                self._add_message(
                    req=req,
                    conv=conv,
                    sender_user_id=None,
                    sender_role="agent",
                    sender_name="ResolveAI",
                    message_type="agent_update",
                    content=(
                        f"Patch **{patch['patch_id']}** passed isolated pytest ({test_res['passed_tests']}/{test_res['total_tests']} "
                        f"on attempt {attempt}). Approval **{apr.id}** queued for manager sign-off."
                    ),
                )
                return {
                    "request_id": req.id,
                    "status": req.status,
                    "patch_id": patch["patch_id"],
                    "test_run_id": test_res["test_run_id"],
                    "approval_id": apr.id,
                }

            previous_failures.append(
                {
                    "attempt": attempt,
                    "patch_id": patch["patch_id"],
                    "test_run_id": test_res["test_run_id"],
                    "summary": patch["summary"],
                    "stdout": test_res["stdout"][-2000:],
                    "stderr": test_res["stderr"][-1000:],
                }
            )
            revision_raw = self.llm.generate_structured(
                system_prompt=(
                    "You are ResolveAI's debugging reviewer. Inspect the failed pytest output, revisit the root-cause "
                    "hypothesis, and decide whether a safe retry is appropriate (should_retry=true) or if conflicting "
                    "contracts/invariants require escalation (should_retry=false)."
                ),
                user_prompt=(
                    f"REQUEST: {req.title}\nORIGINAL HYPOTHESIS: {latest_inv.root_cause if latest_inv else fix_guidance}\n"
                    f"FAILED ATTEMPT #{attempt} ({patch['patch_id']}): {patch['summary']}\n"
                    f"PYTEST STDOUT:\n{test_res['stdout'][-2000:]}\nPYTEST STDERR:\n{test_res['stderr'][-1000:]}"
                ),
                schema_model=FailureHypothesisRevision,
            )
            revision = FailureHypothesisRevision.model_validate(revision_raw)
            self._record_llm_usage_audits(req.id, stage=f"failure_revision_attempt_{attempt}")
            if latest_inv is not None:
                latest_inv.revisited_hypothesis = revision.revised_hypothesis
            self._add_message(
                req=req,
                conv=conv,
                sender_user_id=None,
                sender_role="agent",
                sender_name="ResolveAI",
                message_type="agent_update",
                content=(
                    f"**Test Failure Captured (`{test_res['test_run_id']}` for `{patch['patch_id']}`)**\n\n"
                    f"**Failure Analysis:** {revision.failure_analysis}\n"
                    f"**Revised Hypothesis:** {revision.revised_hypothesis}"
                ),
            )
            log_audit(
                self.session,
                request_id=req.id,
                actor_user_id=None,
                actor_role="agent",
                actor_name="ResolveAI",
                event_type="ai_decision",
                action="hypothesis_revisited",
                details={
                    "attempt": attempt,
                    "patch_id": patch["patch_id"],
                    "test_run_id": test_res["test_run_id"],
                    "failed_tests": test_res["failed_tests"],
                    "revised_hypothesis": revision.revised_hypothesis,
                    "should_retry": revision.should_retry,
                },
            )
            if not revision.should_retry:
                return self._escalate_request(
                    req=req,
                    conv=conv,
                    ticket=ticket,
                    reason=revision.escalation_reason or revision.revised_hypothesis,
                    failed_attempts=previous_failures,
                )

        return self._escalate_request(
            req=req,
            conv=conv,
            ticket=ticket,
            reason=(
                f"Proposed patches failed isolated test verification across {len(previous_failures)} attempt(s). "
                "Human engineering and management escalation required."
            ),
            failed_attempts=previous_failures,
        )

    def _escalate_request(
        self,
        *,
        req: RequestRecord,
        conv: Conversation,
        ticket: Ticket,
        reason: str,
        failed_attempts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        req.status = "escalated"
        req.escalation_reason = reason
        req.updated_at = now
        ticket.status = "escalated"
        ticket.escalation_notes = reason
        ticket.updated_at = now

        apr = self._create_approval(
            req=req,
            ticket=ticket,
            action_type="resolve_escalation",
            target_id=req.id,
            summary=f"Escalation resolution required: {reason[:160]}",
            required_role="manager",
            risk_level="high",
        )
        self._add_message(
            req=req,
            conv=conv,
            sender_user_id=None,
            sender_role="agent",
            sender_name="ResolveAI",
            message_type="escalation",
            content=f"**Escalated to Manager & Engineering**\n\n{reason}",
            metadata={"failed_attempts": failed_attempts, "approval_id": apr.id},
        )
        log_audit(
            self.session,
            request_id=req.id,
            actor_user_id=None,
            actor_role="agent",
            actor_name="ResolveAI",
            event_type="state_transition",
            action="escalated",
            details={"reason": reason, "attempts": [f.get("patch_id") for f in failed_attempts]},
        )
        return {"request_id": req.id, "status": "escalated", "approval_id": apr.id}
