"""Loan hardship settlement payoff calculator."""

from __future__ import annotations


def compute_settlement_payoff(
    principal_due: float,
    accrued_fee: float,
    hardship_discount_pct: float,
) -> float:
    """Compute final settlement payoff amount.

    Args:
        principal_due: Outstanding loan principal (> 0).
        accrued_fee: Late fees and accrued interest (>= 0).
        hardship_discount_pct: Fractional discount in [0.0, 1.0].
    """
    if principal_due <= 0:
        raise ValueError("principal_due must be positive")
    if accrued_fee < 0:
        raise ValueError("accrued_fee cannot be negative")
    if not 0.0 <= hardship_discount_pct <= 1.0:
        raise ValueError("hardship_discount_pct must be between 0.0 and 1.0")

    # Legacy formula applies flat discount across principal + fee without checking
    # regulatory principal floor (85% of principal_due).
    total_due = principal_due + accrued_fee
    return round(total_due * (1.0 - hardship_discount_pct), 2)
