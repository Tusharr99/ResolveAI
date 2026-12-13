"""Tests for FinCollect collection dashboard metrics."""

from pathlib import Path

from sample_app.data.seed_sample_db import seed_database
from sample_app.services.dashboard import get_collection_metrics


def test_dashboard_excludes_non_settled_payments(tmp_path: Path) -> None:
    db_path = seed_database(tmp_path / "collections.db")
    metrics = get_collection_metrics(db_path=db_path)

    assert metrics["active_loans"] == 4
    # Only PAY-02 (25000), PAY-04 (35000), PAY-06 (22000), PAY-08 (63000) are settled = 145000.0
    assert metrics["total_collected"] == 145000.0
    assert metrics["payment_count"] == 4
    assert metrics["by_region"] == {
        "North": 22000.0,
        "South": 35000.0,
        "West": 88000.0,
    }
