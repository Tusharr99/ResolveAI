"""Environment-driven configuration for ResolveAI backend."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_FILE = REPO_ROOT / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)

# Ephemeral per-process fallback secret if RESOLVEAI_AUTH_SECRET is unset (never a static constant)
_EPHEMERAL_AUTH_SECRET = secrets.token_urlsafe(32)


@dataclass(frozen=True)
class AppConfig:
    repo_root: Path
    db_path: Path
    sample_app_dir: Path
    gemini_api_key: str
    gemini_model: str
    auth_secret: str
    token_ttl_seconds: int
    allowed_origins: list[str]
    test_mode_enabled: bool
    max_tool_steps: int
    max_recovery_attempts: int
    default_knowledge_ttl_days: int


def _parse_allowed_origins(raw: str | None) -> list[str]:
    defaults = ["http://localhost:5173", "http://127.0.0.1:5173"]
    if not raw or not raw.strip():
        return defaults
    origins = [o.strip() for o in raw.split(",") if o.strip() and o.strip() != "*"]
    return origins or defaults


def get_config() -> AppConfig:
    """Load runtime configuration strictly from environment variables."""
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    model = (os.environ.get("GEMINI_MODEL") or "gemini-3.6-flash").strip()
    db_rel = (os.environ.get("RESOLVEAI_DB_PATH") or "backend/data/resolveai.db").strip()
    sample_rel = (os.environ.get("SAMPLE_APP_DIR") or "sample_app").strip()
    auth_secret = (os.environ.get("RESOLVEAI_AUTH_SECRET") or "").strip() or _EPHEMERAL_AUTH_SECRET

    db_path = Path(db_rel)
    if not db_path.is_absolute():
        db_path = REPO_ROOT / db_path

    sample_dir = Path(sample_rel)
    if not sample_dir.is_absolute():
        sample_dir = REPO_ROOT / sample_dir

    test_mode = (os.environ.get("RESOLVEAI_TEST_MODE") == "1") or bool(os.environ.get("PYTEST_CURRENT_TEST"))
    if os.environ.get("RESOLVEAI_TEST_MODE") == "0":
        test_mode = False

    return AppConfig(
        repo_root=REPO_ROOT,
        db_path=db_path,
        sample_app_dir=sample_dir,
        gemini_api_key=api_key,
        gemini_model=model,
        auth_secret=auth_secret,
        token_ttl_seconds=int(os.environ.get("RESOLVEAI_TOKEN_TTL_SECONDS", "28800")),
        allowed_origins=_parse_allowed_origins(os.environ.get("RESOLVEAI_CORS_ORIGINS")),
        test_mode_enabled=test_mode,
        max_tool_steps=int(os.environ.get("RESOLVEAI_MAX_TOOL_STEPS", "10")),
        max_recovery_attempts=int(os.environ.get("RESOLVEAI_MAX_RECOVERY_ATTEMPTS", "2")),
        default_knowledge_ttl_days=int(os.environ.get("RESOLVEAI_KB_TTL_DAYS", "90")),
    )
