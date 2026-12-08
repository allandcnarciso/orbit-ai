"""Unit tests for CLI exit codes and error types (ADR-022 §10)."""

from __future__ import annotations

import pytest

from orbit.cli.errors import ApiError, CliError, ExitCode, exit_code_for


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("provider_unavailable", ExitCode.PROVIDER),
        ("provider_timeout", ExitCode.PROVIDER),
        ("conversation_not_found", ExitCode.NOT_FOUND),
        ("validation_error", ExitCode.VALIDATION),
        ("server_shutting_down", ExitCode.BACKEND),
        ("backend_unreachable", ExitCode.BACKEND),
        ("internal_error", ExitCode.INTERNAL),
        ("unknown_code", ExitCode.INTERNAL),
        (None, ExitCode.INTERNAL),
    ],
)
def test_exit_code_for_api_codes(code: str | None, expected: ExitCode) -> None:
    assert exit_code_for(code) is expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (404, ExitCode.NOT_FOUND),
        (409, ExitCode.VALIDATION),
        (422, ExitCode.VALIDATION),
        (503, ExitCode.BACKEND),
        (500, ExitCode.INTERNAL),
        (418, ExitCode.INTERNAL),
    ],
)
def test_exit_code_falls_back_to_status(status: int, expected: ExitCode) -> None:
    assert exit_code_for(None, status=status) is expected


def test_api_error_preserves_envelope_fields() -> None:
    error = ApiError(
        status=503,
        code="server_shutting_down",
        message="Server is shutting down",
        request_id="req-123",
        retryable=True,
    )
    assert error.exit_code is ExitCode.BACKEND
    assert error.code == "server_shutting_down"
    assert error.request_id == "req-123"
    assert error.retryable is True
    assert isinstance(error, CliError)


def test_cli_error_defaults_to_internal() -> None:
    error = CliError("boom")
    assert error.exit_code is ExitCode.INTERNAL
    assert error.code is None
