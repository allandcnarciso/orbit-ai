"""Spanish catalog for the CLI."""

from __future__ import annotations

from typing import Final

CATALOG: Final[dict[str, str]] = {
    "app.name": "ORBIT AI",
    "cli.help": "Interfaz de línea de comandos de ORBIT AI (cliente de la API local).",
    "cli.version": "orbit {version}",
    "cli.no_command": "No se indicó ningún comando.",
    "errors.invalid_url": "URL no válida: {url}",
    "errors.invalid_port": "Puerto no válido en la URL.",
    "errors.scheme_not_allowed": "Solo se admiten URL http o https.",
    "errors.credentials_in_url": "No se permiten credenciales en la URL.",
    "errors.host_not_loopback": (
        "Solo se aceptan direcciones de loopback mientras no exista autenticación."
    ),
    "errors.path_not_allowed": "La URL base no puede contener ruta, query ni fragmento.",
    "errors.backend_unreachable": "No se pudo alcanzar el backend de ORBIT AI en {url}.",
    "errors.provider_unavailable": "El proveedor de modelos no está disponible o expiró.",
    "errors.not_found": "Recurso no encontrado.",
    "errors.validation": "El backend rechazó la solicitud.",
    "errors.internal": "Error interno.",
    "errors.http_error": "El backend respondió HTTP {status}.",
    "output.request_id": "request id: {request_id}",
    "output.error": "Error",
}
