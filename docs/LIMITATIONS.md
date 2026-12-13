# ResolveAI — Architecture & Security Limitations

## 1. Authentication & Session Management
- **Local MVP Credentials & HMAC Tokens:** Authentication uses salted PBKDF2-HMAC-SHA256 passwords (`users.password_hash`) and HMAC-SHA256 signed Bearer tokens (`Authorization: Bearer <token>`) signed with `RESOLVEAI_AUTH_SECRET`. If `RESOLVEAI_AUTH_SECRET` is unset, an ephemeral per-process secret is generated at startup (tokens invalidate across server restarts).
- **No Token Revocation / Refresh List:** Signed Bearer tokens remain valid until `exp` (`RESOLVEAI_TOKEN_TTL_SECONDS`, default 8h) or until the user is deactivated/deleted in SQLite (`users.is_active = False`).
- **Demo Seed Passwords:** Default local demo accounts (`requester01@gmail.com`, `requester02@gmail.com`, `developer01@gmail.com`, `manager01@gmail.com`, `admin01@gmail.com`) use configurable env defaults (`RESOLVEAI_DEMO_*_PASSWORD`) intended strictly for local development—rotate or disable them in shared environments.
- **Browser Token Storage:** The React UI stores the Bearer token in `sessionStorage` rather than an `HttpOnly` cookie, making it accessible to any same-origin script if an XSS vulnerability were introduced.

## 2. Sandbox & Subprocess Isolation
- **Python Process Sandbox (Not OS Container):** `reproduce_issue` and `run_isolated_tests` / `apply_patch_to_working_copy` clone `sample_app/` into temporary directories, enforce `_safe_sample_path` and `_safe_sandbox_resource_path` boundaries, block pytest CLI flag injection, and strip sensitive env vars (`GEMINI_API_KEY`, `RESOLVEAI_AUTH_SECRET`), but still execute Python subprocesses on the host OS without cgroups/seccomp/Docker isolation.
- **Unmodified Original `sample_app/`:** Approved patches apply only to `.resolveai_tmp/working_copies/<request_id>/sample_app`; original `sample_app/` is never modified.

## 3. CORS & Transport
- **Explicit Origins Only:** CORS is restricted via `RESOLVEAI_CORS_ORIGINS` (default `http://localhost:5173,http://127.0.0.1:5173`). Local development runs over HTTP; production deployments require TLS termination (HTTPS) in front of Uvicorn.

## 4. LLM & Knowledge Retrieval
- **Live Gemini Dependency:** Real AI reasoning requires `GEMINI_API_KEY` and an available Gemini model (`GEMINI_MODEL`, e.g., `gemini-3.6-flash` or `gemini-3.1-flash-lite`). Offline tests use `RESOLVEAI_TEST_MODE=1` (or `PYTEST_CURRENT_TEST`), which is disabled in normal server execution so `app.state.llm_override` cannot bypass Gemini in production.
- **Lexical Knowledge Ranking:** Knowledge retrieval ranks records by term overlap and freshness TTL rather than vector embeddings.
