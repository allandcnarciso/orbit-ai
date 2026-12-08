"""Human and JSON rendering for CLI results (ADR-022 §8).

Presentation never leaks into machine output: in ``--json`` mode stdout carries
exactly one object (``{"ok": true, "data": ...}`` or ``{"ok": false, "error":
{"code", "message", "request_id"}}``) and diagnostics go to stderr. Rich is only
used for the human (TTY) rendering.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from typing import Any, TextIO

from rich.console import Console
from rich.table import Table

from orbit.cli.redact import environment_secrets, redact


class Output:
    """Render results and errors to stdout/stderr according to the mode."""

    def __init__(
        self,
        *,
        json_output: bool,
        no_color: bool,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
    ) -> None:
        self.json_output = json_output
        self._stdout = stdout if stdout is not None else sys.stdout
        self._stderr = stderr if stderr is not None else sys.stderr
        self._secrets = environment_secrets()
        self._out = Console(
            file=self._stdout,
            no_color=no_color,
            highlight=False,
            markup=False,
            soft_wrap=True,
        )
        self._err = Console(
            file=self._stderr,
            no_color=no_color,
            highlight=False,
            markup=False,
            soft_wrap=True,
        )

    def human(self, message: str = "") -> None:
        """Write one human-readable line to stdout."""

        self._out.print(self._scrub(message), markup=False, highlight=False, soft_wrap=True)

    def table(self, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
        """Render a simple table on stdout."""

        table = Table(show_header=True, header_style="bold", box=None)
        for header in headers:
            table.add_column(self._scrub(header))
        for row in rows:
            table.add_row(*(self._scrub(cell) for cell in row))
        self._out.print(table)

    def result(self, data: object) -> None:
        """Emit a successful result (single JSON object in JSON mode)."""

        if self.json_output:
            self._write_json({"ok": True, "data": data})
            return
        if isinstance(data, str):
            self.human(data)
        else:
            self.human(json.dumps(data, ensure_ascii=False, indent=2, default=str))

    def error(
        self,
        message: str,
        *,
        code: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """Emit an error (JSON object on stdout, or a red line on stderr)."""

        if self.json_output:
            self._write_json(
                {
                    "ok": False,
                    "error": {
                        "code": code or "internal_error",
                        "message": self._scrub(message),
                        "request_id": self._scrub(request_id or "") or None,
                    },
                }
            )
            return
        self._err.print(
            self._scrub(message),
            markup=False,
            highlight=False,
            style="red",
            soft_wrap=True,
        )
        if request_id:
            self._err.print(
                f"request id: {self._scrub(request_id)}",
                markup=False,
                highlight=False,
                style="dim",
                soft_wrap=True,
            )

    def warning(self, message: str) -> None:
        """Write a non-fatal diagnostic to stderr (never to stdout)."""

        self._err.print(
            self._scrub(message),
            markup=False,
            highlight=False,
            style="yellow",
            soft_wrap=True,
        )

    def _scrub(self, text: str) -> str:
        return redact(text, self._secrets)

    def _write_json(self, payload: Mapping[str, Any]) -> None:
        self._stdout.write(self._scrub(json.dumps(payload, ensure_ascii=False)) + "\n")
        self._stdout.flush()
