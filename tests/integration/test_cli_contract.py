"""Contract tests: the CLI client against the real ASGI app (ADR-022 §3/§Testing).

Uses Starlette's synchronous ``TestClient`` for non-streaming endpoints (the
synchronous ``httpx.Client`` must never be paired with ``ASGITransport``), plus
an OpenAPI coverage check so the client cannot drift from the published
contract. Streaming and cancellation are covered in later sub-steps with a real
uvicorn server on an ephemeral port.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from orbit.api.app import create_app
from orbit.cli.client.http import ApiClient
from orbit.core.config import Settings


class ClientTransport:
    """Adapt Starlette's ``TestClient`` to the CLI's transport protocol."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        return self._client.request(method, url, **kwargs)


@pytest.fixture
def contract(tmp_path: Any) -> Iterator[tuple[Any, ApiClient]]:
    settings = Settings(
        _env_file=None,
        env="test",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        log_level="WARNING",
        log_json=False,
        cors_origins=[],
    )
    application = create_app(settings)
    with TestClient(application) as client:
        yield (
            application,
            ApiClient(
                ClientTransport(client),
                "http://127.0.0.1:18700",
            ),
        )


def test_health_roundtrip(contract: tuple[Any, ApiClient]) -> None:
    _, api = contract
    payload = api.health()
    assert payload["status"] == "ok"
    assert payload["checks"]["database"] == "ok"


def test_system_info_reports_api_version(contract: tuple[Any, ApiClient]) -> None:
    _, api = contract
    info = api.system_info()
    assert isinstance(info["name"], str) and info["name"]
    assert info["api_version"]


def test_providers_and_models_are_reachable(contract: tuple[Any, ApiClient]) -> None:
    _, api = contract
    providers = api.providers()
    assert isinstance(providers, list)
    assert all("id" in provider for provider in providers)
    models = api.models()
    assert isinstance(models.get("models"), list)


def test_client_paths_exist_in_openapi(contract: tuple[Any, ApiClient]) -> None:
    application, _ = contract
    documented = set(application.openapi()["paths"])
    missing = [path for path in ApiClient.PATHS if path not in documented]
    assert missing == []


def test_not_found_maps_to_api_error(contract: tuple[Any, ApiClient]) -> None:
    from orbit.cli.errors import ApiError, ExitCode

    _, api = contract
    with pytest.raises(ApiError) as excinfo:
        api.conversation("does-not-exist")
    assert excinfo.value.status == 404
    assert excinfo.value.code == "conversation_not_found"
    assert excinfo.value.exit_code is ExitCode.NOT_FOUND
