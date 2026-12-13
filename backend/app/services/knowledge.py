"""Knowledge retrieval service with source references and freshness checks."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.database import next_prefixed_id, utc_now_iso
from backend.app.errors import NotFoundError
from backend.app.models import KnowledgeRecord


def compute_freshness(last_verified_at: str, ttl_days: int) -> dict[str, Any]:
    """Evaluate freshness of a knowledge record relative to current UTC time."""
    try:
        verified_dt = datetime.fromisoformat(last_verified_at.replace("Z", "+00:00"))
        if verified_dt.tzinfo is None:
            verified_dt = verified_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        verified_dt = datetime.now(timezone.utc)

    age_days = max(0, int((datetime.now(timezone.utc) - verified_dt).total_seconds() // 86400))
    is_fresh = age_days <= ttl_days
    return {
        "age_days": age_days,
        "freshness_ttl_days": ttl_days,
        "is_fresh": is_fresh,
        "freshness_status": "fresh" if is_fresh else f"stale (verified {age_days}d ago > {ttl_days}d TTL)",
    }


def serialize_knowledge_record(record: KnowledgeRecord, relevance_score: float | None = None) -> dict[str, Any]:
    freshness = compute_freshness(record.last_verified_at, record.freshness_ttl_days)
    payload: dict[str, Any] = {
        "id": record.id,
        "record_type": record.record_type,
        "title": record.title,
        "issue_description": record.issue_description,
        "resolution": record.resolution,
        "business_rule": record.business_rule,
        "source_reference": record.source_reference,
        "tags": json.loads(record.tags_json or "[]"),
        "last_verified_at": record.last_verified_at,
        "source_request_id": record.source_request_id,
        "created_at": record.created_at,
        **freshness,
    }
    if relevance_score is not None:
        payload["relevance_score"] = round(relevance_score, 3)
    return payload


def create_knowledge_record(
    session: Session,
    *,
    record_type: str,
    title: str,
    issue_description: str,
    resolution: str,
    business_rule: str = "",
    source_reference: str,
    tags: list[str] | None = None,
    freshness_ttl_days: int = 90,
    last_verified_at: str | None = None,
    source_request_id: str | None = None,
    record_id: str | None = None,
) -> dict[str, Any]:
    kb_id = record_id or next_prefixed_id(session, KnowledgeRecord, "KB")
    now = utc_now_iso()
    record = KnowledgeRecord(
        id=kb_id,
        record_type=record_type,
        title=title,
        issue_description=issue_description,
        resolution=resolution,
        business_rule=business_rule,
        source_reference=source_reference,
        tags_json=json.dumps(tags or []),
        last_verified_at=last_verified_at or now,
        freshness_ttl_days=freshness_ttl_days,
        source_request_id=source_request_id,
        created_at=now,
    )
    session.add(record)
    session.flush()
    return serialize_knowledge_record(record)


def retrieve_knowledge_records(
    session: Session,
    *,
    query: str = "",
    include_stale: bool = True,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Retrieve historical issues, resolutions, and business rules ranked by term overlap and freshness."""
    records = session.execute(select(KnowledgeRecord).order_by(desc(KnowledgeRecord.created_at))).scalars().all()
    cleaned = query.strip().lower()
    if not cleaned:
        items = [serialize_knowledge_record(r) for r in records]
        if not include_stale:
            items = [i for i in items if i["is_fresh"]]
        return items[:limit]

    tokens = [t for t in re.findall(r"[a-z0-9_]+", cleaned) if len(t) >= 2]
    scored: list[tuple[float, dict[str, Any]]] = []
    for rec in records:
        haystack = " ".join(
            [
                rec.title,
                rec.issue_description,
                rec.resolution,
                rec.business_rule,
                rec.source_reference,
                rec.tags_json,
            ]
        ).lower()
        hits = sum(1 for tok in tokens if tok in haystack)
        if hits == 0:
            continue
        score = hits / max(1, len(tokens))
        serialized = serialize_knowledge_record(rec, relevance_score=score)
        if not include_stale and not serialized["is_fresh"]:
            continue
        # Slightly boost fresh records when relevance ties
        rank_key = score + (0.05 if serialized["is_fresh"] else 0.0)
        scored.append((rank_key, serialized))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:limit]]


def verify_knowledge_record(session: Session, kb_id: str) -> dict[str, Any]:
    rec = session.execute(select(KnowledgeRecord).where(KnowledgeRecord.id == kb_id)).scalar_one_or_none()
    if not rec:
        raise NotFoundError("KnowledgeRecord", kb_id)
    rec.last_verified_at = utc_now_iso()
    session.flush()
    return serialize_knowledge_record(rec)
