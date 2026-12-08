"""Loopback-only base-URL validation (ADR-022 §4).

Only literal loopback addresses are accepted while authentication does not
exist. Hostnames are rejected without resolution, so a DNS answer can never
redirect the CLI away from the local machine.
"""

from __future__ import annotations

import ipaddress
from typing import Final
from urllib.parse import SplitResult, urlsplit, urlunsplit

DEFAULT_PORT: Final = 18700
ALLOWED_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
LOCALHOST_ALIAS: Final = "localhost"


class LoopbackViolation(ValueError):
    """Raised when a base URL is not an acceptable loopback address.

    ``key`` is an i18n catalog key and ``params`` its interpolation values, so
    the caller can render the message in the user's language.
    """

    def __init__(self, key: str, **params: str) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


def validate_base_url(raw: str) -> str:
    """Validate and normalise a base URL, returning ``scheme://host:port``."""

    candidate = raw.strip()
    if not candidate:
        raise _violation("errors.invalid_url", url=raw)
    if "://" not in candidate:
        candidate = f"http://{candidate}"
    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError as exc:
        raise _violation("errors.invalid_port") from exc
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise _violation("errors.scheme_not_allowed")
    if parts.username is not None or parts.password is not None:
        raise _violation("errors.credentials_in_url")
    literal = _loopback_literal(parts.hostname)
    if literal is None:
        raise _violation("errors.host_not_loopback")
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise _violation("errors.path_not_allowed")
    return urlunsplit(_netloc(parts, literal, port or DEFAULT_PORT))


def _loopback_literal(host: str | None) -> str | None:
    """Return a canonical loopback literal for ``host``, or ``None``."""

    if host is None:
        return None
    if host == LOCALHOST_ALIAS:
        return "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None
    if not address.is_loopback:
        return None
    return address.compressed


def _netloc(parts: SplitResult, host: str, port: int) -> tuple[str, str, str, str, str]:
    literal = f"[{host}]" if ":" in host else host
    return (parts.scheme.lower(), f"{literal}:{port}", "", "", "")


def _violation(key: str, **params: str) -> LoopbackViolation:
    """Build a violation carrying an i18n key instead of a fixed message."""

    return LoopbackViolation(key, **params)
