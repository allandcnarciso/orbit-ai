"""Typer entry point for the ORBIT AI CLI (ADR-022).

``orbit serve`` (a later milestone) is the only command that builds the
application; the commands implemented here talk to a running backend over
HTTP/SSE. ``--help`` and ``--version`` work without a backend, settings or a
configured provider.
"""

from __future__ import annotations

import typer

from orbit import __version__
from orbit.cli.context import CliContext, build_context
from orbit.cli.errors import CliError, ExitCode
from orbit.cli.i18n import Translator, resolve_locale
from orbit.cli.output import Output

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="ORBIT AI command-line interface: a thin client of the local API.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"orbit {__version__}")
        raise typer.Exit(code=int(ExitCode.OK))


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the CLI version and exit.",
    ),
    url: str | None = typer.Option(None, "--url", help="Backend base URL (loopback only)."),
    lang: str | None = typer.Option(
        None,
        "--lang",
        help="Message language: pt-BR, en-US or es-ES.",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit exactly one JSON object on stdout.",
    ),
    no_color: bool = typer.Option(False, "--no-color", help="Disable ANSI colours."),
) -> None:
    """Build the command context and show help when no command is given."""
    translator = Translator(resolve_locale(lang))
    output = Output(json_output=json_output, no_color=no_color)
    context: CliContext
    try:
        context = build_context(
            url=url,
            lang=lang,
            json_output=json_output,
            no_color=no_color,
            translator=translator,
            output=output,
        )
    except CliError as exc:
        output.error(exc.message, code=exc.code, request_id=exc.request_id)
        raise typer.Exit(code=int(exc.exit_code)) from exc
    ctx.obj = context
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


def run() -> None:
    """Console-script wrapper that maps :class:`CliError` to exit codes."""

    try:
        app()
    except CliError as exc:  # pragma: no cover - defensive guard for commands
        Output(json_output=False, no_color=False).error(
            exc.message,
            code=exc.code,
            request_id=exc.request_id,
        )
        raise SystemExit(int(exc.exit_code)) from exc


if __name__ == "__main__":  # pragma: no cover - manual entry point
    run()
