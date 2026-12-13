"""Gemini API integration via environment variables with explicit failure reporting."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Protocol, Type

from google import genai
from google.genai import types
from pydantic import BaseModel

from backend.app.config import get_config
from backend.app.errors import LLMUnavailableError


def _extract_retry_delay_seconds(exc: Exception) -> float | None:
    """Extract server-provided retry delay from HTTP headers or exception message."""
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None) if resp is not None else None
    if headers and hasattr(headers, "get"):
        ra = headers.get("retry-after") or headers.get("Retry-After")
        if ra is not None:
            try:
                return max(0.5, float(ra))
            except (TypeError, ValueError):
                pass
    text = str(exc)
    for pattern in (
        r"retry\s+in\s+(\d+(?:\.\d+)?)\s*s",
        r"retryDelay['\"]?\s*:\s*['\"]?(\d+(?:\.\d+)?)\s*s",
        r"retry-after['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)",
    ):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return max(0.5, float(match.group(1)))
    return None


def _is_retryable_gemini_error(exc: Exception) -> bool:
    """Return True only for transient rate-limit / 429 / 503 overload errors."""
    text = str(exc).upper()
    if any(auth_tok in text for auth_tok in ("INVALID_API_KEY", "API_KEY_INVALID", "PERMISSION_DENIED", "401 UNAUTHORIZED", "403 FORBIDDEN")):
        return False
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code in (429, 503):
        return True
    return any(tok in text for tok in ("429", "RESOURCE_EXHAUSTED", "RATE LIMIT", "RATE_LIMIT", "503", "UNAVAILABLE", "TOO MANY REQUESTS"))


def _extract_usage_metadata(response: Any) -> dict[str, int] | None:
    """Extract actual SDK usage_metadata token counts when present; never invent metrics."""
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    fields = (
        "prompt_token_count",
        "candidates_token_count",
        "total_token_count",
        "thoughts_token_count",
        "cached_content_token_count",
    )
    out: dict[str, int] = {}
    for field in fields:
        val = getattr(usage, field, None)
        if isinstance(val, int) and not isinstance(val, bool):
            out[field] = val
    return out or None


class LLMProvider(Protocol):
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_model: Type[BaseModel],
    ) -> dict[str, Any]:
        ...

    def run_tool_loop(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tool_declarations: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_steps: int = 8,
    ) -> dict[str, Any]:
        ...


class GeminiLLMProvider:
    """Google Gemini API provider. Raises explicit LLMUnavailableError if unconfigured or unreachable."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        *,
        max_retries: int = 3,
        base_backoff_seconds: float = 2.0,
        max_backoff_seconds: float = 65.0,
    ):
        cfg = get_config()
        self.api_key = (api_key if api_key is not None else cfg.gemini_api_key).strip()
        self.model_name = (model_name or cfg.gemini_model).strip()
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self._usage_events: list[dict[str, Any]] = []
        if not self.api_key:
            raise LLMUnavailableError(
                "GEMINI_API_KEY environment variable is not set. Configure GEMINI_API_KEY before invoking AI workflows.",
                details={"env_var": "GEMINI_API_KEY", "configured": False},
            )
        try:
            self.client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    timeout=45000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailableError(
                f"Failed to initialize Gemini API client: {exc}",
                details={"model": self.model_name},
            ) from exc

    def _record_usage(self, call_kind: str, response: Any) -> None:
        usage = _extract_usage_metadata(response)
        if usage:
            self._usage_events.append({"model": self.model_name, "call_kind": call_kind, "usage": usage})

    def consume_usage_events(self) -> list[dict[str, Any]]:
        events = list(self._usage_events)
        self._usage_events.clear()
        return events

    def _call_with_backoff(self, operation: Callable[[], Any]) -> Any:
        """Execute a Gemini SDK call with bounded exponential backoff respecting retry-after."""
        for attempt in range(self.max_retries + 1):
            try:
                return operation()
            except Exception as exc:  # noqa: BLE001
                if attempt >= self.max_retries or not _is_retryable_gemini_error(exc):
                    raise
                exp_delay = min(self.max_backoff_seconds, self.base_backoff_seconds * (2**attempt))
                hinted = _extract_retry_delay_seconds(exc)
                delay = min(self.max_backoff_seconds, hinted + 1.0) if hinted is not None else exp_delay
                time.sleep(delay)

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_model: Type[BaseModel],
    ) -> dict[str, Any]:
        try:
            response = self._call_with_backoff(
                lambda: self.client.models.generate_content(
                    model=self.model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.1,
                        response_mime_type="application/json",
                        response_schema=schema_model,
                    ),
                )
            )
            self._record_usage("generate_structured", response)
            raw_text = (response.text or "").strip()
            if not raw_text:
                raise LLMUnavailableError("Gemini API returned an empty structured response.")
            return json.loads(raw_text)
        except LLMUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailableError(
                f"Gemini API call failed: {exc}",
                details={"model": self.model_name, "error_type": type(exc).__name__},
            ) from exc

    def run_tool_loop(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tool_declarations: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_steps: int = 8,
    ) -> dict[str, Any]:
        try:
            func_decls = [
                types.FunctionDeclaration(
                    name=decl["name"],
                    description=decl["description"],
                    parameters_json_schema=decl["parameters"],
                )
                for decl in tool_declarations
            ]
            tools = [types.Tool(function_declarations=func_decls)]
            contents: list[types.Content] = [
                types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)])
            ]
            tool_trace: list[dict[str, Any]] = []

            for _ in range(max_steps):
                response = self._call_with_backoff(
                    lambda: self.client.models.generate_content(
                        model=self.model_name,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=0.1,
                            tools=tools,
                        ),
                    )
                )
                self._record_usage("tool_loop_step", response)
                candidate = response.candidates[0] if response.candidates else None
                if not candidate or not candidate.content:
                    break

                contents.append(candidate.content)
                function_calls = [
                    part.function_call
                    for part in (candidate.content.parts or [])
                    if part.function_call is not None
                ]
                if not function_calls:
                    return {"final_text": response.text or "", "tool_trace": tool_trace}

                response_parts: list[types.Part] = []
                for fc in function_calls:
                    fn_name = fc.name or ""
                    fn_args = dict(fc.args or {})
                    try:
                        result = tool_executor(fn_name, fn_args)
                    except Exception as exc:  # noqa: BLE001
                        result = {"error": str(exc)}
                    tool_trace.append({"tool": fn_name, "args": fn_args, "result": result})
                    response_parts.append(
                        types.Part.from_function_response(
                            name=fn_name,
                            response={"result": result},
                        )
                    )
                contents.append(types.Content(role="user", parts=response_parts))

            final_resp = self._call_with_backoff(
                lambda: self.client.models.generate_content(
                    model=self.model_name,
                    contents=contents
                    + [
                        types.Content(
                            role="user",
                            parts=[
                                types.Part.from_text(
                                    text="Provide your final evidence-based summary based strictly on the tool outputs."
                                )
                            ],
                        )
                    ],
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.1,
                    ),
                )
            )
            self._record_usage("tool_loop_summary", final_resp)
            return {"final_text": final_resp.text or "", "tool_trace": tool_trace}
        except LLMUnavailableError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailableError(
                f"Gemini API tool loop failed: {exc}",
                details={"model": self.model_name, "error_type": type(exc).__name__},
            ) from exc


def get_llm_provider() -> GeminiLLMProvider:
    return GeminiLLMProvider()
