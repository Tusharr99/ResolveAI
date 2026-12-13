"""Request intake, conversation, dynamic requirements, classification, investigation, PRD, and lifecycle routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.config import get_config
from backend.app.database import get_db, next_prefixed_id, utc_now_iso
from backend.app.errors import AuthorizationError, ConflictStateError, NotFoundError
from backend.app.models import (
    Approval,
    Classification,
    Conflict,
    Conversation,
    Investigation,
    Message,
    PRD,
    PatchProposal,
    RequestRecord,
    TestRun,
    Ticket,
    User,
)
from backend.app.schemas.api import (
    AddMessagePayload,
    CreateRequestPayload,
    ProposeFixPayload,
    ReclassifyPayload,
    ReopenRequestPayload,
    ReproduceIssuePayload,
    UpdatePRDPayload,
)
from backend.app.services.audit import list_audit_logs, log_audit
from backend.app.services.auth import require_roles
from backend.app.services.llm import LLMProvider
from backend.app.services.orchestrator import ResolveOrchestrator
from backend.app.tools.sandbox_tools import SandboxToolKit

router = APIRouter(prefix="/api/v1/requests", tags=["requests"])


def _llm_override(request: Request) -> LLMProvider | None:
    if not get_config().test_mode_enabled:
        return None
    return getattr(request.app.state, "llm_override", None)


def serialize_request_bundle(db: Session, request_id: str) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)

    conv = db.execute(select(Conversation).where(Conversation.request_id == request_id)).scalar_one_or_none()
    messages = db.execute(select(Message).where(Message.request_id == request_id).order_by(Message.id)).scalars().all()
    classifications = db.execute(
        select(Classification).where(Classification.request_id == request_id).order_by(desc(Classification.created_at))
    ).scalars().all()
    investigations = db.execute(
        select(Investigation).where(Investigation.request_id == request_id).order_by(desc(Investigation.created_at))
    ).scalars().all()
    prds = db.execute(select(PRD).where(PRD.request_id == request_id).order_by(desc(PRD.version))).scalars().all()
    conflicts = db.execute(
        select(Conflict).where(Conflict.request_id == request_id).order_by(desc(Conflict.created_at))
    ).scalars().all()
    patches = db.execute(
        select(PatchProposal).where(PatchProposal.request_id == request_id).order_by(PatchProposal.attempt_number)
    ).scalars().all()
    test_runs = db.execute(
        select(TestRun).where(TestRun.request_id == request_id).order_by(desc(TestRun.created_at))
    ).scalars().all()
    approvals = db.execute(
        select(Approval).where(Approval.request_id == request_id).order_by(desc(Approval.created_at))
    ).scalars().all()
    tickets = db.execute(
        select(Ticket).where(Ticket.request_id == request_id).order_by(desc(Ticket.created_at))
    ).scalars().all()
    audit_logs = list_audit_logs(db, request_id=request_id, limit=200)

    return {
        "request": {
            "id": req.id,
            "title": req.title,
            "description": req.description,
            "requester_user_id": req.requester_user_id,
            "requester_name": req.requester_name,
            "status": req.status,
            "priority": req.priority,
            "current_classification": req.current_classification,
            "duplicate_of_request_id": req.duplicate_of_request_id,
            "requirements": json.loads(req.requirements_json or "{}"),
            "sufficient_context": req.sufficient_context,
            "escalation_reason": req.escalation_reason,
            "reopened_count": req.reopened_count,
            "created_at": req.created_at,
            "updated_at": req.updated_at,
        },
        "conversation": (
            {
                "id": conv.id,
                "request_id": conv.request_id,
                "title": conv.title,
                "status": conv.status,
                "created_at": conv.created_at,
                "updated_at": conv.updated_at,
            }
            if conv
            else None
        ),
        "messages": [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "request_id": m.request_id,
                "sender_user_id": m.sender_user_id,
                "sender_role": m.sender_role,
                "sender_name": m.sender_name,
                "message_type": m.message_type,
                "content": m.content,
                "metadata": json.loads(m.metadata_json or "{}"),
                "created_at": m.created_at,
            }
            for m in messages
        ],
        "classifications": [
            {
                "id": c.id,
                "request_id": c.request_id,
                "category": c.category,
                "confidence": c.confidence,
                "rationale": c.rationale,
                "supporting_evidence": json.loads(c.supporting_evidence_json or "[]"),
                "duplicate_of_request_id": c.duplicate_of_request_id,
                "is_reclassification": c.is_reclassification,
                "is_current": c.is_current,
                "created_by": c.created_by,
                "created_at": c.created_at,
            }
            for c in classifications
        ],
        "investigations": [
            {
                "id": i.id,
                "request_id": i.request_id,
                "issue_nature": i.issue_nature,
                "reproduction_status": i.reproduction_status,
                "reproduction_summary": i.reproduction_summary,
                "evidence_summary": i.evidence_summary,
                "root_cause": i.root_cause,
                "revisited_hypothesis": i.revisited_hypothesis,
                "is_intended_configuration": i.is_intended_configuration,
                "target_file": i.target_file,
                "tool_trace": json.loads(i.tool_trace_json or "[]"),
                "created_at": i.created_at,
            }
            for i in investigations
        ],
        "prds": [
            {
                "id": p.id,
                "request_id": p.request_id,
                "version": p.version,
                "title": p.title,
                "status": p.status,
                "problem": p.problem,
                "users": json.loads(p.users_json or "[]"),
                "objectives": json.loads(p.objectives_json or "[]"),
                "requirements": json.loads(p.requirements_json or "[]"),
                "alternatives": json.loads(p.alternatives_json or "[]"),
                "edge_cases": json.loads(p.edge_cases_json or "[]"),
                "dependencies": json.loads(p.dependencies_json or "[]"),
                "acceptance_criteria": json.loads(p.acceptance_criteria_json or "[]"),
                "success_metrics": json.loads(p.success_metrics_json or "[]"),
                "unresolved_assumptions": json.loads(p.unresolved_assumptions_json or "[]"),
                "content_markdown": p.content_markdown,
                "supersedes_prd_id": p.supersedes_prd_id,
                "approved_by_user_id": p.approved_by_user_id,
                "approved_at": p.approved_at,
                "created_at": p.created_at,
                "updated_at": p.updated_at,
            }
            for p in prds
        ],
        "conflicts": [
            {
                "id": cf.id,
                "request_id": cf.request_id,
                "title": cf.title,
                "description": cf.description,
                "party_a_name": cf.party_a_name,
                "party_a_position": cf.party_a_position,
                "party_b_name": cf.party_b_name,
                "party_b_position": cf.party_b_position,
                "impact_dimensions": json.loads(cf.impact_dimensions_json or "[]"),
                "ai_tradeoff_analysis": cf.ai_tradeoff_analysis,
                "recommended_resolution": cf.recommended_resolution,
                "affects_approved_decision": cf.affects_approved_decision,
                "prior_approved_prd_id": cf.prior_approved_prd_id,
                "status": cf.status,
                "resolution_notes": cf.resolution_notes,
                "resolved_by_user_id": cf.resolved_by_user_id,
                "created_at": cf.created_at,
                "resolved_at": cf.resolved_at,
            }
            for cf in conflicts
        ],
        "patches": [
            {
                "id": pt.id,
                "request_id": pt.request_id,
                "attempt_number": pt.attempt_number,
                "target_file": pt.target_file,
                "summary": pt.summary,
                "unified_diff": pt.unified_diff,
                "status": pt.status,
                "working_copy_path": pt.working_copy_path,
                "created_at": pt.created_at,
            }
            for pt in patches
        ],
        "test_runs": [
            {
                "id": tr.id,
                "request_id": tr.request_id,
                "patch_id": tr.patch_id,
                "command": tr.command,
                "passed": tr.passed,
                "total_tests": tr.total_tests,
                "passed_tests": tr.passed_tests,
                "failed_tests": tr.failed_tests,
                "exit_code": tr.exit_code,
                "stdout": tr.stdout,
                "stderr": tr.stderr,
                "duration_ms": tr.duration_ms,
                "created_at": tr.created_at,
            }
            for tr in test_runs
        ],
        "approvals": [
            {
                "id": ap.id,
                "request_id": ap.request_id,
                "ticket_id": ap.ticket_id,
                "action_type": ap.action_type,
                "target_id": ap.target_id,
                "summary": ap.summary,
                "required_role": ap.required_role,
                "risk_level": ap.risk_level,
                "status": ap.status,
                "reviewer_user_id": ap.reviewer_user_id,
                "decision_notes": ap.decision_notes,
                "created_at": ap.created_at,
                "decided_at": ap.decided_at,
            }
            for ap in approvals
        ],
        "tickets": [
            {
                "id": tk.id,
                "request_id": tk.request_id,
                "title": tk.title,
                "ticket_type": tk.ticket_type,
                "status": tk.status,
                "priority": tk.priority,
                "assignee_user_id": tk.assignee_user_id,
                "linked_prd_id": tk.linked_prd_id,
                "linked_patch_id": tk.linked_patch_id,
                "escalation_notes": tk.escalation_notes,
                "follow_up_notes": json.loads(tk.follow_up_notes_json or "[]"),
                "created_at": tk.created_at,
                "updated_at": tk.updated_at,
            }
            for tk in tickets
        ],
        "audit_logs": audit_logs,
    }


def _enforce_request_access(db: Session, req: RequestRecord, user: User, *, action_label: str) -> None:
    if user.role == "requester" and req.requester_user_id != user.id:
        log_audit(
            db,
            request_id=req.id,
            actor_user_id=user.id,
            actor_role=user.role,
            actor_name=user.display_name,
            event_type="rbac_denial",
            action="request_access_denied",
            details={"request_id": req.id, "owner_user_id": req.requester_user_id, "attempted_action": action_label},
        )
        db.commit()
        raise AuthorizationError("Requesters may only access or update their own requests.")


@router.get("")
def list_requests(
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(RequestRecord)
    if user.role == "requester":
        stmt = stmt.where(RequestRecord.requester_user_id == user.id)
    rows = db.execute(stmt.order_by(desc(RequestRecord.updated_at))).scalars().all()
    items: list[dict[str, Any]] = []
    for r in rows:
        open_conflicts = db.execute(
            select(func.count(Conflict.id)).where(Conflict.request_id == r.id, Conflict.status != "resolved")
        ).scalar_one()
        pending_approvals = db.execute(
            select(func.count(Approval.id)).where(Approval.request_id == r.id, Approval.status == "pending")
        ).scalar_one()
        items.append(
            {
                "id": r.id,
                "title": r.title,
                "description": r.description,
                "requester_user_id": r.requester_user_id,
                "requester_name": r.requester_name,
                "status": r.status,
                "priority": r.priority,
                "current_classification": r.current_classification,
                "sufficient_context": r.sufficient_context,
                "reopened_count": r.reopened_count,
                "open_conflicts": open_conflicts,
                "pending_approvals": pending_approvals,
                "created_at": r.created_at,
                "updated_at": r.updated_at,
            }
        )
    return items


@router.post("", status_code=201)
def create_request(
    payload: CreateRequestPayload,
    http_req: Request,
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = utc_now_iso()
    req_id = next_prefixed_id(db, RequestRecord, "REQ")
    req = RequestRecord(
        id=req_id,
        title=payload.title,
        description=payload.description,
        requester_user_id=user.id,
        requester_name=user.display_name,
        status="intake",
        priority=payload.priority,
        created_at=now,
        updated_at=now,
    )
    db.add(req)
    db.flush()

    conv = Conversation(
        id=next_prefixed_id(db, Conversation, "CONV"),
        request_id=req_id,
        title=payload.title,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.flush()

    msg = Message(
        conversation_id=conv.id,
        request_id=req_id,
        sender_user_id=user.id,
        sender_role=user.role,
        sender_name=user.display_name,
        message_type="user_input",
        content=payload.description,
        created_at=now,
    )
    db.add(msg)

    log_audit(
        db,
        request_id=req_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="request_created",
        details={"title": payload.title, "priority": payload.priority},
    )

    if payload.auto_run:
        orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
        orch.run_workflow(req_id)

    return serialize_request_bundle(db, req_id)


@router.get("/{request_id}")
def get_request(
    request_id: str,
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)
    _enforce_request_access(db, req, user, action_label="view_request")
    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/messages")
def add_message(
    request_id: str,
    payload: AddMessagePayload,
    http_req: Request,
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)
    _enforce_request_access(db, req, user, action_label="add_message")
    conv = db.execute(select(Conversation).where(Conversation.request_id == request_id)).scalar_one()

    now = utc_now_iso()
    db.add(
        Message(
            conversation_id=conv.id,
            request_id=request_id,
            sender_user_id=user.id,
            sender_role=user.role,
            sender_name=user.display_name,
            message_type=payload.message_type,
            content=payload.content,
            created_at=now,
        )
    )
    req.updated_at = now
    conv.updated_at = now
    log_audit(
        db,
        request_id=request_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="message_added",
        details={"message_type": payload.message_type},
    )

    if payload.run_agent:
        orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
        orch.run_workflow(request_id)

    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/follow-up")
def add_follow_up(
    request_id: str,
    payload: AddMessagePayload,
    http_req: Request,
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)
    _enforce_request_access(db, req, user, action_label="add_follow_up")
    conv = db.execute(select(Conversation).where(Conversation.request_id == request_id)).scalar_one()
    now = utc_now_iso()

    db.add(
        Message(
            conversation_id=conv.id,
            request_id=request_id,
            sender_user_id=user.id,
            sender_role=user.role,
            sender_name=user.display_name,
            message_type="follow_up",
            content=payload.content,
            created_at=now,
        )
    )
    ticket = db.execute(select(Ticket).where(Ticket.request_id == request_id)).scalars().first()
    if ticket:
        notes = json.loads(ticket.follow_up_notes_json or "[]")
        notes.append({"by": user.display_name, "role": user.role, "note": payload.content, "at": now})
        ticket.follow_up_notes_json = json.dumps(notes)
        ticket.updated_at = now

    req.updated_at = now
    log_audit(
        db,
        request_id=request_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="follow_up_added",
        details={"note": payload.content[:200]},
    )

    if payload.run_agent:
        orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
        orch.run_workflow(request_id)

    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/reopen")
def reopen_request(
    request_id: str,
    payload: ReopenRequestPayload,
    http_req: Request,
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)
    _enforce_request_access(db, req, user, action_label="reopen_request")
    if req.status not in {"resolved", "closed", "escalated"}:
        raise ConflictStateError(
            f"Only resolved, closed, or escalated requests can be reopened (current status: {req.status})."
        )

    conv = db.execute(select(Conversation).where(Conversation.request_id == request_id)).scalar_one()
    now = utc_now_iso()
    req.status = "reopened"
    req.reopened_count += 1
    req.updated_at = now

    ticket = db.execute(select(Ticket).where(Ticket.request_id == request_id)).scalars().first()
    if ticket:
        ticket.status = "reopened"
        ticket.updated_at = now

    db.add(
        Message(
            conversation_id=conv.id,
            request_id=request_id,
            sender_user_id=user.id,
            sender_role=user.role,
            sender_name=user.display_name,
            message_type="reopen_note",
            content=f"Reopened ({req.reopened_count}x): {payload.reason}",
            created_at=now,
        )
    )
    log_audit(
        db,
        request_id=request_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="request_reopened",
        details={"reason": payload.reason, "reopened_count": req.reopened_count},
    )

    if payload.run_agent:
        orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
        orch.run_workflow(request_id)

    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/reclassify")
def reclassify_request(
    request_id: str,
    payload: ReclassifyPayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)

    prev = db.execute(
        select(Classification).where(Classification.request_id == request_id, Classification.is_current.is_(True))
    ).scalar_one_or_none()
    if prev:
        prev.is_current = False

    cls_obj = Classification(
        id=next_prefixed_id(db, Classification, "CLS"),
        request_id=request_id,
        category=payload.category,
        confidence=1.0,
        rationale=payload.rationale,
        supporting_evidence_json=json.dumps(payload.supporting_evidence),
        duplicate_of_request_id=payload.duplicate_of_request_id,
        is_reclassification=prev is not None,
        is_current=True,
        created_by=user.display_name,
        created_at=utc_now_iso(),
    )
    db.add(cls_obj)
    req.current_classification = payload.category
    req.duplicate_of_request_id = payload.duplicate_of_request_id
    req.updated_at = utc_now_iso()

    log_audit(
        db,
        request_id=request_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="ai_decision",
        action="reclassified",
        details={
            "classification_id": cls_obj.id,
            "previous_category": prev.category if prev else None,
            "category": payload.category,
            "rationale": payload.rationale,
        },
    )
    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/investigate")
def investigate_endpoint(
    request_id: str,
    http_req: Request,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
    orch.run_workflow(request_id)
    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/prd")
def generate_prd_endpoint(
    request_id: str,
    http_req: Request,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
    orch.generate_prd(request_id)
    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/propose-fix")
def propose_fix_endpoint(
    request_id: str,
    payload: ProposeFixPayload,
    http_req: Request,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    orch = ResolveOrchestrator(db, actor_user=user, llm=_llm_override(http_req))
    orch.propose_and_test_fix(
        request_id=request_id,
        target_file=payload.target_file,
        test_target=payload.test_target,
    )
    return serialize_request_bundle(db, request_id)


@router.post("/{request_id}/reproduce")
def reproduce_endpoint(
    request_id: str,
    payload: ReproduceIssuePayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    req = db.execute(select(RequestRecord).where(RequestRecord.id == request_id)).scalar_one_or_none()
    if not req:
        raise NotFoundError("Request", request_id)
    toolkit = SandboxToolKit(db, actor_user_id=user.id, actor_role=user.role, actor_name=user.display_name)
    return toolkit.reproduce_issue(
        module_path=payload.module_path,
        callable_name=payload.callable_name,
        kwargs=payload.kwargs,
        request_id=request_id,
    )
