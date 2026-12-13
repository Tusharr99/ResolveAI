"""Signed Bearer token authentication and server-side RBAC enforcement."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, Callable
from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_config
from backend.app.database import get_db
from backend.app.errors import AuthenticationError, AuthorizationError
from backend.app.models import User
from backend.app.services.audit import log_audit


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt_bytes = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 120_000)
    return f"{salt_bytes.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        salt_hex, expected_hex = stored_hash.split("$", 1)
        salt_bytes = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    candidate_digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 120_000).hex()
    return hmac.compare_digest(candidate_digest, expected_hex)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(val: str) -> bytes:
    padding = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + padding)


def create_access_token(user: User) -> tuple[str, int]:
    """Create an HMAC-SHA256 signed Bearer token bound to user ID, role, and expiry."""
    cfg = get_config()
    now = int(time.time())
    exp = now + cfg.token_ttl_seconds
    payload = {
        "sub": user.id,
        "role": user.role,
        "iat": now,
        "exp": exp,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(cfg.auth_secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}", cfg.token_ttl_seconds


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify HMAC-SHA256 signature and expiration on a Bearer token."""
    cfg = get_config()
    parts = token.strip().split(".")
    if len(parts) != 2:
        raise AuthenticationError("Malformed Bearer token.")
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(cfg.auth_secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(provided_sig, expected_sig):
            raise AuthenticationError("Invalid Bearer token signature.")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except AuthenticationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise AuthenticationError("Invalid Bearer token encoding.") from exc

    if int(payload.get("exp", 0)) <= int(time.time()):
        raise AuthenticationError("Bearer token has expired.")
    return payload


def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> User:
    """Resolve authenticated user strictly from signed Authorization: Bearer <token>."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError(
            "Authentication required. Sign in via POST /api/v1/auth/login and provide Authorization: Bearer <token>."
        )

    token = authorization.split(" ", 1)[1].strip()
    payload = decode_access_token(token)
    user_id = str(payload.get("sub") or "")
    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if not user or user.is_deleted or not user.is_active or user.role != payload.get("role"):
        raise AuthenticationError("Authenticated user account is invalid, inactive, or role-mismatched.")
    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """FastAPI dependency enforcing server-side RBAC roles and auditing denials."""

    def _checker(
        request: Request,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        if user.role not in allowed_roles:
            log_audit(
                db,
                request_id=None,
                actor_user_id=user.id,
                actor_role=user.role,
                actor_name=user.display_name,
                event_type="rbac_denial",
                action="access_denied",
                details={
                    "path": str(request.url.path),
                    "method": request.method,
                    "required_roles": list(allowed_roles),
                    "actual_role": user.role,
                },
            )
            db.commit()
            raise AuthorizationError(
                f"Role '{user.role}' is not authorized. Required role: {', '.join(allowed_roles)}.",
                details={"required_roles": list(allowed_roles), "actual_role": user.role},
            )
        return user

    return _checker
