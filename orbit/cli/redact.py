"""Credential redaction for CLI output (ADR-022 §9).

The CLI never prints secrets: every message that comes from the backend, from a
transport exception or from the environment is scrubbed before reaching stdout
or stderr. Redaction is pattern-based (keys, tokens, bearer headers, URLs with
credentials) plus exact matches for secret-looking environment variables.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from typing import Final

REDACTED: Final = "[REDACTED]"

_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._\-]{8,}"),
    re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?key|token|secret|password)\b(\s*[:=]\s*)[\"']?[^\s\"',]{6,}"
    ),
    re.compile(r"(?i)([a-z][a-z0-9+.\-]*://)[^/\s:@]+:[^/\s@]+@"),
)
_SECRET_ENV: Final = re.compile(r"(?i)(api[_-]?key|access[_-]?key|token|secret|password)")


def environment_secrets() -> tuple[str, ...]:
    """Collect secret-looking environment values long enough to be real."""

    values: list[str] = []
    for name, value in os.environ.items():
        if _SECRET_ENV.search(name) and len(value) >= 8:
            values.append(value)
    return tuple(values)


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Return ``text`` with known secrets and credential patterns masked."""

    result = text
    for secret in secrets:
        if secret:
            result = result.replace(secret, REDACTED)
    for pattern in _PATTERNS:
        result = pattern.sub(_replacement, result)
    return result


def _replacement(match: re.Match[str]) -> str:
    prefix = match.group(1) if match.lastindex else ""
    suffix = "@" if "@" in match.group(0) and match.group(0).endswith("@") else ""
    return f"{prefix}{REDACTED}{suffix}"
