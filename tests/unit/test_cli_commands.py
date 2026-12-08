"""Unit tests for the read-only commands (M4-CLI.2) with an injected transport."""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping
from typing import Any

import httpx
import pytest

from orbit.cli.client.http import HttpxTransport
from orbit.cli.commands.doctor import run_doctor
from orbit.cli.commands.models import run_models, run_set_default
from orbit.cli.commands.providers import run_provider_test, run_providers
from orbit.cli.commands.status import run_status
from orbit.cli.context import CliContext, build_context
from orbit.cli.errors import ExitCode
from orbit.cli.i18n import Translator
from orbit.cli.output import Output
from orbit.core.config import Settings

BASE = "http://127.0.0.1:18700"
Handler = Callable[[httpx.Request], httpx.Response]


def _context(
    tmp_path: Any,
    handler: Handler,
    *,
    json_output: bool = False,
    lang: str = "en-US",
) -> tuple[CliContext, io.StringIO, io.StringIO]:
    settings = Settings(
        _env_file=None,
        env="test",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        log_level="WARNING",
        log_json=False,
        cors_origins=[],
    )
    stdout, stderr = io.StringIO(), io.StringIO()
    output = Output(json_output=json_output, no_color=True, stdout=stdout, stderr=stderr)
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url=BASE)
    context = build_context(
        settings=settings,
        translator=Translator(lang),
        output=output,
        transport=HttpxTransport(BASE, client=client),
        url=BASE,
    )
    return context, stdout, stderr


def _router(routes: Mapping[tuple[str, str], httpx.Response | Exception]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        key = (request.method, request.url.path)
        value = routes.get(key)
        if value is None:
            return httpx.Response(
                404,
                json={
                    "error": {
                        "code": "not_found",
                        "message": "not found",
                        "request_id": "req-x",
                    }
                },
            )
        if isinstance(value, Exception):
            raise value
        return value

    return handler


def _health() -> httpx.Response:
    return httpx.Response(200, json={"status": "ok", "checks": {"database": "ok"}})


def _system() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "name": "ORBIT AI",
            "version": "0.1.0.dev0",
            "api_version": "v1",
            "environment": "test",
            "python": "3.12.3",
            "platform": "Linux",
            "architecture": "arm64",
            "started_at": "2026-12-08T00:00:00Z",
        },
    )


def _providers() -> httpx.Response:
    return httpx.Response(
        200,
        json=[
            {
                "id": "ollama",
                "name": "Ollama",
                "configured": True,
                "capabilities": {
                    "streaming": True,
                    "tools": False,
                    "vision": False,
                    "json_mode": True,
                },
            }
        ],
    )


def _models() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "models": [
                {
                    "id": "mock:latest",
                    "name": "Mock",
                    "provider": "ollama",
                    "context_length": 8192,
                    "prompt_price": 0.0,
                    "completion_price": 0.0,
                    "metadata": {},
                }
            ],
            "errors": [],
        },
    )


def test_status_success(tmp_path: Any) -> None:
    context, stdout, _ = _context(
        tmp_path,
        _router({("GET", "/health"): _health(), ("GET", "/api/v1/system/info"): _system()}),
    )
    assert run_status(context) == ExitCode.OK
    rendered = stdout.getvalue()
    assert "ok" in rendered and "ORBIT AI" in rendered


def test_status_is_json_when_requested(tmp_path: Any) -> None:
    context, stdout, _ = _context(
        tmp_path,
        _router({("GET", "/health"): _health(), ("GET", "/api/v1/system/info"): _system()}),
        json_output=True,
    )
    assert run_status(context) == ExitCode.OK
    import json

    payload = json.loads(stdout.getvalue())
    assert payload["ok"] is True
    assert payload["data"]["health"]["status"] == "ok"


def test_status_backend_offline(tmp_path: Any) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    context, _, stderr = _context(tmp_path, handler)
    assert run_status(context) == ExitCode.BACKEND
    assert "Cannot reach" in stderr.getvalue()


def test_status_is_localised(tmp_path: Any) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    context, stdout, _ = _context(tmp_path, handler, lang="pt-BR")
    assert run_status(context) == ExitCode.BACKEND
    assert stdout.getvalue() == ""


