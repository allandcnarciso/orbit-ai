"""``orbit status``: backend health and system information."""

from __future__ import annotations

from typing import Any

import typer

from orbit.cli.commands import context_from, emit_error
from orbit.cli.context import CliContext
from orbit.cli.errors import ApiError, ExitCode


def collect(context: CliContext) -> dict[str, Any]:
    """Fetch health and identity from the running backend."""

    api = context.client()
    return {"health": api.health(), "system": api.system_info()}


def run_status(context: CliContext) -> int:
    """Render health and identity; return the CLI exit code."""

    try:
        payload = collect(context)
    except ApiError as exc:
        return emit_error(context, exc)
    if context.output.json_output:
        context.output.result(payload)
    else:
        health: dict[str, Any] = payload["health"]
        info: dict[str, Any] = payload["system"]
        checks = health.get("checks") or {}
        translator = context.translator
        rows = [
            [
                translator.t("status.health"),
                str(health.get("status", "")),
                str(checks.get("database", "")),
            ],
            [
                translator.t("status.identity"),
                str(info.get("name", "")),
                str(info.get("version", "")),
            ],
            [
                translator.t("status.api_version"),
                str(info.get("api_version", "")),
                str(info.get("environment", "")),
            ],
            [
                "Python",
                str(info.get("python", "")),
                f"{info.get('platform', '')} {info.get('architecture', '')}".strip(),
            ],
        ]
        context.output.table(
            [
                translator.t("table.check"),
                translator.t("table.result"),
                translator.t("table.detail"),
            ],
            rows,
        )
    return int(ExitCode.OK) if payload["health"].get("status") == "ok" else int(ExitCode.INTERNAL)


def status_command(ctx: typer.Context) -> None:
    """Show backend health and system information."""

    raise typer.Exit(code=run_status(context_from(ctx)))
