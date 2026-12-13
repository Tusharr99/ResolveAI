"""Outbound collection dialer compliance guard."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

POLICY_PATH = Path(__file__).resolve().parent.parent / "config" / "dialer_policy.json"


def load_dialer_policy(policy_path: Path | None = None) -> dict[str, Any]:
    path = policy_path or POLICY_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_hhmm(value: str) -> tuple[int, int]:
    hour_str, minute_str = value.split(":")
    return int(hour_str), int(minute_str)


def can_place_outbound_call(
    current_local_dt: datetime,
    daily_attempts_today: int = 0,
    policy_path: Path | None = None,
) -> dict[str, Any]:
    """Check whether an outbound collection call is permitted right now."""
    policy = load_dialer_policy(policy_path)
    max_attempts = int(policy.get("max_daily_attempts_per_customer", 3))
    if daily_attempts_today >= max_attempts:
        return {
            "allowed": False,
            "reason_code": "DAILY_ATTEMPT_CAP_REACHED",
            "reason": f"Customer already contacted {daily_attempts_today} times today (max {max_attempts}).",
            "policy_ref": policy.get("compliance_policy_ref"),
        }

    if policy.get("enforce_compliance_cutoff", True):
        start_h, start_m = _parse_hhmm(policy["calling_window_start"])
        end_h, end_m = _parse_hhmm(policy["calling_window_end"])
        current_hm = (current_local_dt.hour, current_local_dt.minute)
        if current_hm < (start_h, start_m) or current_hm >= (end_h, end_m):
            return {
                "allowed": False,
                "reason_code": "DIALER_WINDOW_BLOCKED",
                "reason": (
                    f"Outbound collection calls are blocked outside "
                    f"{policy['calling_window_start']}-{policy['calling_window_end']} "
                    f"{policy.get('timezone', 'local')} under compliance policy "
                    f"{policy.get('compliance_policy_ref', 'N/A')}."
                ),
                "policy_ref": policy.get("compliance_policy_ref"),
            }

    return {
        "allowed": True,
        "reason_code": "OK",
        "reason": "Call permitted within compliance calling window.",
        "policy_ref": policy.get("compliance_policy_ref"),
    }
