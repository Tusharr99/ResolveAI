"""Governance routes: stakeholder conflict resolution, authorized approvals, tickets, and escalations."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.database import get_db, next_prefixed_id, utc_now_iso
from backend.app.errors import AuthorizationError, ConflictStateError, NotFoundError
from backend.app.models import Approval, Conflict, PRD, PatchProposal, RequestRecord, TestRun, Ticket, User
from backend.app.schemas.api import (
    ApprovalDecisionPayload,
    EscalateTicketPayload,
    ResolveConflictPayload,
    UpdatePRDPayload,
    UpdateTicketPayload,
)
from backend.app.routes.requests import serialize_request_bundle
from backend.app.services.audit import log_audit
from backend.app.services.auth import require_roles
from backend.app.tools.sandbox_tools import SandboxToolKit

router = APIRouter(prefix="/api/v1", tags=["governance"])


@router.post("/conflicts/{conflict_id}/resolve")
def resolve_conflict(
    conflict_id: str,
    payload: ResolveConflictPayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conflict = db.execute(select(Conflict).where(Conflict.id == conflict_id)).scalar_one_or_none()
    if not conflict:
        raise NotFoundError("Conflict", conflict_id)
    if conflict.status == "resolved":
        raise ConflictStateError(f"Conflict '{conflict_id}' is already resolved.")

    req = db.execute(select(RequestRecord).where(RequestRecord.id == conflict.request_id)).scalar_one()
    ticket = db.execute(select(Ticket).where(Ticket.request_id == req.id)).scalars().first()
    now = utc_now_iso()

    requires_manager_override = conflict.affects_approved_decision or payload.replace_approved_decision
    if requires_manager_override and user.role != "manager":
        # Preserve prior approved PRD/decision intact and queue an explicit manager approval!
        conflict.status = "pending_manager_approval"
        conflict.resolution_notes = f"Proposed Direction: {payload.chosen_direction}\nNotes: {payload.resolution_notes}"
        apr = Approval(
            id=next_prefixed_id(db, Approval, "APR"),
            request_id=req.id,
            ticket_id=ticket.id if ticket else None,
            action_type="resolve_conflict_override",
            target_id=conflict.id,
            summary=f"Authorized manager approval required to replace prior approved decision for {conflict.id}: {payload.chosen_direction}",
            required_role="manager",
            risk_level="high",
            status="pending",
            requested_by_user_id=user.id,
            created_at=now,
        )
        db.add(apr)
        log_audit(
            db,
            request_id=req.id,
            actor_user_id=user.id,
            actor_role=user.role,
            actor_name=user.display_name,
            event_type="conflict",
            action="conflict_override_approval_requested",
            details={"conflict_id": conflict.id, "approval_id": apr.id, "prior_approved_prd_id": conflict.prior_approved_prd_id},
        )
        return {
            "id": conflict.id,
            "status": conflict.status,
            "requires_manager_approval": True,
            "approval_id": apr.id,
            "prior_approved_prd_id": conflict.prior_approved_prd_id,
        }

    conflict.status = "resolved"
    conflict.resolution_notes = f"Chosen Direction: {payload.chosen_direction}\nRationale: {payload.resolution_notes}"
    conflict.resolved_by_user_id = user.id
    conflict.resolved_at = now

    log_audit(
        db,
        request_id=req.id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="conflict",
        action="conflict_resolved",
        details={"conflict_id": conflict.id, "chosen_direction": payload.chosen_direction},
    )

    remaining = db.execute(
        select(Conflict).where(Conflict.request_id == req.id, Conflict.status != "resolved")
    ).scalars().all()

    if not remaining:
        blocked_prds = db.execute(
            select(PRD).where(PRD.request_id == req.id, PRD.status == "blocked_by_conflict")
        ).scalars().all()
        if blocked_prds:
            for prd in blocked_prds:
                prd.status = "pending_approval"
                prd.updated_at = now
                db.add(
                    Approval(
                        id=next_prefixed_id(db, Approval, "APR"),
                        request_id=req.id,
                        ticket_id=ticket.id if ticket else None,
                        action_type="supersede_approved_prd" if prd.supersedes_prd_id else "approve_prd",
                        target_id=prd.id,
                        summary=f"Approve PRD v{prd.version}: {prd.title}",
                        required_role="manager",
                        risk_level="high" if prd.supersedes_prd_id else "medium",
                        status="pending",
                        requested_by_user_id=user.id,
                        created_at=now,
                    )
                )
            req.status = "awaiting_approval"
            if ticket:
                ticket.status = "awaiting_approval"
                ticket.updated_at = now
        else:
            req.status = "investigating"
            if ticket:
                ticket.status = "in_progress"
                ticket.updated_at = now

    return {
        "id": conflict.id,
        "status": conflict.status,
        "resolution_notes": conflict.resolution_notes,
        "resolved_by_user_id": conflict.resolved_by_user_id,
        "resolved_at": conflict.resolved_at,
        "prior_approved_prd_id": conflict.prior_approved_prd_id,
    }


@router.post("/approvals/{approval_id}/decide")
def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionPayload,
    user: User = Depends(require_roles("requester", "developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    apr = db.execute(select(Approval).where(Approval.id == approval_id)).scalar_one_or_none()
    if not apr:
        raise NotFoundError("Approval", approval_id)
    if apr.status != "pending":
        raise ConflictStateError(f"Approval '{approval_id}' is already decided ({apr.status}).")

    if user.role != apr.required_role and user.role != "manager":
        log_audit(
            db,
            request_id=apr.request_id,
            actor_user_id=user.id,
            actor_role=user.role,
            actor_name=user.display_name,
            event_type="rbac_denial",
            action="approval_denied_insufficient_role",
            details={"approval_id": apr.id, "required_role": apr.required_role, "actual_role": user.role},
        )
        db.commit()
        raise AuthorizationError(
            f"Approval '{approval_id}' requires role '{apr.required_role}' (current role: '{user.role}')."
        )

    patch_obj: PatchProposal | None = None
    if payload.decision == "approved" and apr.action_type == "apply_patch":
        patch_obj = db.execute(select(PatchProposal).where(PatchProposal.id == apr.target_id)).scalar_one_or_none()
        if not patch_obj or patch_obj.status != "tests_passed":
            raise ConflictStateError(
                f"Cannot approve patch '{apr.target_id}' because isolated tests did not pass "
                f"(status={patch_obj.status if patch_obj else 'missing'})."
            )
        latest_patch_test = (
            db.execute(
                select(TestRun)
                .where(TestRun.patch_id == patch_obj.id)
                .order_by(desc(TestRun.created_at))
            )
            .scalars()
            .first()
        )
        if not latest_patch_test or not latest_patch_test.passed or latest_patch_test.passed_tests < 1:
            patch_obj.status = "tests_failed"
            db.flush()
            db.commit()
            raise ConflictStateError(
                f"Cannot approve patch '{apr.target_id}' without a passing isolated verification test run."
            )

    now = utc_now_iso()
    apr.status = payload.decision
    apr.reviewer_user_id = user.id
    apr.decision_notes = payload.decision_notes
    apr.decided_at = now

    req = db.execute(select(RequestRecord).where(RequestRecord.id == apr.request_id)).scalar_one()
    ticket = db.execute(select(Ticket).where(Ticket.request_id == req.id)).scalars().first()
    apply_res: dict[str, Any] | None = None

    log_audit(
        db,
        request_id=req.id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="approval",
        action="approval_decided",
        details={
            "approval_id": apr.id,
            "decision": payload.decision,
            "action_type": apr.action_type,
            "target_id": apr.target_id,
            "notes": payload.decision_notes,
        },
    )

    if payload.decision == "approved":
        if apr.action_type == "apply_patch" and patch_obj is not None:
            toolkit = SandboxToolKit(db, actor_user_id=user.id, actor_role=user.role, actor_name=user.display_name)
            apply_res = toolkit.apply_patch_to_working_copy(patch_id=apr.target_id, reviewer_name=user.display_name)
            if not apply_res["passed"] or apply_res["passed_tests"] < 1:
                req.status = "escalated"
                req.escalation_reason = (
                    "Post-approval tests failed in isolated working copy."
                    if not apply_res["passed"]
                    else "Post-approval verification executed zero tests."
                )
                req.updated_at = now
                if ticket:
                    ticket.status = "escalated"
                    ticket.escalation_notes = req.escalation_reason
                    ticket.updated_at = now
                log_audit(
                    db,
                    request_id=req.id,
                    actor_user_id=user.id,
                    actor_role=user.role,
                    actor_name=user.display_name,
                    event_type="state_transition",
                    action="patch_post_apply_failed",
                    details={"patch_id": patch_obj.id, "test_run_id": apply_res.get("test_run_id")},
                )
                db.flush()
                db.commit()
                return {
                    "id": apr.id,
                    "request_id": apr.request_id,
                    "action_type": apr.action_type,
                    "target_id": apr.target_id,
                    "status": apr.status,
                    "request_status": req.status,
                    "ticket_status": ticket.status if ticket else None,
                    "working_copy_result": apply_res,
                }
            if ticket:
                ticket.linked_patch_id = patch_obj.id
        elif apr.action_type in {"approve_prd", "supersede_approved_prd"}:
            target_prd = db.execute(select(PRD).where(PRD.id == apr.target_id)).scalar_one()
            if target_prd.supersedes_prd_id:
                prior = db.execute(select(PRD).where(PRD.id == target_prd.supersedes_prd_id)).scalar_one_or_none()
                if prior and prior.status == "approved":
                    prior.status = "superseded"
                    prior.updated_at = now
            target_prd.status = "approved"
            target_prd.approved_by_user_id = user.id
            target_prd.approved_at = now
            target_prd.updated_at = now
        elif apr.action_type == "resolve_conflict_override":
            conf = db.execute(select(Conflict).where(Conflict.id == apr.target_id)).scalar_one()
            conf.status = "resolved"
            conf.resolved_by_user_id = user.id
            conf.resolved_at = now
            if conf.prior_approved_prd_id:
                prior_prd = db.execute(select(PRD).where(PRD.id == conf.prior_approved_prd_id)).scalar_one_or_none()
                if prior_prd and prior_prd.status == "approved":
                    prior_prd.status = "superseded"
                    prior_prd.updated_at = now

        req.status = "resolved"
        req.updated_at = now
        if ticket:
            ticket.status = "resolved"
            ticket.updated_at = now
        log_audit(
            db,
            request_id=req.id,
            actor_user_id=user.id,
            actor_role=user.role,
            actor_name=user.display_name,
            event_type="state_transition",
            action="request_resolved",
            details={"approval_id": apr.id, "action_type": apr.action_type, "target_id": apr.target_id},
        )
    else:
        if apr.action_type in {"approve_prd", "supersede_approved_prd"}:
            target_prd = db.execute(select(PRD).where(PRD.id == apr.target_id)).scalar_one_or_none()
            if target_prd:
                target_prd.status = "draft"
                target_prd.updated_at = now
        elif apr.action_type == "resolve_conflict_override":
            conf = db.execute(select(Conflict).where(Conflict.id == apr.target_id)).scalar_one_or_none()
            if conf:
                conf.status = "open"
        req.status = "investigating"
        req.updated_at = now
        if ticket:
            ticket.status = "open"
            ticket.updated_at = now

    db.flush()
    db.commit()

    return {
        "id": apr.id,
        "request_id": apr.request_id,
        "action_type": apr.action_type,
        "target_id": apr.target_id,
        "status": apr.status,
        "request_status": req.status,
        "ticket_status": ticket.status if ticket else None,
        "reviewer_user_id": apr.reviewer_user_id,
        "decision_notes": apr.decision_notes,
        "decided_at": apr.decided_at,
        **({"working_copy_result": apply_res} if apply_res is not None else {}),
    }


@router.get("/tickets")
def list_tickets(
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Ticket)
    if user.role == "requester":
        owned_req_ids = select(RequestRecord.id).where(RequestRecord.requester_user_id == user.id)
        stmt = stmt.where(Ticket.request_id.in_(owned_req_ids))
    rows = db.execute(stmt.order_by(desc(Ticket.updated_at))).scalars().all()
    return [
        {
            "id": t.id,
            "request_id": t.request_id,
            "title": t.title,
            "ticket_type": t.ticket_type,
            "status": t.status,
            "priority": t.priority,
            "assignee_user_id": t.assignee_user_id,
            "linked_prd_id": t.linked_prd_id,
            "linked_patch_id": t.linked_patch_id,
            "escalation_notes": t.escalation_notes,
            "follow_up_notes": json.loads(t.follow_up_notes_json or "[]"),
            "created_at": t.created_at,
            "updated_at": t.updated_at,
        }
        for t in rows
    ]


@router.patch("/tickets/{ticket_id}")
def update_ticket(
    ticket_id: str,
    payload: UpdateTicketPayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tkt = db.execute(select(Ticket).where(Ticket.id == ticket_id)).scalar_one_or_none()
    if not tkt:
        raise NotFoundError("Ticket", ticket_id)
    if payload.status == "closed" and user.role != "manager":
        raise AuthorizationError("Only a manager may close a ticket.")

    now = utc_now_iso()
    if payload.status is not None:
        tkt.status = payload.status
    if payload.priority is not None:
        tkt.priority = payload.priority
    if payload.assignee_user_id is not None:
        tkt.assignee_user_id = payload.assignee_user_id
    if payload.follow_up_note:
        notes = json.loads(tkt.follow_up_notes_json or "[]")
        notes.append({"by": user.display_name, "role": user.role, "note": payload.follow_up_note, "at": now})
        tkt.follow_up_notes_json = json.dumps(notes)
    tkt.updated_at = now

    log_audit(
        db,
        request_id=tkt.request_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="ticket_updated",
        details={"ticket_id": tkt.id, "status": tkt.status, "priority": tkt.priority},
    )
    return {
        "id": tkt.id,
        "request_id": tkt.request_id,
        "status": tkt.status,
        "priority": tkt.priority,
        "assignee_user_id": tkt.assignee_user_id,
        "follow_up_notes": json.loads(tkt.follow_up_notes_json or "[]"),
        "updated_at": tkt.updated_at,
    }


@router.post("/tickets/{ticket_id}/escalate")
def escalate_ticket(
    ticket_id: str,
    payload: EscalateTicketPayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tkt = db.execute(select(Ticket).where(Ticket.id == ticket_id)).scalar_one_or_none()
    if not tkt:
        raise NotFoundError("Ticket", ticket_id)
    req = db.execute(select(RequestRecord).where(RequestRecord.id == tkt.request_id)).scalar_one()
    now = utc_now_iso()

    tkt.status = "escalated"
    tkt.escalation_notes = payload.reason
    tkt.updated_at = now
    req.status = "escalated"
    req.escalation_reason = payload.reason
    req.updated_at = now

    apr = Approval(
        id=next_prefixed_id(db, Approval, "APR"),
        request_id=req.id,
        ticket_id=tkt.id,
        action_type="resolve_escalation",
        target_id=req.id,
        summary=f"Manual escalation by {user.display_name}: {payload.reason[:160]}",
        required_role="manager",
        risk_level="high",
        status="pending",
        requested_by_user_id=user.id,
        created_at=now,
    )
    db.add(apr)
    log_audit(
        db,
        request_id=req.id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="ticket_escalated",
        details={"ticket_id": tkt.id, "reason": payload.reason, "approval_id": apr.id},
    )
    return {"ticket_id": tkt.id, "status": tkt.status, "approval_id": apr.id}


@router.patch("/prds/{prd_id}")
def update_prd(
    prd_id: str,
    payload: UpdatePRDPayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prd = db.execute(select(PRD).where(PRD.id == prd_id)).scalar_one_or_none()
    if not prd:
        raise NotFoundError("PRD", prd_id)
    if prd.status in {"approved", "superseded"}:
        raise ConflictStateError(
            f"PRD '{prd_id}' is '{prd.status}' and cannot be edited directly. Create a new version instead."
        )

    if payload.title is not None:
        prd.title = payload.title
    if payload.problem is not None:
        prd.problem = payload.problem
    if payload.users is not None:
        prd.users_json = json.dumps(payload.users)
    if payload.objectives is not None:
        prd.objectives_json = json.dumps(payload.objectives)
    if payload.requirements is not None:
        prd.requirements_json = json.dumps(payload.requirements)
    if payload.alternatives is not None:
        prd.alternatives_json = json.dumps(payload.alternatives)
    if payload.edge_cases is not None:
        prd.edge_cases_json = json.dumps(payload.edge_cases)
    if payload.dependencies is not None:
        prd.dependencies_json = json.dumps(payload.dependencies)
    if payload.acceptance_criteria is not None:
        prd.acceptance_criteria_json = json.dumps(payload.acceptance_criteria)
    if payload.success_metrics is not None:
        prd.success_metrics_json = json.dumps(payload.success_metrics)
    if payload.unresolved_assumptions is not None:
        prd.unresolved_assumptions_json = json.dumps(payload.unresolved_assumptions)
    if payload.content_markdown is not None:
        prd.content_markdown = payload.content_markdown
    prd.updated_at = utc_now_iso()

    log_audit(
        db,
        request_id=prd.request_id,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="prd_updated",
        details={"prd_id": prd.id, "version": prd.version},
    )
    return serialize_request_bundle(db, prd.request_id)
