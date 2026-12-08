"""Integration tests: instance identity exposure on /system/info (ADR-023 §1)."""

from __future__ import annotations

import uuid
from pathlib import Path

import httpx
from starlette.testclient import TestClient

from orbit.api.app import create_app
from orbit.core.config import Settings
from orbit.core.instance import ServerInstance, database_identity


async def test_system_info_exposes_stable_instance_identity(
    client: httpx.AsyncClient, settings: Settings
) -> None:
    first = (await client.get("/api/v1/system/info")).json()
    second = (await client.get("/api/v1/system/info")).json()
    assert first["instance_id"] == second["instance_id"]
    assert str(uuid.UUID(first["instance_id"])) == first["instance_id"]
    assert first["database_identity"] == database_identity(settings)
    assert len(first["database_identity"]) == 64


def test_create_app_honours_a_supplied_instance(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        log_level="WARNING",
        log_json=False,
        cors_origins=[],
    )
    instance = ServerInstance(
        instance_id="11111111-1111-4111-8111-111111111111",
        database_identity="a" * 64,
        pid=4242,
        start_ticks=7,
        executable="/usr/bin/python3",
    )
    app = create_app(settings, instance=instance)
    with TestClient(app) as client:
        body = client.get("/api/v1/system/info").json()
    assert body["instance_id"] == instance.instance_id
    assert body["database_identity"] == instance.database_identity
    # Existing contract fields are untouched.
    assert body["name"] == "ORBIT AI"
    assert body["api_version"] == "v1"
