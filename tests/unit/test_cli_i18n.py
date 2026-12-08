"""Unit tests for CLI internationalisation (ADR-022 §11)."""

from __future__ import annotations

import pytest

from orbit.cli.i18n import CATALOGS, DEFAULT_LOCALE, SUPPORTED_LOCALES, Translator, resolve_locale


def test_catalogs_have_identical_keys() -> None:
    reference = set(CATALOGS[DEFAULT_LOCALE])
    for locale in SUPPORTED_LOCALES:
        assert set(CATALOGS[locale]) == reference, f"key mismatch in {locale}"


def test_every_value_is_a_non_empty_string() -> None:
    for dialect in CATALOGS.values():
        for key, value in dialect.items():
            assert value, key


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        ("pt-BR", "pt-BR"),
        ("pt-br", "pt-BR"),
        ("pt_BR", "pt-BR"),
        ("pt", "pt-BR"),
        ("en", "en-US"),
        ("es-ES", "es-ES"),
        ("fr-FR", DEFAULT_LOCALE),
        (None, DEFAULT_LOCALE),
        ("", DEFAULT_LOCALE),
    ],
)
def test_resolve_locale(requested: str | None, expected: str) -> None:
    assert resolve_locale(requested) == expected


def test_environment_locale_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORBIT_LANG", "es-ES")
    assert resolve_locale(None) == "es-ES"


def test_translator_interpolates_parameters() -> None:
    translator = Translator("pt-BR")
    message = translator.t("errors.backend_unreachable", url="http://127.0.0.1:18700")
    assert "http://127.0.0.1:18700" in message


def test_translator_falls_back_to_key_for_unknown_entries() -> None:
    assert Translator("en-US").t("errors.does_not_exist") == "errors.does_not_exist"


def test_translator_keeps_template_when_parameters_are_missing() -> None:
    template = CATALOGS["en-US"]["errors.backend_unreachable"]
    assert Translator("en-US").t("errors.backend_unreachable") == template
