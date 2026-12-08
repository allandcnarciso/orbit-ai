"""Locale resolution and message catalogs for the CLI (ADR-022 §11).

Catalogs are plain dictionaries with no dependency on Typer or Rich, so any
future surface can reuse them. Key parity across pt-BR, en-US and es-ES is
enforced by a test.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Final

from orbit.cli.i18n import en_US, es_ES, pt_BR

Catalog = Mapping[str, str]

CATALOGS: Final[dict[str, Catalog]] = {
    "pt-BR": pt_BR.CATALOG,
    "en-US": en_US.CATALOG,
    "es-ES": es_ES.CATALOG,
}
DEFAULT_LOCALE: Final = "en-US"
SUPPORTED_LOCALES: Final[tuple[str, ...]] = tuple(CATALOGS)
_LOCALE_PREFIXES: Final[dict[str, str]] = {"pt": "pt-BR", "en": "en-US", "es": "es-ES"}
_ENV_VARIABLES: Final[tuple[str, ...]] = ("LC_ALL", "LC_MESSAGES", "LANG", "ORBIT_LANG")


def resolve_locale(requested: str | None = None) -> str:
    """Resolve a locale from an explicit value, the environment or the default."""

    explicit = _normalise(requested)
    if explicit is not None:
        return explicit
    for variable in _ENV_VARIABLES:
        candidate = _normalise(os.environ.get(variable))
        if candidate is not None:
            return candidate
    return DEFAULT_LOCALE


def _normalise(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip().replace("_", "-")
    for locale in SUPPORTED_LOCALES:
        if candidate.lower() == locale.lower():
            return locale
    prefix = candidate.split("-", 1)[0].lower()
    return _LOCALE_PREFIXES.get(prefix)


class Translator:
    """Translate catalog keys, falling back to en-US and then to the key."""

    def __init__(self, locale: str) -> None:
        self.locale = locale if locale in CATALOGS else DEFAULT_LOCALE

    def t(self, key: str, **params: object) -> str:
        template = CATALOGS[self.locale].get(key) or CATALOGS[DEFAULT_LOCALE].get(key) or key
        try:
            return template.format(**params)
        except (KeyError, IndexError):
            return template
