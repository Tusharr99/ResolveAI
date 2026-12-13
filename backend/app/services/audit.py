"""Persistent audit event service using SQLAlchemy."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.database import utc_now_iso
from backend.app.models import AuditLog


def log_audit(
    session: Session,
    *,
    request_id: str | None,
    actor_user_id: str | None,
    actor_role: str,
    actor_name: str,
    event_type: str,
    action: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        request_id=request_id,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        actor_name=actor_name,
        event_type=event_type,
        action=action,
        details_json=json.dumps(details or {}),
        created_at=utc_now_iso(),
    )
    session.add(entry)
    session.flush()
    return entry


def list_audit_logs(
    session: Session,
    *,
    request_id: str | None = None,
    event_type: str | None = None,
    action: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    stmt = select(AuditLog)
    if request_id:
        stmt = stmt.where(AuditLog.request_id == request_id)
    if event_type:
        stmt = stmt.where(AuditLog.event_type == event_type)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.order_by(desc(AuditLog.id)).limit(limit)
    rows = session.execute(stmt).scalars().all()
    return [
        {
            "id": r.id,
            "request_id": r.request_id,
            "actor_user_id": r.actor_user_id,
            "actor_role": r.actor_role,
            "actor_name": r.actor_name,
            "event_type": r.event_type,
            "action": r.action,
            "details": json.loads(r.details_json or "{}"),
            "created_at": r.created_at,
        }
        for r in rows
    ]
