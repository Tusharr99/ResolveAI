"""Tests for SQLAlchemy persistence, knowledge freshness checks, reproduction, and sandbox tools."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from backend.app.database import db_session, init_db, utc_now_iso
from backend.app.errors import ToolSandboxError
from backend.app.models import RequestRecord
from backend.app.services.audit import list_audit_logs
from backend.app.services.knowledge import retrieve_knowledge_records, verify_knowledge_record
from backend.app.services.seed import seed_defaults
from backend.app.tools.sandbox_tools import SandboxToolKit
from sample_app.data.seed_sample_db import seed_database, seed_logs


@pytest.fixture()
def isolated_env(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "resolveai_tools.db"
    init_db(db_path)

    sample_copy = tmp_path / "sample_app"
    shutil.copytree(
        Path("sample_app"),
        sample_copy,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
    )
    seed_database(sample_copy / "data" / "collections.db")
    seed_logs(sample_copy / "logs" / "app.log")

    with db_session(db_path) as session:
        seed_defaults(session)
        now = utc_now_iso()
        session.add(
            RequestRecord(
                id="REQ-1001",
                title="Dashboard mismatch",
                description="Test request",
                requester_user_id="USR-REQ",
                requester_name="Requester 01",
                status="investigating",
                created_at=now,
                updated_at=now,
            )
        )
    return db_path, sample_copy


def test_knowledge_source_references_and_freshness_checks(isolated_env: tuple[Path, Path]) -> None:
    db_path, _ = isolated_env
    with db_session(db_path) as session:
        hits = retrieve_knowledge_records(session, query="settlement principal floor")
        assert len(hits) >= 1
        kb_1004 = next(h for h in hits if h["id"] == "KB-1004")
        assert kb_1004["source_reference"] == "sample_app/services/settlement.py#L1-L26"
        assert kb_1004["is_fresh"] is False
        assert "stale" in kb_1004["freshness_status"]

        fresh_only = retrieve_knowledge_records(session, query="settlement principal floor", include_stale=False)
        assert all(h["id"] != "KB-1004" for h in fresh_only)

        refreshed = verify_knowledge_record(session, "KB-1004")
        assert refreshed["is_fresh"] is True
        assert refreshed["freshness_status"] == "fresh"


def test_reproduce_issue_and_sandbox_investigation_tools(isolated_env: tuple[Path, Path]) -> None:
    db_path, sample_copy = isolated_env
    with db_session(db_path) as session:
        tk = SandboxToolKit(session, sample_app_dir=sample_copy, actor_user_id="USR-DEV", actor_role="developer", actor_name="Developer 01")

        # Reproduce dashboard bug in isolated sandbox
        repro = tk.reproduce_issue(
            module_path="sample_app.services.dashboard",
            callable_name="get_collection_metrics",
            kwargs={"db_path": str(sample_copy / "data" / "collections.db")},
            request_id="REQ-1001",
        )
        assert repro["reproduced"] is True
        assert repro["output"]["total_collected"] == 238500.0

        # Reproduce 7pm dialer block
        dialer_repro = tk.reproduce_issue(
            module_path="sample_app.services.dialer",
            callable_name="can_place_outbound_call",
            kwargs={"current_local_dt": "2026-12-12T19:05:00", "daily_attempts_today": 0},
            request_id="REQ-1001",
        )
        assert dialer_repro["reproduced"] is True
        assert dialer_repro["output"]["allowed"] is False
        assert dialer_repro["output"]["reason_code"] == "DIALER_WINDOW_BLOCKED"

        # Disallowed module blocked
        with pytest.raises(ToolSandboxError):
            tk.reproduce_issue(module_path="os", callable_name="system", request_id="REQ-1001")

        # Read-only DB enforcement
        with pytest.raises(ToolSandboxError):
            tk.query_sample_db("DROP TABLE loans", request_id="REQ-1001")

        # Path traversal enforcement
        with pytest.raises(ToolSandboxError):
            tk.read_file_lines("../backend/app/main.py", request_id="REQ-1001")


def test_patch_and_isolated_pytest_runner_with_audit(isolated_env: tuple[Path, Path]) -> None:
    db_path, sample_copy = isolated_env
    with db_session(db_path) as session:
        tk = SandboxToolKit(session, sample_app_dir=sample_copy, actor_user_id="USR-DEV", actor_role="developer", actor_name="Developer 01")
        baseline = tk.run_isolated_tests(request_id="REQ-1001", test_target="tests/test_dashboard.py")
        assert baseline["passed"] is False

        orig = (sample_copy / "services" / "dashboard.py").read_text(encoding="utf-8")
        fixed = orig.replace(
            "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id",
            "LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id AND pa.status = 'settled'",
        )
        patch = tk.propose_patch(
            request_id="REQ-1001",
            target_file="services/dashboard.py",
            proposed_content=fixed,
            summary="Exclude failed/reversed/pending payment attempts",
        )
        assert "AND pa.status = 'settled'" not in (sample_copy / "services" / "dashboard.py").read_text(encoding="utf-8")

        patched = tk.run_isolated_tests(request_id="REQ-1001", test_target="tests/test_dashboard.py", patch_id=patch["patch_id"])
        assert patched["passed"] is True

        audits = list_audit_logs(session, request_id="REQ-1001", event_type="tool_execution")
        tool_actions = {a["action"] for a in audits}
        assert {"tool:propose_patch", "tool:run_isolated_tests"} <= tool_actions
