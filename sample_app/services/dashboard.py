"""Collection dashboard metrics service for FinCollect CRM."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "collections.db"


def get_collection_metrics(db_path: Path | None = None) -> dict[str, Any]:
    """Return aggregate collection dashboard metrics.

    Note: Joins loans to payment_attempts to compute summary totals.
    """
    target_db = db_path or DEFAULT_DB_PATH
    conn = sqlite3.connect(str(target_db))
    conn.row_factory = sqlite3.Row
    try:
        # BUG: Missing filter `WHERE pa.status = 'settled'` causes failed, reversed,
        # and pending payment attempts to be summed into total_collected and payment_count.
        row = conn.execute(
            """
            SELECT
                COUNT(DISTINCT l.loan_id) AS active_loans,
                COALESCE(SUM(pa.amount), 0.0) AS total_collected,
                COUNT(pa.attempt_id) AS payment_count
            FROM loans l
            LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id
            """
        ).fetchone()

        by_region_rows = conn.execute(
            """
            SELECT
                l.region AS region,
                COALESCE(SUM(pa.amount), 0.0) AS collected
            FROM loans l
            LEFT JOIN payment_attempts pa ON l.loan_id = pa.loan_id
            GROUP BY l.region
            ORDER BY l.region
            """
        ).fetchall()

        return {
            "active_loans": int(row["active_loans"]),
            "total_collected": round(float(row["total_collected"]), 2),
            "payment_count": int(row["payment_count"]),
            "by_region": {r["region"]: round(float(r["collected"]), 2) for r in by_region_rows},
        }
    finally:
        conn.close()
