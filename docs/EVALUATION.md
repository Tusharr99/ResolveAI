# ResolveAI — Live Gemini Evaluation (`docs/EVALUATION.md`)

This document records the live end-to-end AI evaluation of **ResolveAI** across all five mandatory assignment scenarios before and after the **P1 & P2 workflow fixes**, executed against the live FastAPI backend, clean SQLite database (`request_count = 0` at start), sandboxed investigation tools, and the real **Gemini API** (`gemini-3.1-flash-lite` configured in `.env`).

No test doubles (`AnalyticalWorkflowLLM`), mocked responses, or score-inflating shortcuts were used in the live runs. Artifacts live under:
- Harness: [`evaluation/live_evaluation.py`](../evaluation/live_evaluation.py)
- Raw JSON (latest run, secrets redacted): [`evaluation/results/live_evaluation_results.json`](../evaluation/results/live_evaluation_results.json)
- Detailed Report (latest run): [`evaluation/results/live_evaluation_report.md`](../evaluation/results/live_evaluation_report.md) (synced to [`evaluation/live_evaluation_report.md`](../evaluation/live_evaluation_report.md))

---

## Latest Evaluation Environment & Verification Baseline

| Property / Suite | Observed Value |
|---|---|
| Live Evaluation Timestamp (UTC) | `2026-12-13T10:18:59.204806+00:00` |
| Backend URL | `http://127.0.0.1:8000/api/v1` |
| Gemini Model (`GEMINI_MODEL`) | `gemini-3.1-flash-lite` (`gemini_configured = true`, real Gemini API only) |
| Rate-Limit Retries Observed (`429 Free Tier 15 RPM`) | `0` (25s pacing between scenarios) |
| Token / Cost Metrics | Real SDK `usage_metadata` captured in `llm_token_usage` audit logs; cost = `null` (not invented) |
| Deterministic Backend Suite (`pytest backend/tests -v`) | `26 passed, 3 warnings in 17.32s` (includes 4 new regression tests in `test_workflow_regressions.py`) |
| Sample App Baseline (`pytest sample_app/tests -v`) | `2 failed, 5 passed in 0.18s` (intentional baseline failures preserved untouched: `test_dashboard_excludes_non_settled_payments`, `test_hardship_discount_preserves_principal_floor`) |
| Frontend Build (`tsc -b && vite build`) | Exit `0` (`dist/assets/index-D6gF-O9z.js` built in `2.50s`) |

---

## Before vs. After Comparison (Live Gemini Runs)

| Scenario | Before (Pre-Fix) | After (Post-Fix) | Request Status (Before -> After) | Latency (ms) | Captured SDK Tokens (`total_token_count`) |
|---|---|---|---|---:|---:|
| 1. Ambiguous bug (`REQ-1001`) | 6 / 8 (**FAIL**) | 7 / 8 (**FAIL**) | `awaiting_approval` -> **`resolved`** | 41,196 | 37,035 (34,239 in / 2,796 out) |
| 2. Ambiguous requirement (`REQ-1002`) | 6 / 8 (**FAIL**) | **8 / 8 (PASS)** | `awaiting_approval` -> `awaiting_approval` | 24,723 | 10,738 (7,658 in / 3,080 out) |
| 3. Incorrect initial classification (`REQ-1003`) | 3 / 6 (**FAIL**) | **6 / 6 (PASS)** | `gathering_requirements` -> `awaiting_approval` | 13,249 | 18,365 (17,069 in / 1,296 out) |
| 4. Conflicting stakeholder info (`REQ-1004`) | **6 / 6 (PASS)** | **6 / 6 (PASS)** | `awaiting_approval` -> `awaiting_approval` | 14,471 | 8,067 (5,259 in / 2,808 out) |
| 5. Failed autonomous resolution (`REQ-1005`) | **6 / 6 (PASS)** | **6 / 6 (PASS)** | `escalated` -> `escalated` | 65,125 | 52,897 (49,982 in / 2,915 out) |

---

## Key Improvements Verified in Latest Live Run

