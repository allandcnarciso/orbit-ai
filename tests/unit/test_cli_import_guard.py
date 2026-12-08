"""Import-guard: the CLI must stay a client and never reach backend internals."""

from __future__ import annotations

import ast
from pathlib import Path

import orbit.cli

FORBIDDEN_PREFIXES = (
    "orbit.storage",
    "orbit.conversations",
    "orbit.chat",
    "orbit.api.routes",
    "orbit.api.app",
)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def test_cli_package_does_not_import_backend_internals() -> None:
    root = Path(orbit.cli.__file__).parent
    offenders: list[str] = []
    for path in sorted(root.rglob("*.py")):
        for module in _imported_modules(path):
            if module.startswith(FORBIDDEN_PREFIXES):
                offenders.append(f"{path.relative_to(root)} -> {module}")
    assert offenders == []


def test_cli_package_does_not_touch_sqlite_or_orm() -> None:
    root = Path(orbit.cli.__file__).parent
    forbidden_fragments = ("sqlalchemy", "alembic", "aiosqlite")
    offenders: list[str] = []
    for path in sorted(root.rglob("*.py")):
        for module in _imported_modules(path):
            if any(module.startswith(fragment) for fragment in forbidden_fragments):
                offenders.append(f"{path.relative_to(root)} -> {module}")
    assert offenders == []
