"""SQLAlchemy engine, session management, and SQLite initialization."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import get_config


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy ORM entities."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_ENGINES: dict[str, tuple[object, sessionmaker[Session]]] = {}


def get_engine_and_sessionmaker(db_path: Path | None = None) -> tuple[object, sessionmaker[Session]]:
    target = (db_path or get_config().db_path).resolve()
    key = str(target)
    if key in _ENGINES:
        return _ENGINES[key]

    target.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{target.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.close()

    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    _ENGINES[key] = (engine, session_factory)
    return engine, session_factory


def _migrate_users_schema(engine: object) -> None:
    """Safely upgrade an existing SQLite users table to email-based auth without losing data."""
    now = utc_now_iso()
    with engine.begin() as conn:  # type: ignore[attr-defined]
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()}
        if not cols:
            return
        if "email" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(180)"))
        if "full_name" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN full_name VARCHAR(120)"))
        if "is_deleted" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT 0"))
        if "updated_at" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN updated_at VARCHAR(50)"))
        if "last_login_at" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN last_login_at VARCHAR(50)"))
        if "deleted_at" not in cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN deleted_at VARCHAR(50)"))

        conn.execute(
            text(
                "UPDATE users SET full_name = COALESCE(NULLIF(full_name, ''), display_name) WHERE full_name IS NULL OR full_name = ''"
            )
        )
        conn.execute(
            text("UPDATE users SET updated_at = COALESCE(NULLIF(updated_at, ''), created_at, :now)"),
            {"now": now},
        )

        # Backfill missing emails safely and deduplicate any collisions
        rows = conn.execute(text("SELECT id, username, email FROM users ORDER BY created_at")).fetchall()
        seen_emails: set[str] = set()
        for uid, uname, existing_email in rows:
            candidate = (existing_email or "").strip().lower()
            if not candidate:
                raw_u = (uname or uid).strip().lower()
                candidate = raw_u if "@" in raw_u else f"{raw_u}@example.local"
            if candidate in seen_emails:
                local, _, domain = candidate.partition("@")
                candidate = f"{local}+{uid.lower()}@{domain or 'example.local'}"
            seen_emails.add(candidate)
            conn.execute(
                text("UPDATE users SET email = :email, username = COALESCE(NULLIF(username, ''), :email) WHERE id = :id"),
                {"email": candidate, "id": uid},
            )

        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)"))

    if "api_token" in cols:
        raw_conn = engine.raw_connection()  # type: ignore[attr-defined]
        try:
            cur = raw_conn.cursor()
            cur.execute("PRAGMA foreign_keys = OFF")
            cur.execute("BEGIN")
            cur.execute(
                """
                CREATE TABLE users_migrated (
                    id VARCHAR(40) NOT NULL PRIMARY KEY,
                    username VARCHAR(120) NOT NULL UNIQUE,
                    email VARCHAR(180) NOT NULL UNIQUE,
                    full_name VARCHAR(120) NOT NULL,
                    display_name VARCHAR(120) NOT NULL,
                    role VARCHAR(40) NOT NULL,
                    password_hash VARCHAR(256) NOT NULL,
                    is_active BOOLEAN NOT NULL DEFAULT 1,
                    is_deleted BOOLEAN NOT NULL DEFAULT 0,
                    created_at VARCHAR(50) NOT NULL,
                    updated_at VARCHAR(50) NOT NULL,
                    last_login_at VARCHAR(50),
                    deleted_at VARCHAR(50)
                )
                """
            )
            cur.execute(
                """
                INSERT INTO users_migrated (
                    id, username, email, full_name, display_name, role,
                    password_hash, is_active, is_deleted, created_at, updated_at, last_login_at, deleted_at
                )
                SELECT
                    id, username, email, full_name, display_name, role,
                    password_hash, is_active, is_deleted, created_at, updated_at, last_login_at, deleted_at
                FROM users
                """
            )
            cur.execute("DROP TABLE users")
            cur.execute("ALTER TABLE users_migrated RENAME TO users")
            cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)")
            raw_conn.commit()
            cur.execute("PRAGMA foreign_keys = ON")
            cur.close()
        finally:
            raw_conn.close()


def init_db(db_path: Path | None = None) -> Path:
    # Ensure ORM models are imported before create_all
    from backend.app.models import entities as _entities  # noqa: F401

    target = (db_path or get_config().db_path).resolve()
    engine, _ = get_engine_and_sessionmaker(target)
    Base.metadata.create_all(bind=engine)
    _migrate_users_schema(engine)
    return target


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[Session]:
    _, session_factory = get_engine_and_sessionmaker(db_path)
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a transactional SQLAlchemy Session."""
    with db_session() as session:
        yield session


def next_prefixed_id(session: Session, model_cls: type[Base], prefix: str, start: int = 1000) -> str:
    rows = session.execute(select(model_cls.id)).scalars().all()
    max_num = start
    for raw_id in rows:
        try:
            num = int(str(raw_id).split("-")[-1])
            if num > max_num:
                max_num = num
        except ValueError:
            continue
    return f"{prefix}-{max_num + 1}"
