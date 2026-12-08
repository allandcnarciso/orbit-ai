"""Unit tests for the sync API client and its injectable transport (ADR-022 §3)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from orbit.cli.client.http import ApiClient, HttpxTransport
from orbit.cli.errors import ApiError, ExitCode

BASE_URL = "http://127.0.0.1:18700"
Handler = Callable[[httpx.Request], httpx.Response]


def _api(handler: Handler) -> ApiClient:
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url=BASE_URL)
    return ApiClient(HttpxTransport(BASE_URL, client=client), BASE_URL)


def test_health_returns_json() -> None:
    api = _api(lambda request: httpx.Response(200, json={"status": "ok"}))
    assert api.health() == {"status": "ok"}


def test_system_info_and_paths() -> None:
    api = _api(lambda request: httpx.Response(200, json={"name": "ORBIT AI", "api_version": "v1"}))
    info = api.system_info()
    assert info["api_version"] == "v1"


def test_error_envelope_is_mapped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            404,
            json={
                "error": {
                    "code": "conversation_not_found",
                    "message": "Conversation not found",
                    "request_id": "req-9",
                }
            },
        )

    with pytest.raises(ApiError) as excinfo:
        _api(handler).conversation("missing")
    assert excinfo.value.code == "conversation_not_found"
    assert excinfo.value.request_id == "req-9"
    assert excinfo.value.status == 404
    assert excinfo.value.exit_code is ExitCode.NOT_FOUND


def test_error_without_envelope_uses_status_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    with pytest.raises(ApiError) as excinfo:
        _api(handler).health()
    assert excinfo.value.status == 500
    assert excinfo.value.exit_code is ExitCode.INTERNAL


def test_transport_failure_maps_to_backend_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ApiError) as excinfo:
        _api(handler).health()
    assert excinfo.value.code == "backend_unreachable"
    assert excinfo.value.exit_code is ExitCode.BACKEND


def test_non_json_body_is_reported() -> None:
    api = _api(
        lambda request: httpx.Response(
            200,
            text="not json",
            headers={"content-type": "text/plain"},
        )
    )
    with pytest.raises(ApiError) as excinfo:
        api.health()
    assert excinfo.value.code == "provider_invalid_response"


def test_client_does_not_follow_redirects() -> None:
    transport = HttpxTransport(BASE_URL)
    client = transport._client
    assert client.follow_redirects is False
    assert client.trust_env is False
    transport.close()
