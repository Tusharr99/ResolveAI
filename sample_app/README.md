# FinCollect CRM (`sample_app`) — Safe Local Bug Investigation Sandbox

`sample_app/` is a local Python + SQLite sample application used by ResolveAI to demonstrate evidence-based bug investigation, isolated test verification, human-approved working-copy patching, and escalation handling.

## Structure
- `config/dialer_policy.json` — Compliance calling-hours configuration (`RBI-COLL-2024-7PM`).
- `data/seed_sample_db.py` & `data/collections.db` — Synthetic loans, payment attempts, and call logs.
- `logs/app.log` — Structured JSONL application logs.
- `services/dashboard.py` — Collection dashboard metrics (contains intentional Bug 1 & Bug 2).
- `services/dialer.py` — Compliance calling-window guard.
- `services/settlement.py` — Hardship payoff calculator (conflicting contract invariants).
- `tests/` — Pytest suite (`test_dashboard.py`, `test_dialer.py`, `test_settlement.py`).

## Commands
```powershell
# Re-seed synthetic operational database and logs
.\.venv\Scripts\python.exe -m sample_app.data.seed_sample_db

# Run sample_app Pytest suite
.\.venv\Scripts\python.exe -m pytest sample_app/tests -v
```
