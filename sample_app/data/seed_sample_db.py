"""Deterministic seeder for FinCollect CRM operational database and logs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "collections.db"
LOG_PATH = BASE_DIR / "logs" / "app.log"
POLICY_PATH = BASE_DIR / "config" / "dialer_policy.json"


def seed_database(db_path: Path | None = None) -> Path:
    target_db = db_path or DB_PATH
    target_db.parent.mkdir(parents=True, exist_ok=True)
    if target_db.exists():
        target_db.unlink()

    conn = sqlite3.connect(str(target_db))
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE loans (
                loan_id TEXT PRIMARY KEY,
                customer_name TEXT NOT NULL,
                region TEXT NOT NULL,
                principal_due REAL NOT NULL,
                accrued_fee REAL NOT NULL,
                status TEXT NOT NULL,
                assigned_agent TEXT NOT NULL
            );

            CREATE TABLE payment_attempts (
                attempt_id TEXT PRIMARY KEY,
                loan_id TEXT NOT NULL REFERENCES loans(loan_id),
                amount REAL NOT NULL,
                status TEXT NOT NULL, -- settled | failed | reversed | pending
                channel TEXT NOT NULL,
                attempted_at TEXT NOT NULL
            );

            CREATE TABLE call_logs (
                call_id TEXT PRIMARY KEY,
                loan_id TEXT NOT NULL REFERENCES loans(loan_id),
                agent_id TEXT NOT NULL,
                local_time TEXT NOT NULL,
                outcome TEXT NOT NULL,
                reason_code TEXT
            );
            """
        )

        loans = [
            ("LN-1001", "Aarav Mehta", "West", 50000.0, 2500.0, "delinquent", "agent-riya"),
            ("LN-1002", "Priya Nair", "South", 75000.0, 4000.0, "delinquent", "agent-kabir"),
            ("LN-1003", "Rohan Sharma", "North", 40000.0, 1500.0, "partial", "agent-riya"),
            ("LN-1004", "Sneha Kulkarni", "West", 60000.0, 3000.0, "settled", "agent-ananya"),
        ]
        cur.executemany(
            "INSERT INTO loans VALUES (?, ?, ?, ?, ?, ?, ?)",
            loans,
        )

        # Settled total = 25000 + 35000 + 22000 + 63000 = 145000.0 (4 settled payments)
        # Non-settled total = 25000 (failed) + 35000 (reversed) + 18500 (pending) + 15000 (failed) = 93500.0
        # Buggy dashboard sums all = 238500.0 across 8 attempts!
        payment_attempts = [
            ("PAY-01", "LN-1001", 25000.0, "failed", "upi", "2026-12-12T10:15:00+05:30"),
            ("PAY-02", "LN-1001", 25000.0, "settled", "upi", "2026-12-12T10:20:00+05:30"),
            ("PAY-03", "LN-1002", 35000.0, "reversed", "nach", "2026-12-12T11:00:00+05:30"),
            ("PAY-04", "LN-1002", 35000.0, "settled", "neft", "2026-12-12T12:30:00+05:30"),
            ("PAY-05", "LN-1003", 18500.0, "pending", "card", "2026-12-12T14:10:00+05:30"),
            ("PAY-06", "LN-1003", 22000.0, "settled", "upi", "2026-12-12T15:00:00+05:30"),
            ("PAY-07", "LN-1004", 15000.0, "failed", "upi", "2026-12-12T16:05:00+05:30"),
            ("PAY-08", "LN-1004", 63000.0, "settled", "neft", "2026-12-12T16:45:00+05:30"),
        ]
        cur.executemany(
            "INSERT INTO payment_attempts VALUES (?, ?, ?, ?, ?, ?)",
            payment_attempts,
        )

        call_logs = [
            ("CALL-01", "LN-1001", "agent-riya", "2026-12-12T11:10:00+05:30", "connected", "PROMISE_TO_PAY"),
            ("CALL-02", "LN-1002", "agent-kabir", "2026-12-12T18:45:00+05:30", "no_answer", "RING_NO_ANSWER"),
            ("CALL-03", "LN-1002", "agent-kabir", "2026-12-12T19:08:00+05:30", "blocked", "DIALER_WINDOW_BLOCKED"),
            ("CALL-04", "LN-1003", "agent-riya", "2026-12-12T19:35:00+05:30", "blocked", "DIALER_WINDOW_BLOCKED"),
        ]
        cur.executemany(
            "INSERT INTO call_logs VALUES (?, ?, ?, ?, ?, ?)",
            call_logs,
        )

        conn.commit()
    finally:
        conn.close()
    return target_db


def seed_logs(log_path: Path | None = None) -> Path:
    target_log = log_path or LOG_PATH
    target_log.parent.mkdir(parents=True, exist_ok=True)
    entries = [
        {
            "timestamp": "2026-12-12T16:50:00+05:30",
            "level": "INFO",
            "service": "settlement",
            "event": "SETTLEMENT_BATCH_SYNCED",
            "message": "Settled ledger total reconciled at 145000.0 across 4 settled transactions.",
        },
        {
            "timestamp": "2026-12-12T17:00:00+05:30",
            "level": "WARN",
            "service": "dashboard",
            "event": "METRICS_RECONCILIATION_MISMATCH",
            "message": "Collection dashboard reported total_collected=238500.0 across 8 attempts, exceeding settled ledger 145000.0 by 93500.0.",
        },
        {
            "timestamp": "2026-12-12T19:08:00+05:30",
            "level": "WARN",
            "service": "dialer",
            "event": "DIALER_WINDOW_BLOCKED",
            "message": "Blocked outbound call for agent-kabir on LN-1002 at 19:08 Asia/Kolkata: policy RBI-COLL-2024-7PM prohibits calls outside 08:00-19:00.",
        },
        {
            "timestamp": "2026-12-12T19:35:00+05:30",
            "level": "WARN",
            "service": "dialer",
            "event": "DIALER_WINDOW_BLOCKED",
            "message": "Blocked outbound call for agent-riya on LN-1003 at 19:35 Asia/Kolkata: policy RBI-COLL-2024-7PM prohibits calls outside 08:00-19:00.",
        },
        {
            "timestamp": "2026-12-12T20:05:00+05:30",
            "level": "ERROR",
            "service": "settlement",
            "event": "SETTLEMENT_CONTRACT_CONFLICT",
            "message": "Hardship payoff 600.0 for LN-9901 violated 85% principal floor (min 850.0); partner API v1 rejected capped payoff.",
        },
    ]
    target_log.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return target_log


def reset_sample_app_defaults() -> None:
    POLICY_PATH.parent.mkdir(parents=True, exist_ok=True)
    POLICY_PATH.write_text(
        json.dumps(
            {
                "calling_window_start": "08:00",
                "calling_window_end": "19:00",
                "timezone": "Asia/Kolkata",
                "enforce_compliance_cutoff": True,
                "max_daily_attempts_per_customer": 3,
                "compliance_policy_ref": "RBI-COLL-2024-7PM",
                "allow_supervisor_override": False,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    seed_database()
    seed_logs()


if __name__ == "__main__":
    reset_sample_app_defaults()
    print(f"Seeded {DB_PATH} and {LOG_PATH}")
