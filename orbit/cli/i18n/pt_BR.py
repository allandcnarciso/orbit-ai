"""Brazilian Portuguese catalog for the CLI."""

from __future__ import annotations

from typing import Final

CATALOG: Final[dict[str, str]] = {
    "app.name": "ORBIT AI",
    "cli.help": "Interface de linha de comando do ORBIT AI (cliente da API local).",
    "cli.version": "orbit {version}",
    "cli.no_command": "Nenhum comando informado.",
    "errors.invalid_url": "URL inválida: {url}",
    "errors.invalid_port": "Porta inválida na URL.",
    "errors.scheme_not_allowed": "Apenas URLs http ou https são suportadas.",
    "errors.credentials_in_url": "Credenciais na URL não são permitidas.",
    "errors.host_not_loopback": (
        "Apenas endereços de loopback são aceitos enquanto não houver autenticação."
    ),
    "errors.path_not_allowed": "A URL base não pode conter caminho, query ou fragmento.",
    "errors.backend_unreachable": "Não foi possível alcançar o backend do ORBIT AI em {url}.",
    "errors.provider_unavailable": "O provedor de modelos está indisponível ou expirou.",
    "errors.not_found": "Recurso não encontrado.",
    "errors.validation": "A requisição foi rejeitada pelo backend.",
    "errors.internal": "Erro interno.",
    "errors.http_error": "O backend respondeu HTTP {status}.",
    "output.request_id": "request id: {request_id}",
    "output.error": "Erro",
}
