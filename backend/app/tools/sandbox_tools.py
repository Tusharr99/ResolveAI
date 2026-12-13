"""Restricted sandbox investigation, reproduction, patching, and pytest execution tools."""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_config
from backend.app.database import next_prefixed_id, utc_now_iso
from backend.app.errors import ToolSandboxError
from backend.app.models import PatchProposal, TestRun
from backend.app.services.audit import log_audit
from backend.app.services.knowledge import retrieve_knowledge_records


ALLOWED_REPRO_MODULES = {
    "sample_app.services.dashboard": {"get_collection_metrics"},
    "sample_app.services.dialer": {"can_place_outbound_call", "load_dialer_policy"},
    "sample_app.services.settlement": {"compute_settlement_payoff"},
}

ALLOWED_REPRO_KWARGS = {
    ("sample_app.services.dashboard", "get_collection_metrics"): {"db_path"},
    ("sample_app.services.dialer", "can_place_outbound_call"): {
        "current_local_dt",
        "daily_attempts_today",
        "policy_path",
    },
    ("sample_app.services.dialer", "load_dialer_policy"): {"policy_path"},
    ("sample_app.services.settlement", "compute_settlement_payoff"): {
        "principal_due",
        "accrued_fee",
        "hardship_discount_pct",
    },
}

