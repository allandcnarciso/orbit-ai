"""Synchronous HTTP client for the ORBIT AI API (ADR-022 §3).

The transport is injectable so unit tests can use ``httpx.MockTransport`` and
contract tests can drive the real ASGI app through Starlette's ``TestClient``.
The synchronous client is never paired with ``httpx.ASGITransport``, which is
async-only.
"""

from __future__ import annotations

from typing import Any, Protocol, cast, runtime_checkable

import httpx

from orbit.cli.errors import ApiError

DEFAULT_TIMEOUT_SECONDS = 20.0


@runtime_checkable
class HttpTransport(Protocol):
    """Minimal transport surface used by :class:`ApiClient`."""

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response: ...


class HttpxTransport:
    """Transport backed by a synchronous :class:`httpx.Client`."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: httpx.Client | None = None,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=base_url,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        )

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        return self._client.request(method, url, **kwargs)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()


class ApiClient:
    """Typed access to the endpoints the CLI consumes."""

    #: Paths used by this client; a contract test asserts they exist in the API.
    PATHS: tuple[str, ...] = (
        "/health",
        "/api/v1/system/info",
        "/api/v1/providers",
        "/api/v1/providers/{provider_id}/test",
        "/api/v1/models",
        "/api/v1/models/default",
        "/api/v1/conversations/{conversation_id}",
    )

    def __init__(self, transport: HttpTransport, base_url: str) -> None:
        self.transport = transport
        self.base_url = base_url

    def health(self) -> dict[str, Any]:
        return cast("dict[str, Any]", self._request("GET", "/health"))

    def system_info(self) -> dict[str, Any]:
        return cast("dict[str, Any]", self._request("GET", "/api/v1/system/info"))

    def providers(self) -> list[dict[str, Any]]:
        return cast("list[dict[str, Any]]", self._request("GET", "/api/v1/providers"))

    def models(self) -> dict[str, Any]:
        return cast("dict[str, Any]", self._request("GET", "/api/v1/models"))

    def conversation(self, conversation_id: str) -> dict[str, Any]:
        path = f"/api/v1/conversations/{conversation_id}"
        return cast("dict[str, Any]", self._request("GET", path))

    def test_provider(self, provider_id: str) -> dict[str, Any]:
        path = f"/api/v1/providers/{provider_id}/test"
        return cast("dict[str, Any]", self._request("POST", path))

    def default_model(self) -> dict[str, Any] | None:
        return cast("dict[str, Any] | None", self._request("GET", "/api/v1/models/default"))

    def set_default_model(self, provider: str, model: str) -> dict[str, Any]:
        return cast(
            "dict[str, Any]",
            self._request(
                "PUT",
                "/api/v1/models/default",
                json={"provider": provider, "model": model},
            ),
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self.transport.request(method, path, **kwargs)
        except httpx.HTTPError as exc:  # transport-level failure
            raise ApiError(
                status=0,
                code="backend_unreachable",
                message=str(exc),
            ) from exc
        if response.status_code >= 400:
            raise _api_error(response)
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(
                status=response.status_code,
                code="provider_invalid_response",
                message="The backend returned a non-JSON response.",
            ) from exc


def _api_error(response: httpx.Response) -> ApiError:
    code: str | None = None
    message = f"HTTP {response.status_code}"
    request_id: str | None = response.headers.get("x-request-id")
    retryable = False
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            raw_code = error.get("code")
            raw_message = error.get("message")
            raw_request_id = error.get("request_id")
            raw_retryable = error.get("retryable")
            code = raw_code if isinstance(raw_code, str) else None
            message = raw_message if isinstance(raw_message, str) else message
            request_id = raw_request_id if isinstance(raw_request_id, str) else request_id
            retryable = bool(raw_retryable)
    return ApiError(
        status=response.status_code,
        code=code,
        message=message,
        request_id=request_id,
        retryable=retryable,
    )
