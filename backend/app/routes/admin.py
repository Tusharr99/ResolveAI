"""Admin-only user, role, status, and platform administration endpoints."""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.app.database import get_db, next_prefixed_id, utc_now_iso
from backend.app.errors import AuthorizationError, ConflictStateError, NotFoundError, ValidationDomainError
from backend.app.models import User
from backend.app.routes.auth import _safe_user_dict
from backend.app.schemas.api import (
    AdminChangeRolePayload,
    AdminChangeStatusPayload,
    AdminCreateUserPayload,
    AdminResetPasswordPayload,
    AdminUpdateUserPayload,
)
from backend.app.services.audit import log_audit
from backend.app.services.auth import hash_password, require_roles

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

_CREATABLE_ROLES = {"requester", "developer", "manager"}


def _count_active_admins(db: Session) -> int:
    return db.execute(
        select(func.count(User.id)).where(
            User.role == "admin",
            User.is_active.is_(True),
            User.is_deleted.is_(False),
        )
    ).scalar_one()


def _get_non_deleted_user(db: Session, user_id: str) -> User:
    target = db.execute(
        select(User).where(User.id == user_id, User.is_deleted.is_(False))
    ).scalar_one_or_none()
    if not target:
        raise NotFoundError("User", user_id)
    return target


def _user_summary_counts(db: Session) -> dict[str, int]:
    rows = db.execute(select(User).where(User.is_deleted.is_(False))).scalars().all()
    return {
        "total_users": len(rows),
        "total_requesters": sum(1 for u in rows if u.role == "requester"),
        "total_developers": sum(1 for u in rows if u.role == "developer"),
        "total_managers": sum(1 for u in rows if u.role == "manager"),
        "total_admins": sum(1 for u in rows if u.role == "admin"),
        "active_users": sum(1 for u in rows if u.is_active),
        "inactive_users": sum(1 for u in rows if not u.is_active),
    }


