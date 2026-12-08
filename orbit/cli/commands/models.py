"""``orbit models``: aggregated catalog and default-model selection."""

from __future__ import annotations

from typing import Any

import typer

from orbit.cli.commands import context_from, emit_error
from orbit.cli.context import CliContext
from orbit.cli.errors import ApiError, ExitCode


def _price(value: float | int | None) -> str:
    if value is None:
        return "-"
    return f"{float(value):g}"


def run_models(context: CliContext) -> int:
    """List the aggregated catalog and mark the current default."""

    api = context.client()
    try:
        payload: dict[str, Any] = api.models()
        default = api.default_model()
    except ApiError as exc:
        return emit_error(context, exc)
    translator = context.translator
    models: list[dict[str, Any]] = list(payload.get("models") or [])
    errors: list[dict[str, Any]] = list(payload.get("errors") or [])
    if not models and errors:
        # Nothing usable and at least one provider failed: treat it as a provider
        # failure (exit 4) instead of an empty-but-successful catalog.
        failed = ", ".join(sorted({str(item.get("provider") or "?") for item in errors}))
        code = str(errors[0].get("code") or "provider_unavailable")
        context.output.error(
            translator.t("errors.models_unavailable", providers=failed),
            code=code,
        )
        return int(ExitCode.PROVIDER)
    if context.output.json_output:
        context.output.result({"catalog": payload, "default": default})
        return int(ExitCode.OK)
    default_key = None
    if isinstance(default, dict):
        default_key = (str(default.get("provider", "")), str(default.get("model", "")))
    rows = [
        [
            str(item.get("provider", "")),
            str(item.get("id", "")),
            str(item.get("context_length") or "-"),
            _price(item.get("prompt_price")),
            _price(item.get("completion_price")),
            translator.t("table.current")
            if default_key == (str(item.get("provider", "")), str(item.get("id", "")))
            else "",
        ]
        for item in models
    ]
    if not rows:
        context.output.human(translator.t("messages.no_models"))
    else:
        context.output.table(
            [
                translator.t("table.provider"),
                translator.t("table.model"),
                translator.t("table.context"),
                translator.t("table.prompt"),
                translator.t("table.completion"),
                translator.t("table.current"),
            ],
            rows,
        )
    for error in payload.get("errors") or []:
        context.output.warning(
            f"{error.get('provider', '')}: {error.get('code', '')} — {error.get('message', '')}"
        )
    if isinstance(default, dict):
        context.output.human(
            translator.t(
                "messages.default_model",
                provider=str(default.get("provider", "")),
                model=str(default.get("model", "")),
            )
        )
    else:
        context.output.human(translator.t("messages.no_default_model"))
    return int(ExitCode.OK)


def run_set_default(context: CliContext, provider: str, model: str) -> int:
    """Persist the default model selection through the API."""

    try:
        payload = context.client().set_default_model(provider, model)
    except ApiError as exc:
        return emit_error(context, exc)
    if context.output.json_output:
        context.output.result(payload)
    else:
        context.output.human(
            context.translator.t(
                "messages.default_updated",
                provider=str(payload.get("provider", provider)),
                model=str(payload.get("model", model)),
            )
        )
    return int(ExitCode.OK)


def models_command(
    ctx: typer.Context,
    set_default: str | None = typer.Option(
        None,
        "--set-default",
        metavar="MODEL",
        help="Persist MODEL as the default (requires --provider).",
    ),
    provider: str | None = typer.Option(
        None,
        "--provider",
        help="Provider that owns MODEL (required with --set-default).",
    ),
) -> None:
    """List models, or set the default one."""

    context = context_from(ctx)
    if set_default is None:
        if provider is not None:
            context.output.error(
                "--provider is only valid together with --set-default",
                code="usage_error",
            )
            raise typer.Exit(code=int(ExitCode.USAGE))
        raise typer.Exit(code=run_models(context))
    if provider is None:
        context.output.error("--provider is required with --set-default", code="usage_error")
        raise typer.Exit(code=int(ExitCode.USAGE))
    raise typer.Exit(code=run_set_default(context, provider, set_default))
