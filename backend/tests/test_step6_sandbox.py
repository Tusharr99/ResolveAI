"""Step 6 verification tests: bug investigation sandbox, approval gate, isolated working copy, and unchanged original."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.database import db_session
from backend.app.main import app
from backend.app.models import PatchProposal, TestRun
from backend.app.tools.sandbox_tools import SandboxToolKit
from backend.tests.test_scenarios_e2e import AnalyticalWorkflowLLM


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_step6_full_investigation_approval_isolated_working_copy_and_unchanged_original(
    api_client: TestClient, auth_tokens: dict[str, dict[str, str]], test_workspace: dict[str, Path]
) -> None:
    sample_dir = test_workspace["sample_dir"]
    orig_dash_file = sample_dir / "services" / "dashboard.py"
    orig_hash = _sha256(orig_dash_file)

    app.state.llm_override = AnalyticalWorkflowLLM(sample_dir)

    # 3 & 4 & 5. User reports dashboard bug -> contextual questions -> investigation -> patch proposal
    r1 = api_client.post(
        "/api/v1/requests",
        headers=auth_tokens["requester"],
        json={
            "title": "Dashboard metrics mismatch",
            "description": "The collection dashboard is showing incorrect numbers.",
        },
    )
    assert r1.status_code == 201
    req_id = r1.json()["request"]["id"]
    assert r1.json()["request"]["status"] == "gathering_requirements"

    r2 = api_client.post(
        f"/api/v1/requests/{req_id}/messages",
        headers=auth_tokens["requester"],
        json={
            "content": "total_collected shows 238,500 across 8 payments instead of 145,000 settled across 4 payments.",
            "message_type": "clarification_answer",
        },
    )
    assert r2.status_code == 200
    bundle = r2.json()
    assert bundle["request"]["status"] == "awaiting_approval"
    assert len(bundle["patches"]) == 1
    patch = bundle["patches"][0]
    assert "AND pa.status = 'settled'" in patch["unified_diff"]
    assert patch["working_copy_path"] is None

    # Verify original sample_app file is still untouched before approval
    assert _sha256(orig_dash_file) == orig_hash

    # 6. Patch CANNOT be applied without authorized manager approval
    apr_id = bundle["approvals"][0]["id"]
    assert api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["requester"],
        json={"decision": "approved", "decision_notes": "Requester attempt"},
    ).status_code == 403
    assert api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["developer"],
        json={"decision": "approved", "decision_notes": "Developer attempt"},
    ).status_code == 403
    assert _sha256(orig_dash_file) == orig_hash

    # 7 & 8. Manager approves -> applied ONLY to isolated working copy & post-fix tests pass
    apr_res = api_client.post(
        f"/api/v1/approvals/{apr_id}/decide",
        headers=auth_tokens["manager"],
        json={"decision": "approved", "decision_notes": "Approved for isolated working copy"},
    )
    assert apr_res.status_code == 200
    assert apr_res.json()["status"] == "approved"

    after = api_client.get(f"/api/v1/requests/{req_id}", headers=auth_tokens["manager"]).json()
    wc_path_str = after["patches"][0]["working_copy_path"]
    assert wc_path_str is not None
    wc_app = Path(wc_path_str)
    try:
        assert wc_app.exists()
        assert "AND pa.status = 'settled'" in (wc_app / "services" / "dashboard.py").read_text(encoding="utf-8")
        # Post-apply test run recorded and passed!
        assert len(after["test_runs"]) >= 2
        assert all(tr["passed"] for tr in after["test_runs"])
        assert after["request"]["status"] == "resolved"

        # Run the COMPLETE sample_app test suite inside the isolated working copy
        import subprocess
        import sys
        full_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "sample_app/tests", "-v"],
            cwd=str(wc_app.parent),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert "test_dashboard_excludes_non_settled_payments PASSED" in full_proc.stdout
        assert "test_allows_call_during_business_hours PASSED" in full_proc.stdout
        assert "test_blocks_call_after_7pm PASSED" in full_proc.stdout
        assert "test_blocks_when_daily_attempts_exceeded PASSED" in full_proc.stdout
        assert "test_zero_discount_returns_full_balance PASSED" in full_proc.stdout
        assert "test_legacy_partner_flat_discount_contract PASSED" in full_proc.stdout
        assert "test_hardship_discount_preserves_principal_floor FAILED" in full_proc.stdout
        assert "1 failed, 6 passed" in full_proc.stdout

        # 9. Original sample_app remains byte-for-byte unchanged!
        assert _sha256(orig_dash_file) == orig_hash
        assert "AND pa.status = 'settled'" not in orig_dash_file.read_text(encoding="utf-8")
    finally:
        shutil.rmtree(wc_app.parent, ignore_errors=True)


def test_step6_tool_aliases_and_baseline_bug_detection(test_workspace: dict[str, Path]) -> None:
    sample_dir = test_workspace["sample_dir"]
    with db_session(test_workspace["db_path"]) as session:
        tk = SandboxToolKit(session, sample_app_dir=sample_dir, actor_user_id="USR-DEV", actor_role="developer", actor_name="Developer 01")

        files = tk.list_project_files()["files"]
        assert "services/dashboard.py" in files
        assert "BUSINESS_RULES.md" in files

        src = tk.read_source_file("services/dashboard.py", 1, 55)
        assert "LEFT JOIN payment_attempts" in src["content"]

        hits = tk.search_project_code("SUM(pa.amount)")
        assert any(m["file"] == "services/dashboard.py" for m in hits["matches"])

        logs = tk.read_application_logs("METRICS_RECONCILIATION_MISMATCH")
        assert logs["count"] == 1

        db_rows = tk.query_sample_database("SELECT status, COUNT(*) AS cnt, SUM(amount) AS total FROM payment_attempts GROUP BY status")
        by_status = {r["status"]: r for r in db_rows["rows"]}
        assert by_status["settled"]["cnt"] == 4
        assert by_status["settled"]["total"] == 145000.0

        # Ensure request row exists for FK before running project tests
        from backend.app.database import utc_now_iso
        from backend.app.models import RequestRecord
        now = utc_now_iso()
        session.add(
            RequestRecord(
                id="REQ-9001",
                title="Baseline test check",
                description="Check",
                requester_user_id="USR-DEV",
                requester_name="Developer 01",
                status="investigating",
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()

        baseline = tk.run_project_tests(request_id="REQ-9001", test_target="tests/test_dashboard.py")
        assert baseline["passed"] is False
        assert baseline["failed_tests"] == 1
        assert "238500.0 == 145000.0" in baseline["stdout"]

        # Verify DB persisted TestRun and PatchProposal remain isolated
        run_row = session.execute(select(TestRun).where(TestRun.request_id == "REQ-9001")).scalar_one()
        assert run_row.passed is False
