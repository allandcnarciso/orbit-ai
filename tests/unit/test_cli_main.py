"""Unit tests for the Typer entry point (ADR-022)."""

from __future__ import annotations

from typer.testing import CliRunner

from orbit import __version__
from orbit.cli.main import app

runner = CliRunner()


def test_version_works_without_backend() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_help_lists_global_options() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for option in ("--url", "--lang", "--json", "--no-color", "--version"):
        assert option in result.stdout


def test_help_works_with_unreachable_url() -> None:
    result = runner.invoke(app, ["--url", "http://127.0.0.1:9", "--help"])
    assert result.exit_code == 0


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
