"""``orbit providers``: list providers and test connectivity."""

from __future__ import annotations

from typing import Any

import typer

from orbit.cli.commands import context_from, emit_error
from orbit.cli.context import CliContext
from orbit.cli.errors import ApiError, ExitCode


def run_providers(context: CliContext) -> int:
    """List the providers exposed by the backend."""

    try:
        items = context.client().providers()
    except ApiError as exc:
        return emit_error(context, exc)
    if context.output.json_output:
        context.output.result(items)
        return int(ExitCode.OK)
    translator = context.translator
    rows = [
        [
            str(item.get("id", "")),
            str(item.get("name", "")),
            _yes_no(context, bool(item.get("configured"))),
            _yes_no(context, bool((item.get("capabilities") or {}).get("streaming"))),
            _yes_no(context, bool((item.get("capabilities") or {}).get("tools"))),
            _yes_no(context, bool((item.get("capabilities") or {}).get("vision"))),
            _yes_no(context, bool((item.get("capabilities") or {}).get("json_mode"))),
        ]
        for item in items
    ]
    context.output.table(
        [
            translator.t("table.provider"),
            translator.t("table.name"),
            translator.t("table.configured"),
            translator.t("table.streaming"),
            translator.t("table.tools"),
            translator.t("table.vision"),
            translator.t("table.json"),
        ],
        rows,
    )
    return int(ExitCode.OK)


def run_provider_test(context: CliContext, provider_id: str) -> int:
    """Run the backend connectivity probe for one provider."""

    try:
        payload: dict[str, Any] = context.client().test_provider(provider_id)
    except ApiError as exc:
        return emit_error(context, exc)
    ok = bool(payload.get("ok"))
    if context.output.json_output:
        context.output.result(payload)
    else:
        translator = context.translator
        latency = payload.get("latency_ms") or 0
        if ok:
            context.output.human(
                translator.t(
                    "messages.provider_ok",
                    provider=provider_id,
                    latency=f"{float(latency):.0f}",
                )
            )
        else:
            context.output.error(
                translator.t(
                    "messages.provider_failed",
                    provider=provider_id,
                    detail=str(payload.get("detail") or ""),
                ),
                code="provider_unavailable",
            )
    return int(ExitCode.OK) if ok else int(ExitCode.PROVIDER)


def providers_root(ctx: typer.Context) -> None:
    """List configured providers (default action)."""

    raise typer.Exit(code=run_providers(context_from(ctx)))


def providers_test(ctx: typer.Context, provider_id: str = typer.Argument(...)) -> None:
    """Test connectivity for PROVIDER_ID."""

    raise typer.Exit(code=run_provider_test(context_from(ctx), provider_id))


def _yes_no(context: CliContext, value: bool) -> str:
    return "yes" if value else "no"
