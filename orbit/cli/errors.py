"""CLI exit codes and the error types that map backend failures onto them."""

from __future__ import annotations

from enum import IntEnum
from typing import Final


#: Exit codes defined by ADR-022.
class ExitCode(IntEnum):
    OK = 0
    INTERNAL = 1
    USAGE = 2
    BACKEND = 3
    PROVIDER = 4
    NOT_FOUND = 5
    VALIDATION = 6
    INTERRUPTED = 130


#: Stable API error codes mapped onto CLI exit codes.
_API_CODE_EXIT: Final[dict[str, ExitCode]] = {
    "provider_unavailable": ExitCode.PROVIDER,
    "provider_timeout": ExitCode.PROVIDER,
    "provider_rate_limited": ExitCode.PROVIDER,
    "provider_auth_error": ExitCode.PROVIDER,
    "provider_invalid_response": ExitCode.PROVIDER,
    "conversation_not_found": ExitCode.NOT_FOUND,
    "model_not_found": ExitCode.NOT_FOUND,
    "not_found": ExitCode.NOT_FOUND,
    "validation_error": ExitCode.VALIDATION,
    "invalid_selection": ExitCode.VALIDATION,
    "invalid_status_transition": ExitCode.VALIDATION,
    "context_too_large": ExitCode.VALIDATION,
    "idempotency_conflict": ExitCode.VALIDATION,
    "server_shutting_down": ExitCode.BACKEND,
    "backend_unreachable": ExitCode.BACKEND,
    "internal_error": ExitCode.INTERNAL,
}


def exit_code_for(code: str | None, *, status: int | None = None) -> ExitCode:
    """Return the CLI exit code for an API error code (HTTP status as fallback)."""

    if code is not None:
        mapped = _API_CODE_EXIT.get(code)
        if mapped is not None:
            return mapped
    if status is not None:
        if status == 404:
            return ExitCode.NOT_FOUND
        if status in {400, 409, 422}:
            return ExitCode.VALIDATION
        if status == 503:
            return ExitCode.BACKEND
        if status >= 500:
            return ExitCode.INTERNAL
    return ExitCode.INTERNAL


class CliError(Exception):
    """Base class for errors that terminate a command with a specific exit code."""

    def __init__(
        self,
        message: str,
        *,
        exit_code: ExitCode = ExitCode.INTERNAL,
        code: str | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code
        self.code = code
        self.request_id = request_id


class ApiError(CliError):
    """A non-2xx response from the backend, preserving the API error envelope."""

    def __init__(
        self,
        *,
        status: int,
        code: str | None,
        message: str,
        request_id: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(
            message,
            exit_code=exit_code_for(code, status=status),
            code=code,
            request_id=request_id,
        )
        self.status = status
        self.retryable = retryable
