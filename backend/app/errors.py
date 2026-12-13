"""Structured domain exceptions and FastAPI error handlers."""

from __future__ import annotations

from typing import Any
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppError(Exception):
    """Base structured application error."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


class AuthenticationError(AppError):
    def __init__(self, message: str = "Authentication credentials are missing or invalid."):
        super().__init__(status_code=401, code="UNAUTHORIZED", message=message)


class AuthorizationError(AppError):
    def __init__(self, message: str = "You do not have permission to perform this action.", details: dict[str, Any] | None = None):
        super().__init__(status_code=403, code="FORBIDDEN", message=message, details=details)


class NotFoundError(AppError):
    def __init__(self, resource: str, identifier: str):
        super().__init__(
            status_code=404,
            code="NOT_FOUND",
            message=f"{resource} '{identifier}' was not found.",
            details={"resource": resource, "id": identifier},
        )


class ConflictStateError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(status_code=409, code="STATE_CONFLICT", message=message, details=details)


class ValidationDomainError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(status_code=422, code="DOMAIN_VALIDATION_ERROR", message=message, details=details)


class ToolSandboxError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(status_code=400, code="TOOL_SANDBOX_ERROR", message=message, details=details)


class LLMUnavailableError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None):
        super().__init__(status_code=503, code="GEMINI_API_UNAVAILABLE", message=message, details=details)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": f"HTTP_{exc.status_code}",
                    "message": str(exc.detail),
                    "details": {},
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        safe_errors = jsonable_encoder(exc.errors(), custom_encoder={Exception: str})
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "REQUEST_VALIDATION_ERROR",
                    "message": "Invalid request payload or parameters.",
                    "details": {"errors": safe_errors},
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        from backend.app.config import get_config

        details = {"type": type(exc).__name__, "detail": str(exc)} if get_config().test_mode_enabled else {}
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected internal error occurred.",
                    "details": details,
                }
            },
        )
