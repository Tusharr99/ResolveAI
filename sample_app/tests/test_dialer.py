"""Tests for FinCollect dialer calling-window compliance."""

from datetime import datetime

from sample_app.services.dialer import can_place_outbound_call


def test_allows_call_during_business_hours() -> None:
    result = can_place_outbound_call(datetime(2026, 12, 12, 10, 30), daily_attempts_today=0)
    assert result["allowed"] is True
    assert result["reason_code"] == "OK"


def test_blocks_call_after_7pm() -> None:
    result = can_place_outbound_call(datetime(2026, 12, 12, 19, 5), daily_attempts_today=0)
    assert result["allowed"] is False
    assert result["reason_code"] == "DIALER_WINDOW_BLOCKED"
    assert "19:00" in result["reason"]


def test_blocks_when_daily_attempts_exceeded() -> None:
    result = can_place_outbound_call(datetime(2026, 12, 12, 14, 0), daily_attempts_today=3)
    assert result["allowed"] is False
    assert result["reason_code"] == "DAILY_ATTEMPT_CAP_REACHED"