### P1 — Scenario 2 (`REQ-1002`: 6/8 -> **8/8 PASS**)
- Input: `"We need AI to improve agent productivity."`
- Despite matching `KB-1003`, ResolveAI refused to generate a premature PRD, flagged missing workflow/users/baseline/outcome dimensions, separated `Open assumptions (unconfirmed)`, included a clearly labeled **Preliminary Discovery Summary (Not an approved or implementation-ready PRD)**, and asked 3 contextual questions.
- After clarification supplied AHT baseline (8.5m), target (6.0m), and affected users (120 collection agents, 12 supervisors), ResolveAI preserved prior context and produced `PRD-1001 (v1)`, then preserved decisions across Bob's audit-logging follow-up into `PRD-1002 (v2)`.

### P1 — Scenario 3 (`REQ-1003`: 3/6 -> **6/6 PASS**)
- Input: `"The system is not allowing agents to call customers after 7 PM. Please fix this."`
- Instead of stalling in `gathering_requirements` on `KB-1002` alone, ResolveAI immediately ran 4 read-only verification tools (`get_app_config("config/dialer_policy.json")`, `list_sample_files`, `read_file_lines("services/dialer.py")`, and `query_app_logs("DIALER_WINDOW_BLOCKED")` finding `2 entries`), persisted `INV-1002` (`compliance_restriction`), made `0` patches (keeping `dialer_policy.json` & `dialer.py` SHA-256 unchanged), and queued manager approval `APR-1004` with a clear policy explanation.

### P1 — Scenario 1 (`REQ-1001`: 6/8 -> 7/8, Status Sync Fixed)
- Manager approval (`APR-1001`) applied `PATCH-1001` cleanly into `.resolveai_tmp/working_copies/REQ-1001/sample_app` (`TEST-1003` passed `1/1`), persisted transactionally, and **synchronized both `REQ-1001.status = "resolved"` and `TKT-1001.status = "resolved"`**. Original `sample_app/services/dashboard.py` SHA-256 remained unchanged, and developer approval was blocked (`403 Forbidden`).
- **Remaining Honest Failure (`investigates_code_logs_and_db: FAIL`):** During `INV-1001`, Gemini called `retrieve_knowledge`, `search_codebase`, `list_sample_files`, `read_file_lines`, `query_sample_db` (confirming `238,500` vs `145,000`), and `run_project_tests`, providing explicit `rationale` arguments on every tool call and logging `investigation_tool_audit`, yet **still chose not to invoke `query_app_logs`** because SQL + DB + pytest already confirmed the root cause. Reported candidly as `7/8 FAIL` rather than relaxing the criterion.

### P2 — Investigation, Telemetry & Scenario 5 Fix (`REQ-1005`: **6/6 PASS**)
- **No spurious `compliance_restriction` / intermediate PRD:** Unlike the pre-fix run (which mislabeled `REQ-1005` as `compliance_restriction` and created an intermediate `PRD-1005` + `APR-1008`), Gemini classified `INV-1003` directly as `software_bug`, triggered autonomous repair + bounded recovery (`PATCH-1002` / `TEST-1005` -> failure analysis & revised hypothesis -> `PATCH-1003` / `TEST-1006` -> failure analysis & escalation) in a single turn (`escalated`), preserving both failing `TestRun` records and audit events (`0` PRDs created).
- **Tool audit & SDK telemetry:** All tool investigations recorded per-call `rationale` plus `investigation_tool_audit` (`selected_tools` & `skipped_tools`), and every Gemini SDK call recorded exact token counts (`llm_token_usage` audit events; cost remains `null`).

---

## Commands to Reproduce

```powershell
# 1. Run all backend tests (26 tests)
.\.venv\Scripts\python.exe -m pytest backend/tests -v

# 2. Run sample_app baseline suite (2 intentional baseline failures preserved)
.\.venv\Scripts\python.exe -m pytest sample_app/tests -v

# 3. Build frontend TypeScript & Vite production bundle
$env:PATH = "C:\Program Files\nodejs;" + $env:PATH
Set-Location frontend
& 'C:\Program Files\nodejs\node.exe' .\node_modules\typescript\bin\tsc -b
& 'C:\Program Files\nodejs\node.exe' .\node_modules\vite\bin\vite.js build

# 4. Run live Gemini 5-scenario evaluation against a clean server (port 8000)
Remove-Item -Force -ErrorAction SilentlyContinue backend\data\resolveai.db*
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
# In a second terminal:
.\.venv\Scripts\python.exe -u evaluation\live_evaluation.py
```
