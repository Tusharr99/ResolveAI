# ResolveAI — Autonomous AI Product & Engineering Agent

ResolveAI is an end-to-end Autonomous Product & Engineering Agent built with **FastAPI + SQLAlchemy + Python**, **SQLite**, **Google Gemini API (`google-genai`)**, **Pytest**, and a **React + TypeScript + Tailwind CSS** frontend.

---

## Security & Authentication Architecture

- **Signed Bearer Token Auth & PBKDF2 Passwords** (`backend/app/services/auth.py`, `backend/app/routes/auth.py`):
  - `POST /api/v1/auth/register` allows public registration strictly for the `requester` role (`403 FORBIDDEN` if a higher role is requested).
  - `POST /api/v1/auth/login` verifies email + salted PBKDF2-HMAC-SHA256 `password_hash` values in SQLite (rejecting inactive/deleted accounts) and issues HMAC-SHA256 signed Bearer tokens (`Authorization: Bearer <token>`).
  - Unsigned `X-User-Id` headers are rejected (`401 UNAUTHORIZED`).
  - `GET /api/v1/users` requires authentication and returns only safe public fields (`id`, `username`, `email`, `full_name`, `display_name`, `role`, `is_active`, `created_at`, `updated_at`, `last_login_at`).
- **Four-Role Server-Side RBAC** (`requester`, `developer`, `manager`, `admin`):
  - Enforced via `require_roles(...)` and `_enforce_request_access(...)` against the active database user record; unauthorized actions return `403 FORBIDDEN` and log `rbac_denial` audit events.
  - `requester`: public Sign Up allowed; own-request intake, follow-up, and reopening only.
  - `developer`: view all requests, run investigations/sandbox tools, create/update PRDs, manage technical tickets (cannot approve manager-only actions or manage users).
  - `manager`: review/approve patches and PRDs, resolve stakeholder conflicts and escalations (cannot create/delete Admins or modify user roles).
  - `admin`: dedicated Admin Dashboard (`/api/v1/admin/users/*`) for user lifecycle, role updates, activation/deactivation, password resets, safe soft-deletion, and platform-wide read oversight without bypassing manager-only approval controls.
- **Restricted CORS** (`backend/app/main.py`, `backend/app/config.py`):
  - Configured strictly via `RESOLVEAI_CORS_ORIGINS` (default `http://localhost:5173,http://127.0.0.1:5173`), disallowing wildcard `*` origins.
- **Sandbox Path & Subprocess Hardening** (`backend/app/tools/sandbox_tools.py`):
  - `_safe_sample_path`, `_safe_sandbox_resource_path`, `_safe_test_target`, `ALLOWED_REPRO_MODULES`, `ALLOWED_REPRO_KWARGS`, and stripped subprocess environments (`_subprocess_env`) prevent path traversal, external SQLite access, pytest flag injection, and env-secret leakage (`GEMINI_API_KEY`, `RESOLVEAI_AUTH_SECRET`).
  - Approved patches apply only to `.resolveai_tmp/working_copies/<request_id>/sample_app`, leaving original `sample_app/` unchanged.
- **Test-Only `llm_override` Guard** (`backend/app/routes/requests.py`):
  - `app.state.llm_override` is honored only when `RESOLVEAI_TEST_MODE=1` or under Pytest (`PYTEST_CURRENT_TEST`).

---

## Default Local MVP Accounts

Seeded automatically on first startup (`backend/app/services/seed.py`; development-only credentials, override via env vars):

| Email | Role | Default Dev Password |
|---|---|---|
| `requester01@gmail.com` | `requester` | `Requester123!` |
| `requester02@gmail.com` | `requester` | `Requester123!` |
| `developer01@gmail.com` | `developer` | `Developer123!` |
| `manager01@gmail.com` | `manager` | `Manager123!` |
| `admin01@gmail.com` | `admin` | `Admin123!` |

Public self-registration via **Sign Up** (`POST /api/v1/auth/register`) creates `requester` accounts directly; `developer` and `manager` accounts are provisioned by an `admin` from the **Admin Dashboard**.

---

## Setup Instructions

### 1. Environment Variables
Copy `.env.example` to `.env`:
```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.6-flash
RESOLVEAI_AUTH_SECRET=replace-with-random-secret
RESOLVEAI_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
RESOLVEAI_DB_PATH=backend/data/resolveai.db
SAMPLE_APP_DIR=sample_app
```

### 2. Backend Setup & Run
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m sample_app.data.seed_sample_db
.\.venv\Scripts\uvicorn.exe backend.app.main:app --reload --port 8000
```

### 3. Frontend Setup & Run
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
Open `http://127.0.0.1:5173/` and sign in with one of the local accounts above.

---

## Running Tests

```powershell
# Complete backend unit, security, RBAC, orchestrator, and Step 6 tests
.\.venv\Scripts\python.exe -m pytest backend/tests -v

# Original sample_app suite (baseline intentional failures preserved)
.\.venv\Scripts\python.exe -m pytest sample_app/tests -v

# Frontend TypeScript check & production build
cd frontend
npm.cmd run build
```

See [docs/LIMITATIONS.md](docs/LIMITATIONS.md) for documented architecture and security limitations.