def test_providers_list(tmp_path: Any) -> None:
    context, stdout, _ = _context(tmp_path, _router({("GET", "/api/v1/providers"): _providers()}))
    assert run_providers(context) == ExitCode.OK
    rendered = stdout.getvalue()
    assert "ollama" in rendered and "Ollama" in rendered


def test_provider_test_ok(tmp_path: Any) -> None:
    response = httpx.Response(
        200,
        json={
            "provider": "ollama",
            "ok": True,
            "latency_ms": 12.4,
            "detail": None,
            "model_count": 1,
        },
    )
    context, stdout, _ = _context(
        tmp_path, _router({("POST", "/api/v1/providers/ollama/test"): response})
    )
    assert run_provider_test(context, "ollama") == ExitCode.OK
    assert "succeeded" in stdout.getvalue()


def test_provider_test_reports_failure(tmp_path: Any) -> None:
    response = httpx.Response(
        200,
        json={
            "provider": "ollama",
            "ok": False,
            "latency_ms": 1.0,
            "detail": "down",
            "model_count": 0,
        },
    )
    context, _, stderr = _context(
        tmp_path, _router({("POST", "/api/v1/providers/ollama/test"): response})
    )
    assert run_provider_test(context, "ollama") == ExitCode.PROVIDER
    assert "down" in stderr.getvalue()


def test_provider_test_unknown_provider(tmp_path: Any) -> None:
    context, _, stderr = _context(tmp_path, _router({}))
    assert run_provider_test(context, "nope") == ExitCode.NOT_FOUND
    assert "not found" in stderr.getvalue().lower()


def test_models_list_marks_default(tmp_path: Any) -> None:
    routes = {
        ("GET", "/api/v1/models"): _models(),
        ("GET", "/api/v1/models/default"): httpx.Response(
            200, json={"provider": "ollama", "model": "mock:latest"}
        ),
    }
    context, stdout, _ = _context(tmp_path, _router(routes))
    assert run_models(context) == ExitCode.OK
    rendered = stdout.getvalue()
    assert "mock:latest" in rendered and "Default model" in rendered


def test_models_without_catalog(tmp_path: Any) -> None:
    routes = {
        ("GET", "/api/v1/models"): httpx.Response(200, json={"models": [], "errors": []}),
        ("GET", "/api/v1/models/default"): httpx.Response(200, json=None),
    }
    context, stdout, _ = _context(tmp_path, _router(routes))
    assert run_models(context) == ExitCode.OK
    assert "No models available" in stdout.getvalue()


def test_models_all_providers_unavailable_exits_provider(tmp_path: Any) -> None:
    routes = {
        ("GET", "/api/v1/models"): httpx.Response(
            200,
            json={
                "models": [],
                "errors": [
                    {"provider": "ollama", "code": "provider_timeout", "message": "timed out"}
                ],
            },
        ),
        ("GET", "/api/v1/models/default"): httpx.Response(200, json=None),
    }
    context, _, stderr = _context(tmp_path, _router(routes))
    assert run_models(context) == ExitCode.PROVIDER
    assert "No models available" in stderr.getvalue()


def test_models_all_providers_unavailable_json_is_an_error(tmp_path: Any) -> None:
    routes = {
        ("GET", "/api/v1/models"): httpx.Response(
            200,
            json={
                "models": [],
                "errors": [
                    {"provider": "ollama", "code": "provider_unavailable", "message": "down"}
                ],
            },
        ),
        ("GET", "/api/v1/models/default"): httpx.Response(200, json=None),
    }
    context, stdout, _ = _context(tmp_path, _router(routes), json_output=True)
    assert run_models(context) == ExitCode.PROVIDER
    import json

    payload = json.loads(stdout.getvalue())
    assert payload["ok"] is False
    assert payload["error"]["code"] == "provider_unavailable"


