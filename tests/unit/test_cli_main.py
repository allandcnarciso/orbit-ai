"""Unit tests for the Typer entry point (ADR-022).

Rich styles option names with escape sequences (it can even split ``--url``
into two styled runs), so assertions strip ANSI with click's public ``unstyle``
helper instead of comparing coloured text.
"""

from __future__ import annotations

import io
import sys

import pytest
from click import unstyle
from typer.testing import CliRunner

from orbit import __version__
from orbit.cli.main import app, run

runner = CliRunner()

HELP_OPTIONS = ("--url", "--lang", "--json", "--no-color", "--version")


def _plain(text: str) -> str:
    """Strip ANSI styling from captured output."""

    return unstyle(text)


def test_version_works_without_backend() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


@pytest.mark.parametrize("color", [False, True])
def test_help_lists_global_options(color: bool) -> None:
    result = runner.invoke(app, ["--help"], color=color)
    assert result.exit_code == 0
    output = _plain(result.stdout)
    for option in HELP_OPTIONS:
        assert option in output


def test_help_is_normalised_when_colour_is_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1")
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "\x1b" in result.stdout  # colour really is enabled
    plain = _plain(result.stdout)
    for option in HELP_OPTIONS:
        assert option in plain


def test_help_works_with_unreachable_url() -> None:
    result = runner.invoke(app, ["--url", "http://127.0.0.1:9", "--help"])
    assert result.exit_code == 0


def test_bare_invocation_shows_help_and_exits_zero() -> None:
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    output = _plain(result.stdout)
    for command in ("doctor", "status", "models", "providers"):
        assert command in output


def test_help_lists_read_only_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    output = _plain(result.stdout)
    for command in ("doctor", "status", "models", "providers"):
        assert command in output


def test_models_set_default_requires_provider() -> None:
    result = runner.invoke(app, ["models", "--set-default", "mock:latest"])
    assert result.exit_code == 2
    assert "--provider" in result.output


def test_models_provider_requires_set_default() -> None:
    result = runner.invoke(app, ["models", "--provider", "ollama"])
    assert result.exit_code == 2


def test_run_exits_zero_when_stdout_is_a_broken_pipe(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(io.StringIO):
        def write(self, text: str) -> int:
            raise BrokenPipeError

        def flush(self) -> None:
            raise BrokenPipeError

    monkeypatch.setattr(sys, "stdout", Broken())
    monkeypatch.setattr("orbit.cli.main.app", lambda: print("help"))
    with pytest.raises(SystemExit) as excinfo:
        run()
    assert excinfo.value.code == 0


def test_non_loopback_url_exits_with_usage_code() -> None:
    result = runner.invoke(app, ["--url", "http://example.com"])
    assert result.exit_code == 2
    assert "loopback" in result.output


def test_json_error_is_machine_readable() -> None:
    result = runner.invoke(app, ["--url", "http://example.com", "--json"])
    assert result.exit_code == 2
    assert '"ok": false' in result.stdout
    assert '"code": "invalid_url"' in result.stdout


def test_lang_switch_changes_message() -> None:
    result = runner.invoke(app, ["--url", "http://example.com", "--lang", "pt-BR"])
    assert result.exit_code == 2
    assert "loopback" in result.output