@router.get("/users")
def admin_list_users(
    q: str = Query(default=""),
    role: str = Query(default=""),
    status: str = Query(default="all"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(User).where(User.is_deleted.is_(False))
    search = q.strip().lower()
    if search:
        like_pat = f"%{search}%"
        stmt = stmt.where(or_(User.full_name.ilike(like_pat), User.email.ilike(like_pat)))
    if role and role.strip().lower() in {"requester", "developer", "manager", "admin"}:
        stmt = stmt.where(User.role == role.strip().lower())
    norm_status = status.strip().lower()
    if norm_status == "active":
        stmt = stmt.where(User.is_active.is_(True))
    elif norm_status == "inactive":
        stmt = stmt.where(User.is_active.is_(False))

    all_matching = db.execute(stmt.order_by(User.created_at.desc(), User.id)).scalars().all()
    total = len(all_matching)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    page_items = all_matching[offset : offset + page_size]

    return {
        "items": [_safe_user_dict(u) for u in page_items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "summary": _user_summary_counts(db),
    }


@router.post("/users", status_code=201)
def admin_create_user(
    payload: AdminCreateUserPayload,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    requested_role = payload.role.strip().lower()
    if requested_role == "admin":
        raise AuthorizationError("Admin role cannot be assigned through the standard Create User form.")
    if requested_role not in _CREATABLE_ROLES:
        raise ValidationDomainError(f"Unsupported role '{payload.role}'. Choose requester, developer, or manager.")

    existing = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if existing:
        raise ConflictStateError(f"An account with email '{payload.email}' already exists.")

    now = utc_now_iso()
    new_user = User(
        id=next_prefixed_id(db, User, "USR", start=1000),
        username=payload.email,
        email=payload.email,
        full_name=payload.full_name,
        display_name=payload.full_name,
        role=requested_role,
        password_hash=hash_password(payload.temporary_password),
        is_active=True,
        is_deleted=False,
        created_at=now,
        updated_at=now,
        last_login_at=None,
    )
    db.add(new_user)
    db.flush()

    log_audit(
        db,
        request_id=None,
        actor_user_id=admin.id,
        actor_role=admin.role,
        actor_name=admin.full_name,
        event_type="state_transition",
        action="admin_user_created",
        details={"target_user_id": new_user.id, "email": new_user.email, "role": new_user.role},
    )
    db.commit()
    return {"user": _safe_user_dict(new_user)}


@router.get("/users/{user_id}")
def admin_get_user(
    user_id: str,
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _safe_user_dict(_get_non_deleted_user(db, user_id))


@router.patch("/users/{user_id}")
def admin_update_user(
    user_id: str,
    payload: AdminUpdateUserPayload,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = _get_non_deleted_user(db, user_id)
    changed: dict[str, Any] = {}

    if payload.email is not None and payload.email != target.email:
        dup = db.execute(
            select(User).where(User.email == payload.email, User.id != target.id)
        ).scalar_one_or_none()
        if dup:
            raise ConflictStateError(f"Email '{payload.email}' is already registered.")
        changed["email"] = {"from": target.email, "to": payload.email}
        target.email = payload.email
        target.username = payload.email

    if payload.full_name is not None and payload.full_name != target.full_name:
        changed["full_name"] = {"from": target.full_name, "to": payload.full_name}
        target.full_name = payload.full_name
        target.display_name = payload.full_name

    target.updated_at = utc_now_iso()
    log_audit(
        db,
        request_id=None,
        actor_user_id=admin.id,
        actor_role=admin.role,
        actor_name=admin.full_name,
        event_type="state_transition",
        action="admin_user_updated",
        details={"target_user_id": target.id, "changes": changed},
    )
    db.commit()
    return {"user": _safe_user_dict(target)}


@router.patch("/users/{user_id}/role")
def admin_change_user_role(
    user_id: str,
    payload: AdminChangeRolePayload,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = _get_non_deleted_user(db, user_id)
    prev_role = target.role

    if payload.role == "admin" and prev_role != "admin" and not payload.confirm_admin_elevation:
        raise AuthorizationError("Promoting an account to Admin requires explicit restricted confirmation.")
    if target.id == admin.id and payload.role != "admin":
        raise ConflictStateError("You cannot demote your own Admin account.")
    if prev_role == "admin" and payload.role != "admin" and target.is_active:
        if _count_active_admins(db) <= 1:
            raise ConflictStateError("Cannot demote the last active Admin account.")

    target.role = payload.role
    target.updated_at = utc_now_iso()
    log_audit(
        db,
        request_id=None,
        actor_user_id=admin.id,
        actor_role=admin.role,
        actor_name=admin.full_name,
        event_type="state_transition",
        action="admin_user_role_changed",
        details={"target_user_id": target.id, "from_role": prev_role, "to_role": payload.role},
    )
    db.commit()
    return {"user": _safe_user_dict(target)}


@router.patch("/users/{user_id}/status")
def admin_change_user_status(
    user_id: str,
    payload: AdminChangeStatusPayload,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = _get_non_deleted_user(db, user_id)

    if not payload.is_active:
        if target.id == admin.id:
            raise ConflictStateError("You cannot deactivate your own active Admin account.")
        if target.role == "admin" and target.is_active and _count_active_admins(db) <= 1:
            raise ConflictStateError("Cannot deactivate the last active Admin account.")

    target.is_active = payload.is_active
    target.updated_at = utc_now_iso()
    log_audit(
        db,
        request_id=None,
        actor_user_id=admin.id,
        actor_role=admin.role,
        actor_name=admin.full_name,
        event_type="state_transition",
        action="admin_user_status_changed",
        details={"target_user_id": target.id, "email": target.email, "is_active": payload.is_active},
    )
    db.commit()
    return {"user": _safe_user_dict(target)}


@router.post("/users/{user_id}/reset-password")
def admin_reset_password(
    user_id: str,
    payload: AdminResetPasswordPayload,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = _get_non_deleted_user(db, user_id)
    target.password_hash = hash_password(payload.new_password)
    target.updated_at = utc_now_iso()
    log_audit(
        db,
        request_id=None,
        actor_user_id=admin.id,
        actor_role=admin.role,
        actor_name=admin.full_name,
        event_type="state_transition",
        action="admin_password_reset",
        details={"target_user_id": target.id, "email": target.email},
    )
    db.commit()
    return {"message": f"Password reset cleanly for {target.email}.", "user": _safe_user_dict(target)}


@router.delete("/users/{user_id}")
def admin_delete_user(
    user_id: str,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = _get_non_deleted_user(db, user_id)
    if target.id == admin.id:
        raise ConflictStateError("You cannot delete your own active Admin account.")
    if target.role == "admin" and target.is_active and _count_active_admins(db) <= 1:
        raise ConflictStateError("Cannot remove the last active Admin account.")

    now = utc_now_iso()
    target.is_deleted = True
    target.is_active = False
    target.deleted_at = now
    target.updated_at = now

    log_audit(
        db,
        request_id=None,
        actor_user_id=admin.id,
        actor_role=admin.role,
        actor_name=admin.full_name,
        event_type="state_transition",
        action="admin_user_deleted",
        details={"target_user_id": target.id, "email": target.email, "strategy": "soft_delete"},
    )
    db.commit()
    return {"message": f"User '{target.email}' removed safely (soft-deleted; historical records preserved).", "deleted_user_id": target.id}
