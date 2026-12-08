"""Unit tests for loopback base-URL validation (ADR-022 §4)."""

from __future__ import annotations

import pytest

from orbit.cli.urls import DEFAULT_PORT, LoopbackViolation, validate_base_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://127.0.0.1:18700", "http://127.0.0.1:18700"),
        ("http://127.0.0.1", f"http://127.0.0.1:{DEFAULT_PORT}"),
        ("127.0.0.1:18700", "http://127.0.0.1:18700"),
        ("http://localhost:18700", "http://127.0.0.1:18700"),
        ("http://[::1]:18700", "http://[::1]:18700"),
        ("http://[0:0:0:0:0:0:0:1]:18700", "http://[::1]:18700"),
        ("http://127.0.0.1:18700/", "http://127.0.0.1:18700"),
    ],
)
def test_accepts_loopback_addresses(raw: str, expected: str) -> None:
    assert validate_base_url(raw) == expected


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("http://example.com", "errors.host_not_loopback"),
        ("http://10.0.0.1:18700", "errors.host_not_loopback"),
        ("http://192.168.0.10", "errors.host_not_loopback"),
        ("ftp://127.0.0.1", "errors.scheme_not_allowed"),
        ("http://user:secret@127.0.0.1", "errors.credentials_in_url"),
        ("http://127.0.0.1:18700/api", "errors.path_not_allowed"),
        ("http://127.0.0.1:18700?x=1", "errors.path_not_allowed"),
        ("", "errors.invalid_url"),
        ("http://127.0.0.1:notaport", "errors.invalid_port"),
    ],
)
def test_rejects_non_loopback_or_malformed(raw: str, key: str) -> None:
    with pytest.raises(LoopbackViolation) as excinfo:
        validate_base_url(raw)
    assert excinfo.value.key == key


def test_localhost_is_normalised_not_resolved() -> None:
    assert validate_base_url("localhost:18700").startswith("http://127.0.0.1")


def test_https_loopback_is_accepted() -> None:
    assert validate_base_url("https://127.0.0.1:8443/") == "https://127.0.0.1:8443"
