"""Typer entry point for the ORBIT AI CLI (ADR-022).

``orbit serve`` (a later milestone) is the only command that builds the
application; every command here talks to a running backend over HTTP. Commands
are read-only in M4-CLI.2: ``doctor``, ``status``, ``models`` and ``providers``.
"""

from __future__ import annotations

import os
import sys
from typing import TextIO, cast

import typer

from orbit import __version__
from orbit.cli.commands import context_from
from orbit.cli.commands.doctor import doctor_command
from orbit.cli.commands.models import models_command
from orbit.cli.commands.providers import providers_test, run_providers
from orbit.cli.commands.status import status_command
from orbit.cli.context import CliContext, build_context
from orbit.cli.errors import CliError, ExitCode
from orbit.cli.i18n import Translator, resolve_locale
from orbit.cli.output import Output

app = typer.Typer(
    add_completion=False,
    no_args_is_help=False,
    help="ORBIT AI command-line interface: a thin client of the local API.",
)

providers_app = typer.Typer(
    add_completion=False,
    no_args_is_help=False,
    help="List providers or test their connectivity.",
)
providers_app.command("test")(providers_test)


@providers_app.callback(invoke_without_command=True)
def providers_callback(ctx: typer.Context) -> None:
    """List providers when no subcommand is given."""

    if ctx.invoked_subcommand is None:
        raise typer.Exit(code=run_providers(context_from(ctx)))


app.command("doctor")(doctor_command)
app.command("status")(status_command)
app.command("models")(models_command)
app.add_typer(providers_app, name="providers")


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


def _silence_broken_pipe() -> None:
    """Point stdout at devnull so interpreter shutdown does not warn."""

    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)
    except (OSError, ValueError):  # non-file stdout (tests, embedded use)
        return


class _PipeGuard:
    """Proxy stdout, swallowing EPIPE so piped output exits cleanly."""

    def __init__(self, wrapped: TextIO) -> None:
        self._wrapped = wrapped
        self.broken = False

    def write(self, text: str) -> int:
        try:
            return self._wrapped.write(text)
        except BrokenPipeError:
            self.broken = True
            return len(text)

    def flush(self) -> None:
        try:
            self._wrapped.flush()
        except BrokenPipeError:
            self.broken = True

    def __getattr__(self, name: str) -> object:
        return getattr(self._wrapped, name)


def run() -> None:
    """Console-script wrapper mapping errors and broken pipes to exit codes."""

    guard = _PipeGuard(sys.stdout)
    sys.stdout = cast("TextIO", guard)
    try:
        try:
            app()
        except CliError as exc:  # pragma: no cover - defensive guard for commands
            Output(json_output=False, no_color=False).error(
                exc.message,
                code=exc.code,
                request_id=exc.request_id,
            )
            raise SystemExit(int(exc.exit_code)) from exc
    finally:
        sys.stdout = guard._wrapped
        if guard.broken:  # pragma: no cover - depends on the consumer closing the pipe
            _silence_broken_pipe()
            raise SystemExit(int(ExitCode.OK)) from None


if __name__ == "__main__":  # pragma: no cover - manual entry point
    run()
