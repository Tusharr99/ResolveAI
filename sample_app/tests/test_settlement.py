"""Tests for FinCollect hardship settlement payoff invariants."""

from sample_app.services.settlement import compute_settlement_payoff


def test_zero_discount_returns_full_balance() -> None:
    assert compute_settlement_payoff(1000.0, 200.0, 0.0) == 1200.0


def test_hardship_discount_preserves_principal_floor() -> None:
    # Regulatory compliance invariant: payoff cannot drop below 85% of principal_due.
    payoff = compute_settlement_payoff(1000.0, 200.0, 0.50)
    assert payoff >= 850.0


def test_legacy_partner_flat_discount_contract() -> None:
    # Legacy Partner API v1 contract expects flat discount over (principal + accrued_fee).
    payoff = compute_settlement_payoff(1000.0, 200.0, 0.50)
    assert payoff == 600.0
