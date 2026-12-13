"""Email-based authentication, public requester registration, and safe user directory routes."""

from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_db, next_prefixed_id, utc_now_iso
from backend.app.errors import AuthenticationError, AuthorizationError, ConflictStateError
from backend.app.models import User
from backend.app.schemas.api import LoginPayload, RegisterPayload
from backend.app.services.audit import log_audit
from backend.app.services.auth import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["auth"])


def _safe_user_dict(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "full_name": u.full_name,
        "email": u.email,
        "display_name": u.display_name,
        "username": u.username,
        "role": u.role,
        "is_active": u.is_active,
        "created_at": u.created_at,
        "updated_at": u.updated_at,
        "last_login_at": u.last_login_at,
    }


@router.post("/auth/register", status_code=201)
def register(payload: RegisterPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Public self-registration strictly limited to creating Requester accounts."""
    if payload.role is not None and payload.role.strip().lower() != "requester":
        log_audit(
            db,
            request_id=None,
            actor_user_id=None,
            actor_role="anonymous",
            actor_name=payload.email,
            event_type="rbac_denial",
            action="public_role_escalation_blocked",
            details={"email": payload.email, "attempted_role": payload.role},
        )
        db.commit()
        raise AuthorizationError("Public registration only allows creating Requester accounts.")

    existing = db.execute(select(User).where(User.email == payload.email)).scalar_one_or_none()
    if existing:
        raise ConflictStateError(f"An account with email '{payload.email}' already exists.")

    now = utc_now_iso()
    user_id = next_prefixed_id(db, User, "USR", start=1000)
    new_user = User(
        id=user_id,
        username=payload.email,
        email=payload.email,
        full_name=payload.full_name,
        display_name=payload.full_name,
        role="requester",
        password_hash=hash_password(payload.password),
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
        actor_user_id=new_user.id,
        actor_role=new_user.role,
        actor_name=new_user.full_name,
        event_type="state_transition",
        action="user_registered",
        details={"email": new_user.email, "role": "requester"},
    )
    db.commit()
    return {
        "message": "Requester account created successfully. Please sign in with your email and password.",
        "user": _safe_user_dict(new_user),
    }


@router.post("/auth/login")
def login(payload: LoginPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    email = payload.email.strip().lower()
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if not user or user.is_deleted:
        log_audit(
            db,
            request_id=None,
            actor_user_id=None,
            actor_role="anonymous",
            actor_name=email,
            event_type="rbac_denial",
            action="login_failed",
            details={"email": email, "reason": "unknown_or_deleted"},
        )
        db.commit()
        raise AuthenticationError("Invalid email address or password.")

    if not user.is_active:
        log_audit(
            db,
            request_id=None,
            actor_user_id=user.id,
            actor_role=user.role,
            actor_name=user.full_name,
            event_type="rbac_denial",
            action="login_failed",
            details={"email": email, "reason": "inactive_account"},
        )
        db.commit()
        raise AuthenticationError("Account is deactivated. Contact a system administrator.")

    if not verify_password(payload.password, user.password_hash):
        log_audit(
            db,
            request_id=None,
            actor_user_id=user.id,
            actor_role=user.role,
            actor_name=user.full_name,
            event_type="rbac_denial",
            action="login_failed",
            details={"email": email, "reason": "invalid_password"},
        )
        db.commit()
        raise AuthenticationError("Invalid email address or password.")

    user.last_login_at = utc_now_iso()
    token, expires_in = create_access_token(user)
    log_audit(
        db,
        request_id=None,
        actor_user_id=user.id,
        actor_role=user.role,
        actor_name=user.full_name,
        event_type="system",
        action="login_succeeded",
        details={"email": user.email, "role": user.role},
    )
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": _safe_user_dict(user),
    }


@router.get("/users")
def list_users(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    users = (
        db.execute(select(User).where(User.is_deleted.is_(False)).order_by(User.id))
        .scalars()
        .all()
    )
    return [_safe_user_dict(u) for u in users]


@router.get("/auth/me")
def get_me(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return _safe_user_dict(current_user)
