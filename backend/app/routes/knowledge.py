"""Knowledge retrieval (with source references & freshness) and audit log routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import User
from backend.app.schemas.api import CreateKnowledgePayload
from backend.app.services.audit import list_audit_logs, log_audit
from backend.app.services.auth import require_roles
from backend.app.services.knowledge import (
    create_knowledge_record,
    retrieve_knowledge_records,
    verify_knowledge_record,
)

router = APIRouter(prefix="/api/v1", tags=["knowledge-and-audit"])


@router.get("/knowledge")
def get_knowledge(
    q: str = "",
    include_stale: bool = True,
    limit: int = 20,
    _user: User = Depends(require_roles("requester", "developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return retrieve_knowledge_records(db, query=q, include_stale=include_stale, limit=limit)


@router.post("/knowledge", status_code=201)
def create_knowledge(
    payload: CreateKnowledgePayload,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    record = create_knowledge_record(
        db,
        record_type=payload.record_type,
        title=payload.title,
        issue_description=payload.issue_description,
        resolution=payload.resolution,
        business_rule=payload.business_rule,
        source_reference=payload.source_reference,
        tags=payload.tags,
        freshness_ttl_days=payload.freshness_ttl_days,
    )
    log_audit(
        db,
        request_id=None,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="knowledge_created",
        details={"kb_id": record["id"], "source_reference": payload.source_reference},
    )
    return record


@router.post("/knowledge/{kb_id}/verify")
def verify_knowledge(
    kb_id: str,
    user: User = Depends(require_roles("developer", "manager")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    updated = verify_knowledge_record(db, kb_id)
    log_audit(
        db,
        request_id=None,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.display_name,
        event_type="state_transition",
        action="knowledge_verified",
        details={"kb_id": kb_id, "last_verified_at": updated["last_verified_at"]},
    )
    return updated


@router.get("/audit")
def get_audit(
    request_id: str | None = None,
    event_type: str | None = None,
    action: str | None = None,
    limit: int = 200,
    _user: User = Depends(require_roles("developer", "manager", "admin")),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_audit_logs(db, request_id=request_id, event_type=event_type, action=action, limit=limit)
