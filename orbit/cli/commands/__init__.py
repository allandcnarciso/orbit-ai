"""Read-only CLI commands (M4-CLI.2).

Each command has a plain function taking a :class:`CliContext` and returning an
exit code, plus a thin Typer wrapper. The split keeps commands testable with an
injected transport and no live backend.
"""

from __future__ import annotations

from typing import Final

import typer

from orbit.cli.context import CliContext
from orbit.cli.errors import ApiError, ExitCode

_ERROR_KEYS: Final[dict[str, str]] = {
    "backend_unreachable": "errors.backend_unreachable",
    "provider_unavailable": "errors.provider_unavailable",
    "provider_timeout": "errors.provider_unavailable",
    "conversation_not_found": "errors.not_found",
    "model_not_found": "errors.not_found",
    "validation_error": "errors.validation",
    "server_shutting_down": "errors.backend_unreachable",
}


def context_from(ctx: typer.Context) -> CliContext:
    """Return the :class:`CliContext` built by the root callback."""

    obj = ctx.obj
    if not isinstance(obj, CliContext):  # pragma: no cover - guarded by callback
        raise typer.Exit(code=int(ExitCode.INTERNAL))
    return obj


def message_for(context: CliContext, exc: ApiError) -> str:
    """Localise known API error codes, falling back to the backend message."""

    key = _ERROR_KEYS.get(exc.code or "")
    if key is None:
        return exc.message
    return context.translator.t(key, url=context.base_url)


def emit_error(context: CliContext, exc: ApiError) -> int:
    """Render an API error and return its CLI exit code."""

    context.output.error(
        message_for(context, exc),
        code=exc.code,
        request_id=exc.request_id,
    )
    return int(exc.exit_code)
