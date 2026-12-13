"""Pydantic v2 schemas for ResolveAI REST API."""

from __future__ import annotations

import re
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator

UserRole = Literal["requester", "developer", "manager", "admin"]
ClassificationCategory = Literal[
    "bug",
    "feature",
    "enhancement",
    "configuration_operational_issue",
    "duplicate",
]
PriorityLevel = Literal["low", "medium", "high", "critical"]

EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def _validate_email_value(v: str) -> str:
    cleaned = v.strip().lower()
    if not EMAIL_PATTERN.match(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


def _validate_strong_password(v: str) -> str:
    if len(v) < 8 or len(v) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    if not re.search(r"[A-Z]", v):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", v):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"[0-9]", v):
        raise ValueError("Password must contain at least one number.")
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>_\-+=\\/\[\]~`']", v):
        raise ValueError("Password must contain at least one special character.")
    return v


class UserResponse(BaseModel):
    id: str
    full_name: str
    email: str
    display_name: str
    username: str
    role: UserRole
    is_active: bool
    created_at: str
    updated_at: str
    last_login_at: str | None = None


class LoginPayload(BaseModel):
    email: str = Field(..., min_length=3, max_length=180)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_value(v)


class RegisterPayload(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)
    role: str | None = None

    @field_validator("full_name")
    @classmethod
    def check_full_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_value(v)

    @field_validator("password")
    @classmethod
    def check_password_strength(cls, v: str) -> str:
        return _validate_strong_password(v)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "RegisterPayload":
        if self.password != self.confirm_password:
            raise ValueError("Password and confirmation password do not match.")
        return self


class AdminCreateUserPayload(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=180)
    role: str = Field(default="requester")
    temporary_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("full_name")
    @classmethod
    def check_full_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_value(v)

    @field_validator("temporary_password")
    @classmethod
    def check_pw(cls, v: str) -> str:
        return _validate_strong_password(v)


class AdminUpdateUserPayload(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: str | None = Field(default=None, min_length=5, max_length=180)

    @field_validator("full_name")
    @classmethod
    def check_full_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_email_value(v)


class AdminChangeRolePayload(BaseModel):
    role: UserRole
    confirm_admin_elevation: bool = False


class AdminChangeStatusPayload(BaseModel):
    is_active: bool


class AdminResetPasswordPayload(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_pw(cls, v: str) -> str:
        return _validate_strong_password(v)


class CreateRequestPayload(BaseModel):
    title: str = Field(..., min_length=3, max_length=240)
    description: str = Field(..., min_length=5)
    priority: PriorityLevel = "medium"
    auto_run: bool = True


class AddMessagePayload(BaseModel):
    content: str = Field(..., min_length=1)
    message_type: Literal["user_input", "clarification_answer", "follow_up"] = "user_input"
    run_agent: bool = True


class ReopenRequestPayload(BaseModel):
    reason: str = Field(..., min_length=5)
    run_agent: bool = False


class EscalateTicketPayload(BaseModel):
    reason: str = Field(..., min_length=5)


class ResolveConflictPayload(BaseModel):
    chosen_direction: str = Field(..., min_length=3)
    resolution_notes: str = Field(..., min_length=5)
    replace_approved_decision: bool = False


class ApprovalDecisionPayload(BaseModel):
    decision: Literal["approved", "rejected"]
    decision_notes: str = ""


class UpdateTicketPayload(BaseModel):
    status: Literal[
        "open",
        "in_progress",
        "blocked",
        "awaiting_approval",
        "escalated",
        "resolved",
        "reopened",
        "closed",
    ] | None = None
    priority: PriorityLevel | None = None
    assignee_user_id: str | None = None
    follow_up_note: str | None = None


class CreateKnowledgePayload(BaseModel):
    record_type: Literal["historical_issue", "resolution", "business_rule", "postmortem", "prd"] = "historical_issue"
    title: str = Field(..., min_length=3, max_length=240)
    issue_description: str = Field(..., min_length=5)
    resolution: str = Field(..., min_length=5)
    business_rule: str = ""
    source_reference: str = Field(..., min_length=3, max_length=240)
    tags: list[str] = Field(default_factory=list)
    freshness_ttl_days: int = Field(default=90, ge=1, le=3650)


class ProposeFixPayload(BaseModel):
    target_file: str = "services/dashboard.py"
    test_target: str = "tests"


class ReproduceIssuePayload(BaseModel):
    module_path: str = "sample_app.services.dashboard"
    callable_name: str = "get_collection_metrics"
    kwargs: dict[str, Any] = Field(default_factory=dict)


class ReclassifyPayload(BaseModel):
    category: ClassificationCategory
    rationale: str = Field(..., min_length=5)
    supporting_evidence: list[str] = Field(default_factory=list)
    duplicate_of_request_id: str | None = None


class UpdatePRDPayload(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=240)
    problem: str | None = None
    users: list[str] | None = None
    objectives: list[str] | None = None
    requirements: list[str] | None = None
    alternatives: list[str] | None = None
    edge_cases: list[str] | None = None
    dependencies: list[str] | None = None
    acceptance_criteria: list[str] | None = None
    success_metrics: list[str] | None = None
    unresolved_assumptions: list[str] | None = None
    content_markdown: str | None = None
