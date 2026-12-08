"""``orbit doctor``: local read-only diagnosis plus backend reachability.

Doctor never opens the SQLite database, never writes files and never prints
secrets. Paths are reported as **CLI configuration** (this process' settings),
which may differ from the running server's environment; the backend row is the
only one that describes the server.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import typer

from orbit.cli.commands import context_from, message_for
from orbit.cli.context import CliContext
from orbit.cli.errors import ApiError, ExitCode


@dataclass(frozen=True, slots=True)
class Check:
    """One diagnosis row.

    ``scope`` is ``"cli"`` for values read from this process' settings and
    ``"server"`` for values reported by the running backend.
    """

    label_key: str
    ok: bool
    state_key: str
    detail: str
    scope: str


def local_checks(context: CliContext) -> list[Check]:
    """Inspect the CLI's directories and URL without touching the database."""

    settings = context.settings
    checks: list[Check] = []
    for label_key, directory in (
        ("doctor.data_dir", settings.data_dir),
        ("doctor.log_dir", settings.log_dir),
    ):
        exists = directory.exists()
        writable = exists and os.access(directory, os.W_OK)
        if writable:
            state = "check.ok"
        elif exists:
            state = "check.unwritable"
        else:
            state = "check.missing"
        checks.append(Check(label_key, writable, state, str(directory), "cli"))
    database = settings.database_path
    exists_db = database.exists()
    checks.append(
        Check(
            "doctor.database",
            exists_db,
            "check.ok" if exists_db else "check.missing",
            str(database),
            "cli",
        )
    )
    checks.append(Check("doctor.url", True, "check.ok", context.base_url, "cli"))
    return checks


def backend_check(context: CliContext) -> Check:
    """Probe the backend health and identity without mutating anything."""

    api = context.client()
    try:
        health = api.health()
        info = api.system_info()
    except ApiError as exc:
        return Check(
            "doctor.backend", False, "status.unreachable", message_for(context, exc), "server"
        )
    ok = health.get("status") == "ok"
    detail = f"{info.get('name', '')} {info.get('version', '')} ({info.get('api_version', '')})"
    return Check("doctor.backend", ok, "check.ok" if ok else "check.fail", detail.strip(), "server")


def run_doctor(context: CliContext) -> int:
    """Run all checks, render the report and return the exit code."""

    checks = [*local_checks(context), backend_check(context)]
    backend = checks[-1]
    if context.output.json_output:
        context.output.result(
            [
                {
                    "check": check.label_key,
                    "scope": check.scope,
                    "ok": check.ok,
                    "state": check.state_key,
                    "detail": check.detail,
                }
                for check in checks
            ]
        )
    else:
        translator = context.translator
        rows = [
            [translator.t(check.label_key), translator.t(check.state_key), check.detail]
            for check in checks
        ]
        context.output.table(
            [
                translator.t("table.check"),
                translator.t("table.result"),
                translator.t("table.detail"),
            ],
            rows,
        )
    failures = [check for check in checks if not check.ok]
    if not failures:
        return int(ExitCode.OK)
    if backend in failures:
        return int(ExitCode.BACKEND)
    return int(ExitCode.INTERNAL)


def doctor_command(ctx: typer.Context) -> None:
    """Diagnose the CLI configuration and the backend (read-only)."""

    raise typer.Exit(code=run_doctor(context_from(ctx)))
