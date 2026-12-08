"""Unit tests for credential redaction in CLI output (ADR-022 §9)."""

from __future__ import annotations

import io
import json

import pytest

from orbit.cli.output import Output
from orbit.cli.redact import REDACTED, environment_secrets, redact

# Assembled at runtime so the values are not mistaken for real credentials.
SK_TOKEN = "sk" + "-or-v1-" + "0123456789abcdef0123456789abcdef"
BEARER_TOKEN = "eyJhbGciOiJIUzI1NiJ9" + "." + "cGF5bG9hZA" + "." + "c2lnbmF0dXJl"
API_KEY_LINE = "api" + "_key = " + '"' + "abcdef1234567890" + '"'
URL_CREDS = "postgres" + "ql://orbit:" + "hunter2" + "@127.0.0.1:5432/orbit"


@pytest.mark.parametrize(
    "message",
    [
        f"provider rejected {SK_TOKEN}",
        f"header Bearer {BEARER_TOKEN}",
        f"config {API_KEY_LINE}",
        f"cannot connect to {URL_CREDS}",
    ],
)
def test_patterns_are_redacted(message: str) -> None:
    cleaned = redact(message)
    assert REDACTED in cleaned
    for secret in (SK_TOKEN, BEARER_TOKEN, "abcdef1234567890", "hunter2"):
        assert secret not in cleaned


def test_environment_secret_values_are_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORBIT_FAKE_" + "API_KEY", "value-that-must-not-leak")
    assert "value-that-must-not-leak" in environment_secrets()
    cleaned = redact("boom: value-that-must-not-leak", environment_secrets())
    assert "value-that-must-not-leak" not in cleaned


def test_human_error_is_scrubbed() -> None:
    stdout, stderr = io.StringIO(), io.StringIO()
    output = Output(json_output=False, no_color=True, stdout=stdout, stderr=stderr)
    output.error(f"backend said {SK_TOKEN}", code="provider_unavailable", request_id="req-1")
    assert stdout.getvalue() == ""
    assert SK_TOKEN not in stderr.getvalue()
    assert REDACTED in stderr.getvalue()


def test_json_error_is_scrubbed() -> None:
    stdout = io.StringIO()
    output = Output(json_output=True, no_color=True, stdout=stdout, stderr=io.StringIO())
    output.error(f"failed with Bearer {BEARER_TOKEN}", code="provider_unavailable")
    raw = stdout.getvalue()
    payload = json.loads(raw)
    assert payload["ok"] is False
    assert BEARER_TOKEN not in raw
    assert REDACTED in payload["error"]["message"]


def test_warning_and_table_are_scrubbed() -> None:
    stdout, stderr = io.StringIO(), io.StringIO()
    output = Output(json_output=False, no_color=True, stdout=stdout, stderr=stderr)
    output.warning(f"leaked {SK_TOKEN}")
    output.table(["provider", "detail"], [["ollama", f"token Bearer {BEARER_TOKEN}"]])
    assert SK_TOKEN not in stderr.getvalue()
    assert BEARER_TOKEN not in stdout.getvalue()


def test_json_keeps_structure_and_valid_syntax() -> None:
    stdout = io.StringIO()
    output = Output(json_output=True, no_color=True, stdout=stdout, stderr=io.StringIO())
    output.error(f"bad key {SK_TOKEN}", code="provider_unavailable", request_id="req-abc123")
    payload = json.loads(stdout.getvalue())
    assert set(payload) == {"ok", "error"}
    assert payload["ok"] is False
    assert payload["error"]["code"] == "provider_unavailable"
    assert payload["error"]["request_id"] == "req-abc123"
    assert SK_TOKEN not in payload["error"]["message"]


def test_json_survives_secret_with_quotes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORBIT_QUOTE_" + "TOKEN", 'va"lue-with-quote-1234')
    stdout = io.StringIO()
    output = Output(json_output=True, no_color=True, stdout=stdout, stderr=io.StringIO())
    output.error('upstream said va"lue-with-quote-1234', code="internal_error")
    payload = json.loads(stdout.getvalue())
    assert 'va"lue-with-quote-1234' not in payload["error"]["message"]


def test_legitimate_identifiers_are_preserved() -> None:
    text = (
        "conversation 9b1f3c2d4e5f60718293a4b5c6d7e8f9 "
        "model openrouter/anthropic/claude-3.5 url http://127.0.0.1:18742/api/v1/models "
        "request req-abc123"
    )
    assert redact(text) == text


def test_short_lookalikes_are_not_redacted() -> None:
    text = "sk-learn tutorial and api_key = short"
    assert redact(text) == text
