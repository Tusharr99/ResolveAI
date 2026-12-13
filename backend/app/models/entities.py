"""SQLAlchemy ORM models for ResolveAI persistence."""

from __future__ import annotations

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base, utc_now_iso


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    username: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)  # requester | developer | manager | admin
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    last_login_at: Mapped[str | None] = mapped_column(String(50), nullable=True)
    deleted_at: Mapped[str | None] = mapped_column(String(50), nullable=True)


class RequestRecord(Base):
    __tablename__ = "requests"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    requester_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    requester_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="intake", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    current_classification: Mapped[str | None] = mapped_column(String(60), nullable=True)
    duplicate_of_request_id: Mapped[str | None] = mapped_column(ForeignKey("requests.id"), nullable=True)
    requirements_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    sufficient_context: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reopened_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    sender_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    sender_role: Mapped[str] = mapped_column(String(40), nullable=False)
    sender_name: Mapped[str] = mapped_column(String(120), nullable=False)
    message_type: Mapped[str] = mapped_column(String(50), default="user_input", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Classification(Base):
    __tablename__ = "classifications"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    duplicate_of_request_id: Mapped[str | None] = mapped_column(ForeignKey("requests.id"), nullable=True)
    is_reclassification: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(80), default="resolveai", nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Investigation(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    issue_nature: Mapped[str] = mapped_column(String(50), default="software_bug", nullable=False)
    reproduction_status: Mapped[str] = mapped_column(String(40), default="not_attempted", nullable=False)
    reproduction_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence_summary: Mapped[str] = mapped_column(Text, nullable=False)
    root_cause: Mapped[str] = mapped_column(Text, nullable=False)
    revisited_hypothesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_intended_configuration: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    target_file: Mapped[str | None] = mapped_column(String(240), nullable=True)
    tool_trace_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class PRD(Base):
    __tablename__ = "prds"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="draft", nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    users_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    objectives_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    requirements_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    alternatives_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    edge_cases_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    dependencies_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    acceptance_criteria_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    success_metrics_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    unresolved_assumptions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    supersedes_prd_id: Mapped[str | None] = mapped_column(ForeignKey("prds.id"), nullable=True)
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Conflict(Base):
    __tablename__ = "conflicts"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    party_a_name: Mapped[str] = mapped_column(String(120), nullable=False)
    party_a_position: Mapped[str] = mapped_column(Text, nullable=False)
    party_b_name: Mapped[str] = mapped_column(String(120), nullable=False)
    party_b_position: Mapped[str] = mapped_column(Text, nullable=False)
    impact_dimensions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    ai_tradeoff_analysis: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    affects_approved_decision: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    prior_approved_prd_id: Mapped[str | None] = mapped_column(ForeignKey("prds.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="open", nullable=False)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    resolved_at: Mapped[str | None] = mapped_column(String(50), nullable=True)


class PatchProposal(Base):
    __tablename__ = "patch_proposals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    target_file: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    original_content: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_content: Mapped[str] = mapped_column(Text, nullable=False)
    unified_diff: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="proposed", nullable=False)
    working_copy_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class TestRun(Base):
    __tablename__ = "test_runs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    patch_id: Mapped[str | None] = mapped_column(ForeignKey("patch_proposals.id", ondelete="SET NULL"), nullable=True)
    workspace_path: Mapped[str] = mapped_column(Text, nullable=False)
    command: Mapped[str] = mapped_column(Text, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    total_tests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed_tests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_tests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    exit_code: Mapped[int] = mapped_column(Integer, nullable=False)
    stdout: Mapped[str] = mapped_column(Text, nullable=False)
    stderr: Mapped[str] = mapped_column(Text, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    ticket_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="open", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    assignee_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    linked_prd_id: Mapped[str | None] = mapped_column(ForeignKey("prds.id"), nullable=True)
    linked_patch_id: Mapped[str | None] = mapped_column(ForeignKey("patch_proposals.id"), nullable=True)
    escalation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    follow_up_notes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    ticket_id: Mapped[str | None] = mapped_column(ForeignKey("tickets.id"), nullable=True)
    action_type: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str] = mapped_column(String(60), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    required_role: Mapped[str] = mapped_column(String(30), default="manager", nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    requested_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewer_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    decided_at: Mapped[str | None] = mapped_column(String(50), nullable=True)


class KnowledgeRecord(Base):
    __tablename__ = "knowledge_records"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    record_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    issue_description: Mapped[str] = mapped_column(Text, nullable=False)
    resolution: Mapped[str] = mapped_column(Text, nullable=False)
    business_rule: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_reference: Mapped[str] = mapped_column(String(240), nullable=False)
    tags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    last_verified_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
    freshness_ttl_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    source_request_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str | None] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=True)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[str] = mapped_column(String(50), default=utc_now_iso, nullable=False)
