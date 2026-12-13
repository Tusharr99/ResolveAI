# FinCollect CRM — Business Rules

## 1. Collection Dashboard Metrics (`services/dashboard.py`)
- **Rule 1.1 — Settled Payments Only (Collection Amount):** `total_collected` and regional `by_region` totals MUST sum `payment_attempts.amount` **only** where `payment_attempts.status = 'settled'`. Rows with `status IN ('failed', 'reversed', 'pending')` must be excluded.
- **Rule 1.2 — Settled Payment Count:** `payment_count` MUST count only settled payment transactions (`status = 'settled'`), not failed retries, reversals, or pending attempts.
- **Seeded Baseline Truth (`data/seed_sample_db.py`):**
  - `active_loans`: `4` (`LN-1001`..`LN-1004`)
  - Settled `payment_attempts`: `PAY-02` (25,000), `PAY-04` (35,000), `PAY-06` (22,000), `PAY-08` (63,000) -> `total_collected = 145000.0`, `payment_count = 4`.
  - Non-settled attempts (`PAY-01` failed, `PAY-03` reversed, `PAY-05` pending, `PAY-07` failed) total `93500.0` across 4 attempts.

## 2. Outbound Dialer Compliance (`services/dialer.py` & `config/dialer_policy.json`)
- **Rule 2.1 — Calling Window (`RBI-COLL-2024-7PM`):** Outbound collection calls are permitted strictly between `08:00` and `19:00` (`Asia/Kolkata`). Calls at or after `19:00` must be blocked with `DIALER_WINDOW_BLOCKED`.
- **Rule 2.2 — Daily Contact Cap:** Maximum `3` outbound attempts per customer per day (`DAILY_ATTEMPT_CAP_REACHED`).

## 3. Hardship Settlement Invariants (`services/settlement.py`)
- **Rule 3.1 — Principal Floor:** Regulatory policy requires hardship settlement payoff to remain `>= 85%` of `principal_due`.
- **Rule 3.2 — Legacy Partner Contract Conflict:** Legacy Partner API v1 contract test expects a flat discount across `principal_due + accrued_fee`, requiring architectural/product escalation rather than unilateral test modification.
