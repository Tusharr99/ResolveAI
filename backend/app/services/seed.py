"""Baseline seeding for RBAC users and historical knowledge records."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.database import next_prefixed_id, utc_now_iso
from backend.app.models import (
    Approval,
    Classification,
    Conflict,
    Conversation,
    Investigation,
    KnowledgeRecord,
    Message,
    PRD,
    PatchProposal,
    RequestRecord,
    TestRun,
    Ticket,
    User,
)
from backend.app.services.audit import log_audit
from backend.app.services.auth import hash_password
from backend.app.services.knowledge import create_knowledge_record


def _migrate_legacy_demo_identities(session: Session) -> None:
    """Safely migrate legacy username-based personal demo accounts to generic email identities."""
    now = utc_now_iso()
    legacy_map = {
        "alice.requester": (
            "requester01@gmail.com",
            "Requester 01",
            os.environ.get("RESOLVEAI_DEMO_REQUESTER_PASSWORD", "Requester123!"),
        ),
        "bob.developer": (
            "developer01@gmail.com",
            "Developer 01",
            os.environ.get("RESOLVEAI_DEMO_DEVELOPER_PASSWORD", "Developer123!"),
        ),
        "carol.manager": (
            "manager01@gmail.com",
            "Manager 01",
            os.environ.get("RESOLVEAI_DEMO_MANAGER_PASSWORD", "Manager123!"),
        ),
    }
    migrated = False
    for old_uname, (new_email, new_name, new_pw) in legacy_map.items():
        u = session.execute(select(User).where(User.username == old_uname)).scalar_one_or_none()
        if not u:
            continue
        collision = session.execute(select(User).where(User.email == new_email, User.id != u.id)).scalar_one_or_none()
        if collision:
            continue
        u.username = new_email
        u.email = new_email
        u.full_name = new_name
        u.display_name = new_name
        u.password_hash = hash_password(new_pw)
        u.updated_at = now
        migrated = True

    if migrated:
        legacy_display_map = {
            "Alice (Business Requester)": "Requester 01",
            "Bob (Senior Engineer)": "Developer 01",
            "Carol (Engineering & Product Manager)": "Manager 01",
        }
        for old_name, new_name in legacy_display_map.items():
            for r in session.execute(select(RequestRecord).where(RequestRecord.requester_name == old_name)).scalars().all():
                r.requester_name = new_name
            for m in session.execute(select(Message).where(Message.sender_name == old_name)).scalars().all():
                m.sender_name = new_name
        session.flush()


def seed_defaults(session: Session) -> None:
    _migrate_legacy_demo_identities(session)

    now = utc_now_iso()
    req_pw = os.environ.get("RESOLVEAI_DEMO_REQUESTER_PASSWORD", "Requester123!")
    dev_pw = os.environ.get("RESOLVEAI_DEMO_DEVELOPER_PASSWORD", "Developer123!")
    mgr_pw = os.environ.get("RESOLVEAI_DEMO_MANAGER_PASSWORD", "Manager123!")
    adm_pw = os.environ.get("RESOLVEAI_DEMO_ADMIN_PASSWORD", "Admin123!")

    seed_specs = [
        ("USR-REQ", "requester01@gmail.com", "Requester 01", "requester", req_pw),
        ("USR-REQ-2", "requester02@gmail.com", "Requester 02", "requester", req_pw),
        ("USR-DEV", "developer01@gmail.com", "Developer 01", "developer", dev_pw),
        ("USR-MGR", "manager01@gmail.com", "Manager 01", "manager", mgr_pw),
        ("USR-ADM", "admin01@gmail.com", "System Admin", "admin", adm_pw),
    ]
    existing_ids = set(session.execute(select(User.id)).scalars().all())
    existing_emails = {e.lower() for e in session.execute(select(User.email)).scalars().all() if e}

    added_users = 0
    for uid, email, full_name, role, raw_pw in seed_specs:
        if uid in existing_ids or email.lower() in existing_emails:
            continue
        session.add(
            User(
                id=uid,
                username=email,
                email=email,
                full_name=full_name,
                display_name=full_name,
                role=role,
                password_hash=hash_password(raw_pw),
                is_active=True,
                is_deleted=False,
                created_at=now,
                updated_at=now,
            )
        )
        existing_ids.add(uid)
        existing_emails.add(email.lower())
        added_users += 1
    if added_users:
        session.flush()

    kb_count = session.execute(select(func.count(KnowledgeRecord.id))).scalar_one()
    if kb_count == 0:
        stale_ts = (datetime.now(timezone.utc) - timedelta(days=140)).isoformat()
        records = [
            {
                "record_id": "KB-1001",
                "record_type": "historical_issue",
                "title": "FinCollect Collection Dashboard Ledger Reconciliation",
                "issue_description": "Collection dashboard inflated total_collected by summing failed, reversed, and pending payment_attempts.",
                "resolution": "Filter payment_attempts joins strictly with status = 'settled' in sample_app/services/dashboard.py.",
                "business_rule": "Official collection revenue includes only settled payment_attempts.",
                "source_reference": "sample_app/services/dashboard.py#L20-L35",
                "tags": ["dashboard", "collections", "settled", "payment_attempts", "reconciliation"],
                "freshness_ttl_days": 90,
                "last_verified_at": utc_now_iso(),
            },
            {
                "record_id": "KB-1002",
                "record_type": "business_rule",
                "title": "RBI-COLL-2024-7PM Outbound Calling Hours Compliance Rule",
                "issue_description": "Agents blocked from placing outbound collection calls after 19:00 local time.",
                "resolution": "Confirm compliance window in sample_app/config/dialer_policy.json; do not disable enforcement without Legal & Manager approval.",
                "business_rule": "Outbound collection calls are strictly permitted between 08:00 and 19:00 (7:00 PM) Asia/Kolkata.",
                "source_reference": "sample_app/config/dialer_policy.json",
                "tags": ["dialer", "7pm", "19:00", "compliance", "rbi", "calling_window"],
                "freshness_ttl_days": 90,
                "last_verified_at": utc_now_iso(),
            },
            {
                "record_id": "KB-1003",
                "record_type": "business_rule",
                "title": "Agent Productivity AI Copilot Guardrails",
                "issue_description": "Agents spend ~38% of handle time on manual pre-call prep and post-call wrap-up notes.",
                "resolution": "Provide AI-assisted pre-call summary and wrap-up drafting with mandatory human review before borrower offers.",
                "business_rule": "AI assistants must never send legally binding payment commitments without explicit human agent approval.",
                "source_reference": "docs/agent-copilot-guidelines.md#section-2",
                "tags": ["agent", "productivity", "ai", "copilot", "wrap_up"],
                "freshness_ttl_days": 90,
                "last_verified_at": utc_now_iso(),
            },
            {
                "record_id": "KB-1004",
                "record_type": "postmortem",
                "title": "INC-842: Hardship Settlement 85% Principal Floor vs Legacy Partner API",
                "issue_description": "Hardship discount calculation conflicts between 85% regulatory principal floor and legacy Partner API v1 flat discount contract.",
                "resolution": "Escalate conflicting settlement invariants for architectural API versioning decision rather than modifying tests.",
                "business_rule": "Hardship payoff must preserve >= 85% of principal_due unless board-approved waiver is recorded.",
                "source_reference": "sample_app/services/settlement.py#L1-L26",
                "tags": ["settlement", "principal_floor", "partner_api", "hardship", "escalation"],
                "freshness_ttl_days": 90,
                "last_verified_at": stale_ts,  # Intentionally stale so freshness checks surface overdue verification
            },
        ]
        for rec in records:
            create_knowledge_record(session, **rec)

        log_audit(
            session,
            request_id=None,
            actor_user_id=None,
            actor_role="system",
            actor_name="System",
            event_type="system",
            action="baseline_seeded",
            details={"users": added_users or len(seed_specs), "knowledge_records": len(records)},
        )


def seed_demo_workspace(session: Session, actor_user: User) -> dict[str, int]:
    """Explicit opt-in demo data setup for exploring all ResolveAI workspaces."""
    existing = session.execute(select(func.count(RequestRecord.id))).scalar_one()
    if existing > 0:
        return {"created_requests": 0}

    now = utc_now_iso()

    # 1. Bug Request with Investigation, Patch, Isolated Test Run, Ticket, Pending Manager Approval
    req1_id = next_prefixed_id(session, RequestRecord, "REQ")
    req1 = RequestRecord(
        id=req1_id,
        title="Incorrect collection dashboard numbers",
        description="Collection dashboard reports 238,500 collected across 8 payments while finance ledger shows 145,000 settled.",
        requester_user_id="USR-REQ",
        requester_name="Requester 01",
        status="awaiting_approval",
        priority="high",
        current_classification="bug",
        sufficient_context=True,
        created_at=now,
        updated_at=now,
    )
    session.add(req1)
    session.flush()

    conv1 = Conversation(id=next_prefixed_id(session, Conversation, "CONV"), request_id=req1_id, title=req1.title, status="active", created_at=now, updated_at=now)
    session.add(conv1)
    session.flush()
    session.add(Message(conversation_id=conv1.id, request_id=req1_id, sender_user_id="USR-REQ", sender_role="requester", sender_name="Requester 01", message_type="user_input", content=req1.description, created_at=now))
    session.add(Message(conversation_id=conv1.id, request_id=req1_id, sender_user_id=None, sender_role="agent", sender_name="ResolveAI", message_type="agent_update", content="Reproduced bug in sample_app/services/dashboard.py (238500.0 vs 145000.0). Patch passed isolated pytest.", created_at=now))

    session.add(
        Classification(
            id=next_prefixed_id(session, Classification, "CLS"),
            request_id=req1_id,
            category="bug",
            confidence=0.96,
            rationale="Dashboard SQL query joins payment_attempts without filtering status='settled'.",
            supporting_evidence_json=json.dumps(["services/dashboard.py#L22-L26", "collections.db settled=145000.0"]),
            is_reclassification=False,
            is_current=True,
            created_by="resolveai",
            created_at=now,
        )
    )
    session.add(
        Investigation(
            id=next_prefixed_id(session, Investigation, "INV"),
            request_id=req1_id,
            reproduction_status="reproduced",
            reproduction_summary="get_collection_metrics() returned total_collected=238500.0, payment_count=8 (expected 145000.0, 4).",
            evidence_summary="Inspected services/dashboard.py, queried collections.db payment_attempts breakdown, and read METRICS_RECONCILIATION_MISMATCH in app.log.",
            root_cause="Missing AND pa.status = 'settled' filter in LEFT JOIN payment_attempts.",
            is_intended_configuration=False,
            target_file="services/dashboard.py",
            tool_trace_json=json.dumps([
                {"tool": "search_codebase", "args": {"query": "payment_attempts"}, "result": {"total_matches": 4}},
                {"tool": "query_sample_db", "args": {"sql_query": "SELECT status, SUM(amount) FROM payment_attempts GROUP BY status"}, "result": {"settled": 145000.0}},
                {"tool": "reproduce_issue", "args": {"module_path": "sample_app.services.dashboard", "callable_name": "get_collection_metrics"}, "result": {"total_collected": 238500.0}},
            ]),
            created_at=now,
        )
    )
    patch1 = PatchProposal(
        id=next_prefixed_id(session, PatchProposal, "PATCH"),
        request_id=req1_id,
        attempt_number=1,
        target_file="services/dashboard.py",
        summary="Filter payment_attempts by status = 'settled' in collection dashboard metrics",
        original_content="LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id",
        proposed_content="LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id AND pa.status = 'settled'",
        unified_diff="--- a/services/dashboard.py\n+++ b/services/dashboard.py\n- LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id\n+ LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id AND pa.status = 'settled'",
        status="tests_passed",
        created_at=now,
    )
    session.add(patch1)
    session.flush()
    session.add(
        TestRun(
            id=next_prefixed_id(session, TestRun, "TEST"),
            request_id=req1_id,
            patch_id=patch1.id,
            workspace_path=".resolveai_tmp/sandboxes/demo",
            command="python -m pytest sample_app/tests/test_dashboard.py -v",
            passed=True,
            total_tests=1,
            passed_tests=1,
            failed_tests=0,
            exit_code=0,
            stdout="1 passed in 0.14s",
            stderr="",
            duration_ms=140,
            created_at=now,
        )
    )
    tkt1 = Ticket(
        id=next_prefixed_id(session, Ticket, "TKT"),
        request_id=req1_id,
        title=req1.title,
        ticket_type="bug",
        status="awaiting_approval",
        priority="high",
        assignee_user_id="USR-DEV",
        linked_patch_id=patch1.id,
        created_at=now,
        updated_at=now,
    )
    session.add(tkt1)
    session.flush()
    session.add(
        Approval(
            id=next_prefixed_id(session, Approval, "APR"),
            request_id=req1_id,
            ticket_id=tkt1.id,
            action_type="apply_patch",
            target_id=patch1.id,
            summary=f"Apply tested patch {patch1.id} to services/dashboard.py (1/1 tests passed)",
            required_role="manager",
            risk_level="medium",
            status="pending",
            requested_by_user_id=actor_user.id,
            created_at=now,
        )
    )

    # 2. Feature Request with PRD + Stakeholder Conflict
    req2_id = next_prefixed_id(session, RequestRecord, "REQ")
    req2 = RequestRecord(
        id=req2_id,
        title="Improve agent productivity using AI",
        description="Introduce AI copilot for pre-call briefs, wrap-up notes, and borrower promise drafts.",
        requester_user_id="USR-REQ",
        requester_name="Requester 01",
        status="conflict_review",
        priority="high",
        current_classification="feature",
        sufficient_context=True,
        created_at=now,
        updated_at=now,
    )
    session.add(req2)
    session.flush()
    conv2 = Conversation(id=next_prefixed_id(session, Conversation, "CONV"), request_id=req2_id, title=req2.title, status="active", created_at=now, updated_at=now)
    session.add(conv2)
    session.flush()
    session.add(Message(conversation_id=conv2.id, request_id=req2_id, sender_user_id="USR-REQ", sender_role="requester", sender_name="Requester 01", message_type="user_input", content=req2.description, created_at=now))
    session.add(
        Classification(
            id=next_prefixed_id(session, Classification, "CLS"),
            request_id=req2_id,
            category="feature",
            confidence=0.94,
            rationale="New AI agent copilot capability across collection workflows.",
            supporting_evidence_json=json.dumps(["KB-1003 Agent Productivity Guidelines"]),
            is_reclassification=False,
            is_current=True,
            created_by="resolveai",
            created_at=now,
        )
    )
    prd2 = PRD(
        id=next_prefixed_id(session, PRD, "PRD"),
        request_id=req2_id,
        version=1,
        title="AI Agent Productivity Copilot PRD",
        status="blocked_by_conflict",
        problem="Collection agents spend 38% of handle time on manual pre-call prep and post-call wrap-up notes.",
        users_json=json.dumps(["Collection Agents", "Floor Supervisors", "Compliance Officers"]),
        objectives_json=json.dumps(["Reduce Average Handle Time by 25%", "Maintain 100% human approval on borrower promises"]),
        requirements_json=json.dumps(["Pre-call loan summary panel", "1-click AI wrap-up draft with human edit & send"]),
        alternatives_json=json.dumps(["Static note templates (insufficient AHT gain)", "Autonomous AI SMS/calls (blocked by compliance)"]),
        edge_cases_json=json.dumps(["Reopened partial settlements", "Customers with active dispute flags"]),
        dependencies_json=json.dumps(["FinCollect CRM DB", "RBI-COLL-2024-7PM Dialer Guard"]),
        acceptance_criteria_json=json.dumps(["Brief renders in < 2.0s", "All AI commitments logged in AuditLog"]),
        success_metrics_json=json.dumps(["-25% AHT", "0 compliance violations"]),
        unresolved_assumptions_json=json.dumps(["Assumes CRM database latency remains under 200ms during peak shifts."]),
        content_markdown="# AI Agent Productivity Copilot PRD\n\nBlocked pending stakeholder conflict resolution.",
        created_at=now,
        updated_at=now,
    )
    session.add(prd2)
    session.flush()
    session.add(
        Conflict(
            id=next_prefixed_id(session, Conflict, "CONF"),
            request_id=req2_id,
            title="AI Promise-to-Pay Autonomy vs Mandatory Human Review",
            description="Operations requests autonomous AI payment promises after 7 PM callbacks; Compliance requires human agent approval and 19:00 cutoff.",
            party_a_name="Collections Operations VP",
            party_a_position="Auto-send AI payment promises and allow follow-ups until 21:00.",
            party_b_name="Legal & Compliance",
            party_b_position="Enforce 19:00 calling cutoff and require human agent confirmation on all promises.",
            impact_dimensions_json=json.dumps(["regulatory_compliance", "agent_efficiency"]),
            ai_tradeoff_analysis="Retaining 19:00 cutoff with 1-click human approval preserves compliance while saving ~30% wrap-up effort.",
            recommended_resolution="Enforce 19:00 cutoff and ship draft-only AI promises requiring 1-click approval.",
            affects_approved_decision=False,
            status="open",
            created_at=now,
        )
    )
    session.add(
        Ticket(
            id=next_prefixed_id(session, Ticket, "TKT"),
            request_id=req2_id,
            title=req2.title,
            ticket_type="feature",
            status="blocked",
            priority="high",
            assignee_user_id="USR-MGR",
            linked_prd_id=prd2.id,
            created_at=now,
            updated_at=now,
        )
    )

    log_audit(
        session,
        request_id=None,
        actor_user_id=actor_user.id,
        actor_role=actor_user.role,
        actor_name=actor_user.display_name,
        event_type="system",
        action="demo_workspace_seeded",
        details={"created_requests": [req1_id, req2_id]},
    )
    return {"created_requests": 2}
