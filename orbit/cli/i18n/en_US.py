"""English catalog for the CLI (default locale)."""

from __future__ import annotations

from typing import Final

CATALOG: Final[dict[str, str]] = {
    "app.name": "ORBIT AI",
    "cli.help": "ORBIT AI command-line interface (a client of the local API).",
    "cli.version": "orbit {version}",
    "cli.no_command": "No command given.",
    "errors.invalid_url": "Invalid URL: {url}",
    "errors.invalid_port": "Invalid port in the URL.",
    "errors.scheme_not_allowed": "Only http or https URLs are supported.",
    "errors.credentials_in_url": "Credentials in the URL are not allowed.",
    "errors.host_not_loopback": "Only loopback addresses are accepted until authentication exists.",
    "errors.path_not_allowed": "The base URL must not contain a path, query or fragment.",
    "errors.backend_unreachable": "Cannot reach the ORBIT AI backend at {url}.",
    "errors.provider_unavailable": "The model provider is unavailable or timed out.",
    "errors.not_found": "Resource not found.",
    "errors.validation": "The request was rejected by the backend.",
    "errors.internal": "Internal error.",
    "errors.http_error": "The backend returned HTTP {status}.",
    "output.request_id": "request id: {request_id}",
    "output.error": "Error",
}