_SAFE_SUBPROCESS_ENV_KEYS = ("PATH", "SYSTEMROOT", "COMSPEC", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")


class SandboxToolKit:
    """Actual tool functions scoped to ResolveAI DB and isolated clones of sample_app."""

    def __init__(
        self,
        session: Session,
        *,
        sample_app_dir: Path | None = None,
        actor_user_id: str | None = None,
        actor_role: str = "system",
        actor_name: str = "ResolveAI",
    ):
        cfg = get_config()
        self.session = session
        self.sample_app_dir = (sample_app_dir or cfg.sample_app_dir).resolve()
        self.tmp_root = cfg.repo_root / ".resolveai_tmp" / "sandboxes"
        self.working_copies_root = cfg.repo_root / ".resolveai_tmp" / "working_copies"
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        self.working_copies_root.mkdir(parents=True, exist_ok=True)
        self.actor_user_id = actor_user_id
        self.actor_role = actor_role
        self.actor_name = actor_name

    def _audit_tool(self, request_id: str | None, tool_name: str, args: dict[str, Any], preview: Any) -> None:
        log_audit(
            self.session,
            request_id=request_id,
            actor_user_id=self.actor_user_id,
            actor_role=self.actor_role,
            actor_name=self.actor_name,
            event_type="tool_execution",
            action=f"tool:{tool_name}",
            details={"args": args, "result_preview": str(preview)[:500]},
        )

    def _safe_sample_path(self, rel_path: str) -> Path:
        cleaned = rel_path.strip().lstrip("/\\")
        if cleaned.startswith("sample_app/") or cleaned.startswith("sample_app\\"):
            cleaned = cleaned[len("sample_app/"):]
        candidate = (self.sample_app_dir / cleaned).resolve()
        if not candidate.is_relative_to(self.sample_app_dir):
            raise ToolSandboxError(f"Path traversal outside sample_app blocked: {rel_path}")
        return candidate

    def _safe_sandbox_resource_path(self, raw_path: str, sandbox_app: Path) -> Path:
        """Validate a db_path/policy_path via _safe_sample_path or working-copy boundaries and map into sandbox."""
        raw = str(raw_path).strip()
        if not raw:
            raise ToolSandboxError("Empty file/database path is not permitted.")
        p = Path(raw)
        if not p.is_absolute():
            safe_orig = self._safe_sample_path(raw)
            rel = safe_orig.relative_to(self.sample_app_dir)
            mapped = (sandbox_app / rel).resolve()
            if not mapped.is_relative_to(sandbox_app.resolve()):
                raise ToolSandboxError(f"Resolved path escapes sandbox: {raw_path}")
            return mapped

        resolved = p.resolve()
        if resolved.is_relative_to(self.sample_app_dir):
            rel = resolved.relative_to(self.sample_app_dir)
            return (sandbox_app / rel).resolve()
        if resolved.is_relative_to(self.working_copies_root.resolve()) or resolved.is_relative_to(sandbox_app.resolve()):
            return resolved
        raise ToolSandboxError(f"Access outside sample_app and working copies blocked: {raw_path}")

    def _safe_test_target(self, test_target: str) -> str:
        cleaned = test_target.strip().lstrip("/\\")
        if cleaned.startswith("-"):
            raise ToolSandboxError(f"Invalid pytest option in test_target: {test_target}")
        if cleaned.startswith("sample_app/"):
            cleaned = cleaned[len("sample_app/"):]
        if not cleaned:
            cleaned = "tests"
        resolved = self._safe_sample_path(cleaned)
        tests_root = (self.sample_app_dir / "tests").resolve()
        if not resolved.is_relative_to(tests_root) or not resolved.exists():
            raise ToolSandboxError(f"test_target must reside within sample_app/tests: {test_target}")
        return str(resolved.relative_to(self.sample_app_dir)).replace("\\", "/")

    def _subprocess_env(self) -> dict[str, str]:
        return {k: os.environ[k] for k in _SAFE_SUBPROCESS_ENV_KEYS if k in os.environ}

    def list_sample_files(self, request_id: str | None = None) -> dict[str, Any]:
        files: list[str] = []
        for path in sorted(self.sample_app_dir.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files.append(str(path.relative_to(self.sample_app_dir)).replace("\\", "/"))
        res = {"files": files}
        self._audit_tool(request_id, "list_sample_files", {}, res)
        return res

    def search_codebase(
        self,
        query: str,
        file_glob: str = "*.py",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        pattern = query.strip()
        if not pattern:
            return {"matches": [], "total_matches": 0}
        glob_val = (file_glob or "*").strip()
        if "/" in glob_val or "\\" in glob_val or ".." in glob_val:
            raise ToolSandboxError(f"Invalid file_glob pattern: {file_glob}")
        allowed_suffixes = {".py", ".json", ".log", ".md", ".txt", ".sql"}
        matches: list[dict[str, Any]] = []
        for path in sorted(self.sample_app_dir.rglob(glob_val)):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix.lower() not in allowed_suffixes:
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            rel = str(path.relative_to(self.sample_app_dir)).replace("\\", "/")
            for idx, line in enumerate(lines, start=1):
                if pattern.lower() in line.lower():
                    matches.append({"file": rel, "line": idx, "text": line.strip()})
                    if len(matches) >= 50:
                        res = {"matches": matches, "total_matches": len(matches), "truncated": True}
                        self._audit_tool(request_id, "search_codebase", {"query": query, "file_glob": file_glob}, res)
                        return res
        res = {"matches": matches, "total_matches": len(matches), "truncated": False}
        self._audit_tool(request_id, "search_codebase", {"query": query, "file_glob": file_glob}, res)
        return res

    def read_file_lines(
        self,
        file_path: str,
        start_line: int = 1,
        end_line: int = 150,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        target = self._safe_sample_path(file_path)
        if not target.exists() or not target.is_file():
            raise ToolSandboxError(f"File not found in sample_app: {file_path}")
        all_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, int(start_line))
        end = min(len(all_lines), max(start, int(end_line)))
        numbered = [f"{i}: {all_lines[i - 1]}" for i in range(start, end + 1)]
        res = {
            "file": str(target.relative_to(self.sample_app_dir)).replace("\\", "/"),
            "start_line": start,
            "end_line": end,
            "total_lines": len(all_lines),
            "content": "\n".join(numbered),
        }
        self._audit_tool(request_id, "read_file_lines", {"file_path": file_path, "start_line": start, "end_line": end}, res["file"])
        return res

    def query_app_logs(
        self,
        query: str = "",
        level: str | None = None,
        limit: int = 25,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        log_file = self.sample_app_dir / "logs" / "app.log"
        if not log_file.exists():
            return {"entries": [], "count": 0}
        entries: list[dict[str, Any]] = []
        q_lower = query.strip().lower()
        lvl_upper = level.strip().upper() if level else None
        for raw in log_file.read_text(encoding="utf-8", errors="replace").splitlines():
            if not raw.strip():
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                entry = {"raw": raw}
            if lvl_upper and str(entry.get("level", "")).upper() != lvl_upper:
                continue
            if q_lower and q_lower not in json.dumps(entry).lower():
                continue
            entries.append(entry)
        sliced = entries[-limit:]
        res = {"entries": sliced, "count": len(sliced)}
        self._audit_tool(request_id, "query_app_logs", {"query": query, "level": level}, f"{len(sliced)} entries")
        return res

    def query_sample_db(self, sql_query: str, request_id: str | None = None) -> dict[str, Any]:
        cleaned = sql_query.strip()
        first_word = cleaned.split()[0].upper() if cleaned else ""
        if first_word not in {"SELECT", "PRAGMA", "WITH", "EXPLAIN"}:
            raise ToolSandboxError("Only read-only SELECT/WITH/PRAGMA queries are permitted against sample DB.")
        if ";" in cleaned.rstrip(";"):
            raise ToolSandboxError("Multiple SQL statements are not permitted.")
        lower_sql = cleaned.lower()
        if "load_extension" in lower_sql or "attach " in lower_sql:
            raise ToolSandboxError("Disallowed SQLite operation in read-only query.")
        db_file = self._safe_sample_path("data/collections.db")
        if not db_file.exists():
            raise ToolSandboxError("Sample database collections.db does not exist.")

        uri = f"file:{db_file.as_posix()}?mode=ro"
        ro_conn = sqlite3.connect(uri, uri=True)
        ro_conn.row_factory = sqlite3.Row
        try:
            rows = ro_conn.execute(cleaned).fetchmany(100)
            res = {"rows": [dict(r) for r in rows], "row_count": len(rows)}
            self._audit_tool(request_id, "query_sample_db", {"sql_query": cleaned}, res)
            return res
        except sqlite3.Error as exc:
            raise ToolSandboxError(f"Sample DB query failed: {exc}") from exc
        finally:
            ro_conn.close()

    def get_app_config(self, config_file: str = "config/dialer_policy.json", request_id: str | None = None) -> dict[str, Any]:
        target = self._safe_sample_path(config_file)
        if not target.exists():
            raise ToolSandboxError(f"Config file not found: {config_file}")
        raw = target.read_text(encoding="utf-8")
        try:
            parsed: Any = json.loads(raw)
        except json.JSONDecodeError:
            parsed = raw
        res = {"file": str(target.relative_to(self.sample_app_dir)).replace("\\", "/"), "config": parsed}
        self._audit_tool(request_id, "get_app_config", {"config_file": config_file}, res)
        return res

    def retrieve_knowledge(self, query: str, limit: int = 5, request_id: str | None = None) -> dict[str, Any]:
        items = retrieve_knowledge_records(self.session, query=query, include_stale=True, limit=limit)
        res = {"knowledge_records": items, "count": len(items)}
        self._audit_tool(request_id, "retrieve_knowledge", {"query": query}, [i["id"] for i in items])
        return res

    def reproduce_issue(
        self,
        *,
        module_path: str,
        callable_name: str,
        kwargs: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute a whitelisted sample_app function inside a cloned sandbox directory to reproduce an issue."""
        if module_path not in ALLOWED_REPRO_MODULES or callable_name not in ALLOWED_REPRO_MODULES[module_path]:
            raise ToolSandboxError(
                f"Reproduction target '{module_path}.{callable_name}' is not in the allowed sandbox whitelist."
            )

        raw_kwargs = dict(kwargs or {})
        allowed_keys = ALLOWED_REPRO_KWARGS.get((module_path, callable_name), set())
        unexpected_keys = set(raw_kwargs.keys()) - allowed_keys
        if unexpected_keys:
            raise ToolSandboxError(
                f"Unexpected kwargs for {module_path}.{callable_name}: {sorted(unexpected_keys)}"
            )

        sandbox_parent = self.tmp_root / f"repro_{uuid.uuid4().hex[:8]}"
        sandbox_app = sandbox_parent / "sample_app"
        shutil.copytree(
            self.sample_app_dir,
            sandbox_app,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        try:
            args_payload = dict(raw_kwargs)
            if "db_path" in args_payload and args_payload["db_path"] is not None:
                safe_db = self._safe_sandbox_resource_path(str(args_payload["db_path"]), sandbox_app)
                args_payload["db_path"] = str(safe_db)
            if "policy_path" in args_payload and args_payload["policy_path"] is not None:
                safe_pol = self._safe_sandbox_resource_path(str(args_payload["policy_path"]), sandbox_app)
                args_payload["policy_path"] = str(safe_pol)

            script = (
                "import importlib, json, datetime, pathlib\n"
                f"mod = importlib.import_module({module_path!r})\n"
                f"fn = getattr(mod, {callable_name!r})\n"
                f"kw = json.loads({json.dumps(args_payload)!r})\n"
                "if 'current_local_dt' in kw and isinstance(kw['current_local_dt'], str):\n"
                "    kw['current_local_dt'] = datetime.datetime.fromisoformat(kw['current_local_dt'])\n"
                "if 'db_path' in kw and isinstance(kw['db_path'], str):\n"
                "    kw['db_path'] = pathlib.Path(kw['db_path'])\n"
                "if 'policy_path' in kw and isinstance(kw['policy_path'], str):\n"
                "    kw['policy_path'] = pathlib.Path(kw['policy_path'])\n"
                "res = fn(**kw)\n"
                "print(json.dumps({'ok': True, 'output': res}))\n"
            )
            proc = subprocess.run(
                [sys.executable, "-c", script],
                cwd=str(sandbox_parent),
                env=self._subprocess_env(),
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode != 0:
                res = {
                    "reproduced": False,
                    "exit_code": proc.returncode,
                    "error": proc.stderr.strip() or proc.stdout.strip(),
                }
            else:
                parsed = json.loads(proc.stdout.strip().splitlines()[-1])
                res = {
                    "reproduced": True,
                    "module": module_path,
                    "callable": callable_name,
                    "kwargs": args_payload,
                    "output": parsed["output"],
                }
            self._audit_tool(
                request_id,
                "reproduce_issue",
                {"module_path": module_path, "callable_name": callable_name, "kwargs": args_payload},
                res,
            )
            return res
        finally:
            shutil.rmtree(sandbox_parent, ignore_errors=True)

    def propose_patch(
        self,
        *,
        request_id: str,
        target_file: str,
        proposed_content: str,
        summary: str,
        attempt_number: int = 1,
    ) -> dict[str, Any]:
        target = self._safe_sample_path(target_file)
        if not target.exists() or not target.is_file():
            raise ToolSandboxError(f"Target file does not exist in sample_app: {target_file}")
        rel_file = str(target.relative_to(self.sample_app_dir)).replace("\\", "/")
        if rel_file.startswith("tests/"):
            raise ToolSandboxError("Automated patch proposals cannot modify test files directly.")

        original_content = target.read_text(encoding="utf-8")
        unified_diff = "".join(
            difflib.unified_diff(
                original_content.splitlines(keepends=True),
                proposed_content.splitlines(keepends=True),
                fromfile=f"a/{rel_file}",
                tofile=f"b/{rel_file}",
            )
        )
        patch_id = next_prefixed_id(self.session, PatchProposal, "PATCH")
        patch = PatchProposal(
            id=patch_id,
            request_id=request_id,
            attempt_number=attempt_number,
            target_file=rel_file,
            summary=summary,
            original_content=original_content,
            proposed_content=proposed_content,
            unified_diff=unified_diff,
            status="proposed",
            created_at=utc_now_iso(),
        )
        self.session.add(patch)
        self.session.flush()
        self._audit_tool(request_id, "propose_patch", {"target_file": rel_file, "attempt": attempt_number}, patch_id)
        return {
            "patch_id": patch_id,
            "target_file": rel_file,
            "attempt_number": attempt_number,
            "summary": summary,
            "unified_diff": unified_diff,
            "status": "proposed",
        }

    def run_isolated_tests(
        self,
        *,
        request_id: str,
        test_target: str = "tests",
        patch_id: str | None = None,
    ) -> dict[str, Any]:
        run_id = next_prefixed_id(self.session, TestRun, "TEST")
        sandbox_parent = self.tmp_root / f"{run_id}_{uuid.uuid4().hex[:6]}"
        sandbox_app = sandbox_parent / "sample_app"
        shutil.copytree(
            self.sample_app_dir,
            sandbox_app,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        try:
            patch_obj: PatchProposal | None = None
            if patch_id:
                patch_obj = self.session.execute(
                    select(PatchProposal).where(PatchProposal.id == patch_id)
                ).scalar_one_or_none()
                if not patch_obj:
                    raise ToolSandboxError(f"Unknown patch_id: {patch_id}")
                patch_target = (sandbox_app / patch_obj.target_file).resolve()
                if not patch_target.is_relative_to(sandbox_app.resolve()):
                    raise ToolSandboxError("Invalid patch target path.")
                patch_target.write_text(patch_obj.proposed_content, encoding="utf-8")
                patch_obj.status = "testing"

            cleaned_test = self._safe_test_target(test_target)

            cmd = [sys.executable, "-m", "pytest", f"sample_app/{cleaned_test}", "-v"]
            t0 = time.perf_counter()
            proc = subprocess.run(
                cmd,
                cwd=str(sandbox_parent),
                env=self._subprocess_env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            duration_ms = int((time.perf_counter() - t0) * 1000)

            passed = proc.returncode == 0
            passed_cnt, failed_cnt = _parse_pytest_counts(proc.stdout + "\n" + proc.stderr)
            total_cnt = passed_cnt + failed_cnt

            run = TestRun(
                id=run_id,
                request_id=request_id,
                patch_id=patch_id,
                workspace_path=str(sandbox_parent),
                command=" ".join(cmd),
                passed=passed,
                total_tests=total_cnt,
                passed_tests=passed_cnt,
                failed_tests=failed_cnt,
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                duration_ms=duration_ms,
                created_at=utc_now_iso(),
            )
            self.session.add(run)
            if patch_obj is not None:
                patch_obj.status = "tests_passed" if passed else "tests_failed"
            self.session.flush()

            res = {
                "test_run_id": run_id,
                "patch_id": patch_id,
                "passed": passed,
                "total_tests": total_cnt,
                "passed_tests": passed_cnt,
                "failed_tests": failed_cnt,
                "exit_code": proc.returncode,
                "duration_ms": duration_ms,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
            self._audit_tool(
                request_id,
                "run_isolated_tests",
                {"test_target": cleaned_test, "patch_id": patch_id},
                {"passed": passed, "passed_tests": passed_cnt, "failed_tests": failed_cnt},
            )
            return res
        finally:
            shutil.rmtree(sandbox_parent, ignore_errors=True)

    def apply_patch_to_working_copy(
        self,
        *,
        patch_id: str,
        reviewer_name: str,
        test_target: str | None = None,
        working_copy_root: Path | None = None,
    ) -> dict[str, Any]:
        """Apply an approved patch ONLY to a persistent isolated working copy, leaving original sample_app untouched."""
        patch = self.session.execute(
            select(PatchProposal).where(PatchProposal.id == patch_id)
        ).scalar_one_or_none()
        if not patch:
            raise ToolSandboxError(f"Patch '{patch_id}' not found.")

        if test_target is None:
            prior_run = (
                self.session.execute(
                    select(TestRun)
                    .where(TestRun.patch_id == patch.id)
                    .order_by(TestRun.created_at.desc())
                )
                .scalars()
                .first()
            )
            inferred = "tests"
            if prior_run:
                for token in prior_run.command.split():
                    if token.startswith("sample_app/"):
                        inferred = token[len("sample_app/"):]
                        break
            test_target = inferred

        if not re.fullmatch(r"[A-Za-z0-9_-]+", patch.request_id):
            raise ToolSandboxError(f"Invalid request_id for working copy path: {patch.request_id}")

        wc_parent = (working_copy_root or (self.working_copies_root / patch.request_id)).resolve()
        if working_copy_root is None and not wc_parent.is_relative_to(self.working_copies_root.resolve()):
            raise ToolSandboxError("Working copy path escapes working_copies_root.")
        wc_app = wc_parent / "sample_app"
        if wc_parent.exists():
            shutil.rmtree(wc_parent, ignore_errors=True)
        shutil.copytree(
            self.sample_app_dir,
            wc_app,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
            dirs_exist_ok=True,
        )

        wc_target = (wc_app / patch.target_file).resolve()
        if not wc_target.is_relative_to(wc_app.resolve()):
            raise ToolSandboxError("Invalid patch target path inside working copy.")
        wc_target.write_text(patch.proposed_content, encoding="utf-8")

        cleaned_test = self._safe_test_target(test_target)

        cmd = [sys.executable, "-m", "pytest", f"sample_app/{cleaned_test}", "-v"]
        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            cwd=str(wc_parent),
            env=self._subprocess_env(),
            capture_output=True,
            text=True,
            timeout=30,
        )
        duration_ms = int((time.perf_counter() - t0) * 1000)
        passed = proc.returncode == 0
        passed_cnt, failed_cnt = _parse_pytest_counts(proc.stdout + "\n" + proc.stderr)

        run_id = next_prefixed_id(self.session, TestRun, "TEST")
        self.session.add(
            TestRun(
                id=run_id,
                request_id=patch.request_id,
                patch_id=patch.id,
                workspace_path=str(wc_parent),
                command=" ".join(cmd),
                passed=passed,
                total_tests=passed_cnt + failed_cnt,
                passed_tests=passed_cnt,
                failed_tests=failed_cnt,
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                duration_ms=duration_ms,
                created_at=utc_now_iso(),
            )
        )

        patch.status = "applied" if passed else "tests_failed"
        patch.working_copy_path = str(wc_app)
        self.session.flush()

        self._audit_tool(
            patch.request_id,
            "apply_patch_to_working_copy",
            {
                "patch_id": patch_id,
                "target_file": patch.target_file,
                "approved_by": reviewer_name,
                "working_copy_path": str(wc_app),
                "post_apply_passed": passed,
            },
            "applied" if passed else "post_apply_tests_failed",
        )
        return {
            "patch_id": patch_id,
            "target_file": patch.target_file,
            "working_copy_path": str(wc_app),
            "status": patch.status,
            "test_run_id": run_id,
            "passed": passed,
            "passed_tests": passed_cnt,
            "failed_tests": failed_cnt,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }

    def apply_approved_patch(self, *, patch_id: str, reviewer_name: str) -> dict[str, Any]:
        """Backward-compatible wrapper applying approved patch strictly to isolated working copy."""
        return self.apply_patch_to_working_copy(patch_id=patch_id, reviewer_name=reviewer_name)

    # Step 6 tool-name aliases for explicit interoperability
    def list_project_files(self, request_id: str | None = None) -> dict[str, Any]:
        return self.list_sample_files(request_id=request_id)

    def read_source_file(
        self, file_path: str, start_line: int = 1, end_line: int = 150, request_id: str | None = None
    ) -> dict[str, Any]:
        return self.read_file_lines(file_path=file_path, start_line=start_line, end_line=end_line, request_id=request_id)

    def search_project_code(self, query: str, file_glob: str = "*.py", request_id: str | None = None) -> dict[str, Any]:
        return self.search_codebase(query=query, file_glob=file_glob, request_id=request_id)

    def read_application_logs(
        self, query: str = "", level: str | None = None, limit: int = 25, request_id: str | None = None
    ) -> dict[str, Any]:
        return self.query_app_logs(query=query, level=level, limit=limit, request_id=request_id)

    def query_sample_database(self, sql_query: str, request_id: str | None = None) -> dict[str, Any]:
        return self.query_sample_db(sql_query=sql_query, request_id=request_id)

    def run_project_tests(
        self, *, request_id: str, test_target: str = "tests", patch_id: str | None = None
    ) -> dict[str, Any]:
        return self.run_isolated_tests(request_id=request_id, test_target=test_target, patch_id=patch_id)

    def create_patch_proposal(
        self, *, request_id: str, target_file: str, proposed_content: str, summary: str, attempt_number: int = 1
    ) -> dict[str, Any]:
        return self.propose_patch(
            request_id=request_id,
            target_file=target_file,
            proposed_content=proposed_content,
            summary=summary,
            attempt_number=attempt_number,
        )


def _parse_pytest_counts(output: str) -> tuple[int, int]:
    passed_m = re.search(r"(\d+)\s+passed", output)
    failed_m = re.search(r"(\d+)\s+failed", output)
    error_m = re.search(r"(\d+)\s+error", output)
    passed = int(passed_m.group(1)) if passed_m else 0
    failed = (int(failed_m.group(1)) if failed_m else 0) + (int(error_m.group(1)) if error_m else 0)
    return passed, failed
