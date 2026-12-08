"""Embedded lifespan behaviour: in-memory SQLite is rejected (audit finding M2)."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from orbit.api.app import create_app
from orbit.core.config import Settings
from orbit.core.instance import UnsupportedDatabaseError


def test_in_memory_database_is_rejected_at_startup(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        log_level="WARNING",
        log_json=False,
        cors_origins=[],
        database_url="sqlite+aiosqlite:///:memory:",
    )
    app = create_app(settings)
    with pytest.raises(UnsupportedDatabaseError, match="in-memory"), TestClient(app):
        pass  # pragma: no cover - startup must fail before serving
