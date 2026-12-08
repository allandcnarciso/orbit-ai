"""Unit tests for human/JSON rendering (ADR-022 §8)."""

from __future__ import annotations

import io
import json

from orbit.cli.output import Output


def test_json_success_is_a_single_object() -> None:
    stdout, stderr = io.StringIO(), io.StringIO()
    output = Output(json_output=True, no_color=True, stdout=stdout, stderr=stderr)
    output.result({"status": "ok"})
    payload = json.loads(stdout.getvalue())
    assert payload == {"ok": True, "data": {"status": "ok"}}
    assert stderr.getvalue() == ""


def test_json_error_preserves_code_and_request_id() -> None:
    stdout = io.StringIO()
    output = Output(json_output=True, no_color=True, stdout=stdout, stderr=io.StringIO())
    output.error("Provider down", code="provider_unavailable", request_id="req-1")
    payload = json.loads(stdout.getvalue())
    assert payload == {
        "ok": False,
        "error": {
            "code": "provider_unavailable",
            "message": "Provider down",
            "request_id": "req-1",
        },
    }


def test_human_error_goes_to_stderr_only() -> None:
    stdout, stderr = io.StringIO(), io.StringIO()
    output = Output(json_output=False, no_color=True, stdout=stdout, stderr=stderr)
    output.error("boom", code="internal_error", request_id="req-2")
    assert stdout.getvalue() == ""
    assert "boom" in stderr.getvalue()
    assert "req-2" in stderr.getvalue()


def test_human_result_keeps_stdout_free_of_json_markers() -> None:
    stdout = io.StringIO()
    output = Output(json_output=False, no_color=True, stdout=stdout, stderr=io.StringIO())
    output.result("hello")
    assert stdout.getvalue().strip() == "hello"


def test_table_renders_headers_and_rows() -> None:
    stdout = io.StringIO()
    output = Output(json_output=False, no_color=True, stdout=stdout, stderr=io.StringIO())
    output.table(["id", "status"], [["conv-1", "active"]])
    rendered = stdout.getvalue()
    assert "id" in rendered and "status" in rendered
    assert "conv-1" in rendered and "active" in rendered
