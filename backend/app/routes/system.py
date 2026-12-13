"""System health, environment configuration status, and safe sample_app inspector/reset."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.app.config import get_config
from backend.app.database import get_db
from backend.app.models import Approval, Conflict, PRD, RequestRecord, Ticket, User
from backend.app.services.audit import list_audit_logs, log_audit
from backend.app.services.auth import require_roles
from backend.app.services.seed import seed_demo_workspace
from backend.app.tools.sandbox_tools import SandboxToolKit
from sample_app.data.seed_sample_db import reset_sample_app_defaults
from sample_app.services.dashboard import get_collection_metrics

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = get_config()
    req_count = db.execute(select(func.count(RequestRecord.id))).scalar_one()
    return {
        "status": "ok",
        "gemini_configured": bool(cfg.gemini_api_key),
        "gemini_model": cfg.gemini_model,
        "db_path": str(cfg.db_path),
        "request_count": req_count,
    }


@router.get("/overview")
def get_overview(
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    is_req = user.role == "requester"
    owned_ids = select(RequestRecord.id).where(RequestRecord.requester_user_id == user.id)

    req_filter = [RequestRecord.requester_user_id == user.id] if is_req else []
    total_requests = db.execute(select(func.count(RequestRecord.id)).where(*req_filter)).scalar_one()
    open_bugs = db.execute(
        select(func.count(RequestRecord.id)).where(
            *req_filter,
            RequestRecord.current_classification == "bug",
            RequestRecord.status.notin_(["resolved", "closed"]),
        )
    ).scalar_one()
    pending_approvals = db.execute(
        select(func.count(Approval.id)).where(
            *( [Approval.request_id.in_(owned_ids)] if is_req else [] ),
            Approval.status == "pending",
        )
    ).scalar_one()
    total_prds = db.execute(
        select(func.count(PRD.id)).where(*( [PRD.request_id.in_(owned_ids)] if is_req else [] ))
    ).scalar_one()
    open_conflicts = db.execute(
        select(func.count(Conflict.id)).where(
            *( [Conflict.request_id.in_(owned_ids)] if is_req else [] ),
            Conflict.status != "resolved",
        )
    ).scalar_one()
    escalated_tickets = db.execute(
        select(func.count(Ticket.id)).where(
            *( [Ticket.request_id.in_(owned_ids)] if is_req else [] ),
            Ticket.status == "escalated",
        )
    ).scalar_one()
    recent_requests = db.execute(
        select(RequestRecord).where(*req_filter).order_by(desc(RequestRecord.updated_at)).limit(5)
    ).scalars().all()
    recent_activity = [] if is_req else list_audit_logs(db, limit=10)

    return {
        "counts": {
            "total_requests": total_requests,
            "open_bugs": open_bugs,
            "pending_approvals": pending_approvals,
            "total_prds": total_prds,
            "open_conflicts": open_conflicts,
            "escalated_tickets": escalated_tickets,
        },
        "recent_requests": [
            {
                "id": r.id,
                "title": r.title,
                "status": r.status,
                "priority": r.priority,
                "current_classification": r.current_classification,
                "updated_at": r.updated_at,
            }
            for r in recent_requests
        ],
        "recent_activity": recent_activity,
    }


@router.post("/demo/seed")
def trigger_demo_seed(
    user: User = Depends(require_roles("developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return seed_demo_workspace(db, actor_user=user)


@router.get("/sample-app/overview")
def sample_app_overview(
    user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tk = SandboxToolKit(db, actor_user_id=user.id, actor_role=user.role, actor_name=user.display_name)
    files = tk.list_sample_files()["files"]
    dialer_policy = tk.get_app_config("config/dialer_policy.json")["config"]
    recent_logs = tk.query_app_logs(limit=10)["entries"]
    breakdown = tk.query_sample_db(
        "SELECT status, COUNT(*) AS count, COALESCE(SUM(amount), 0) AS total FROM payment_attempts GROUP BY status"
    )["rows"]
    return {
        "files": files,
        "live_dashboard_metrics": get_collection_metrics(),
        "payment_status_breakdown": breakdown,
        "dialer_policy": dialer_policy,
        "recent_logs": recent_logs,
    }


@router.post("/sample-app/reset")
def sample_app_reset(
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    reset_sample_app_defaults()
    cfg = get_config()
    dashboard_file = cfg.sample_app_dir / "services" / "dashboard.py"
    current = dashboard_file.read_text(encoding="utf-8")
    if "AND pa.status = 'settled'" in current:
        restored = current.replace(
            "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id AND pa.status = 'settled'",
            "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id",
        )
        dashboard_file.write_text(restored, encoding="utf-8")

    log_audit(
        db,
        request_id=None,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="system",
        action="sample_app_reset",
        details={"sample_app_dir": str(cfg.sample_app_dir)},
    )
    return {"status": "reset", "overview": sample_app_overview(user=user, db=db)}