def test_models_partial_success_still_exits_zero(tmp_path: Any) -> None:
    routes = {
        ("GET", "/api/v1/models"): httpx.Response(
            200,
            json={
                "models": [
                    {
                        "id": "mock:latest",
                        "name": "Mock",
                        "provider": "ollama",
                        "context_length": 4096,
                        "metadata": {},
                    }
                ],
                "errors": [
                    {"provider": "openrouter", "code": "provider_unavailable", "message": "down"}
                ],
            },
        ),
        ("GET", "/api/v1/models/default"): httpx.Response(200, json=None),
    }
    context, stdout, stderr = _context(tmp_path, _router(routes))
    assert run_models(context) == ExitCode.OK
    assert "mock:latest" in stdout.getvalue()
    assert "openrouter" in stderr.getvalue()


def test_doctor_json_reports_scope_per_check(tmp_path: Any) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "logs").mkdir()
    (tmp_path / "data" / "orbit.db").touch()
    routes = {("GET", "/health"): _health(), ("GET", "/api/v1/system/info"): _system()}
    context, stdout, _ = _context(tmp_path, _router(routes), json_output=True)
    assert run_doctor(context) == ExitCode.OK
    import json

    payload = json.loads(stdout.getvalue())["data"]
    scopes = {item["check"]: item["scope"] for item in payload}
    assert scopes["doctor.data_dir"] == "cli"
    assert scopes["doctor.database"] == "cli"
    assert scopes["doctor.backend"] == "server"


def test_doctor_labels_mark_cli_scope(tmp_path: Any) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "logs").mkdir()
    (tmp_path / "data" / "orbit.db").touch()
    routes = {("GET", "/health"): _health(), ("GET", "/api/v1/system/info"): _system()}
    context, stdout, _ = _context(tmp_path, _router(routes))
    assert run_doctor(context) == ExitCode.OK
    rendered = stdout.getvalue()
    assert "CLI data directory" in rendered
    assert "Server backend" in rendered


def test_set_default_model(tmp_path: Any) -> None:
    response = httpx.Response(200, json={"provider": "ollama", "model": "mock:latest"})
    context, stdout, _ = _context(tmp_path, _router({("PUT", "/api/v1/models/default"): response}))
    assert run_set_default(context, "ollama", "mock:latest") == ExitCode.OK
    assert "mock:latest" in stdout.getvalue()


def test_set_default_unknown_model(tmp_path: Any) -> None:
    context, _, stderr = _context(tmp_path, _router({}))
    assert run_set_default(context, "ollama", "ghost") == ExitCode.NOT_FOUND
    assert "not found" in stderr.getvalue().lower()


def test_doctor_flags_missing_directories(tmp_path: Any) -> None:
    context, stdout, _ = _context(tmp_path, _router({}))
    assert run_doctor(context) == ExitCode.BACKEND
    rendered = stdout.getvalue()
    assert "missing" in rendered and "unreachable" in rendered


def test_doctor_healthy_environment(tmp_path: Any) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "logs").mkdir()
    (tmp_path / "data" / "orbit.db").touch()
    routes = {("GET", "/health"): _health(), ("GET", "/api/v1/system/info"): _system()}
    context, stdout, _ = _context(tmp_path, _router(routes))
    assert run_doctor(context) == ExitCode.OK
    assert "ok" in stdout.getvalue()


def test_doctor_reports_offline_backend(tmp_path: Any) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "logs").mkdir()
    (tmp_path / "data" / "orbit.db").touch()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    context, stdout, _ = _context(tmp_path, handler)
    assert run_doctor(context) == ExitCode.BACKEND
    assert "unreachable" in stdout.getvalue()


def test_doctor_does_not_create_directories(tmp_path: Any) -> None:
    context, _, _ = _context(tmp_path, _router({}))
    run_doctor(context)
    assert not (tmp_path / "data").exists()
    assert not (tmp_path / "logs").exists()


@pytest.mark.parametrize("lang", ["pt-BR", "en-US", "es-ES"])
def test_status_headers_are_localised(tmp_path: Any, lang: str) -> None:
    context, stdout, _ = _context(
        tmp_path,
        _router({("GET", "/health"): _health(), ("GET", "/api/v1/system/info"): _system()}),
        lang=lang,
    )
    assert run_status(context) == ExitCode.OK
    assert context.translator.t("status.health") in stdout.getvalue()
