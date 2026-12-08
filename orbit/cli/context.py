"""Execution context shared by CLI commands (ADR-022)."""

from __future__ import annotations

from dataclasses import dataclass

from orbit.cli.client.http import ApiClient, HttpTransport, HttpxTransport
from orbit.cli.errors import CliError, ExitCode
from orbit.cli.i18n import Translator, resolve_locale
from orbit.cli.output import Output
from orbit.cli.urls import LoopbackViolation, validate_base_url
from orbit.core.config import Settings


@dataclass(slots=True)
class CliContext:
    """Everything a command needs: settings, endpoint, locale and output."""

    settings: Settings
    base_url: str
    locale: str
    translator: Translator
    output: Output
    transport: HttpTransport | None = None

    def client(self, transport: HttpTransport | None = None) -> ApiClient:
        """Build an API client, injecting a transport when one is supplied."""

        resolved = transport or self.transport
        return ApiClient(resolved or HttpxTransport(self.base_url), self.base_url)


def build_context(
    *,
    url: str | None = None,
    lang: str | None = None,
    json_output: bool = False,
    no_color: bool = False,
    settings: Settings | None = None,
    translator: Translator | None = None,
    output: Output | None = None,
    transport: HttpTransport | None = None,
) -> CliContext:
    """Resolve settings, locale, loopback URL and output for a command."""

    resolved_settings = settings if settings is not None else Settings()
    locale = translator.locale if translator is not None else resolve_locale(lang)
    messages = translator or Translator(locale)
    renderer = output or Output(json_output=json_output, no_color=no_color)
    candidate = url or f"http://{resolved_settings.host}:{resolved_settings.port}"
    try:
        base_url = validate_base_url(candidate)
    except LoopbackViolation as exc:
        raise CliError(
            messages.t(exc.key, **exc.params),
            exit_code=ExitCode.USAGE,
            code="invalid_url",
        ) from exc
    return CliContext(
        settings=resolved_settings,
        base_url=base_url,
        locale=locale,
        translator=messages,
        output=renderer,
        transport=transport,
    )
