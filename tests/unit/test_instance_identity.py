"""Unit tests for canonical database and instance identity (ADR-023 §1–3)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from orbit.core.config import Settings
from orbit.core.instance import (
    InvalidInstanceIdError,
    UnsupportedDatabaseError,
    canonical_database_path,
    canonical_database_url,
    create_instance,
    database_identity,
    ensure_supported_database,
    lifetime_lock_path,
    resolve_instance_id,
    short_database_identity,
)
from orbit.storage.db import _resolved_database_url, create_engine, run_migrations


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "env": "test",
        "data_dir": tmp_path / "data",
        "log_dir": tmp_path / "logs",
        "log_level": "WARNING",
        "log_json": False,
        "cors_origins": [],
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


def test_identity_is_stable_before_and_after_creation(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    before = database_identity(settings)
    (tmp_path / "data").mkdir(mode=0o700)
    (tmp_path / "data" / "orbit.db").touch()
    assert database_identity(settings) == before
    assert len(before) == 64
    int(before, 16)  # hexadecimal


def test_relative_segments_collapse(tmp_path: Path) -> None:
    direct = _settings(tmp_path)
    (tmp_path / "data").mkdir(mode=0o700)
    tricky = _settings(
        tmp_path,
        data_dir=tmp_path / "data",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/data/../data/orbit.db",
    )
    assert canonical_database_path(tricky) == canonical_database_path(direct)
    assert database_identity(tricky) == database_identity(direct)


def test_symlinked_directory_resolves_to_one_identity(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    via_real = _settings(tmp_path, data_dir=real)
    via_link = _settings(tmp_path, data_dir=link)
    assert canonical_database_path(via_link) == canonical_database_path(via_real)
    assert lifetime_lock_path(via_link) == lifetime_lock_path(via_real)


def test_symlinked_database_file_resolves(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    target = data / "real.db"
    target.touch()
    alias = data / "alias.db"
    alias.symlink_to(target)
    settings = _settings(
        tmp_path,
        data_dir=data,
        database_url=f"sqlite+aiosqlite:///{alias}",
    )
    canonical = _settings(
        tmp_path,
        data_dir=data,
        database_url=f"sqlite+aiosqlite:///{target}",
    )
    assert canonical_database_path(settings) == canonical_database_path(canonical)
    assert database_identity(settings) == database_identity(canonical)


def test_hardlinked_database_is_rejected(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    primary = data / "orbit.db"
    primary.touch()
    os.link(primary, data / "copy.db")
    settings = _settings(tmp_path, data_dir=data)
    with pytest.raises(UnsupportedDatabaseError):
        ensure_supported_database(settings)
    with pytest.raises(UnsupportedDatabaseError):
        database_identity(settings)


def test_memory_database_is_not_supported(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url="sqlite+aiosqlite:///:memory:")
    with pytest.raises(UnsupportedDatabaseError):
        canonical_database_url(settings)
    with pytest.raises(UnsupportedDatabaseError):
        database_identity(settings)


def test_non_sqlite_database_is_not_supported(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url="postgresql+asyncpg://user:pw@db/orbit")
    with pytest.raises(UnsupportedDatabaseError):
        canonical_database_url(settings)


def test_engine_opens_the_canonical_path(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    engine: AsyncEngine = create_engine(_settings(tmp_path, data_dir=link))
    assert Path(str(engine.url.database)) == real.resolve() / "orbit.db"
    engine.sync_engine.dispose()


def test_valid_instance_id_is_normalised(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = "6F1E1B7C-0B7B-4C1F-9A0E-1B2C3D4E5F60"
    assert resolve_instance_id(raw) == raw.lower()


def test_invalid_instance_id_is_rejected() -> None:
    for raw in ("not-a-uuid", "   ", ""):
        with pytest.raises(InvalidInstanceIdError) as excinfo:
            resolve_instance_id(raw)
        assert "not-a-uuid" not in str(excinfo.value)
        assert "   " not in str(excinfo.value)
    assert str(uuid.UUID(resolve_instance_id(None)))


def test_empty_environment_instance_id_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORBIT_INSTANCE_ID", "")
    with pytest.raises(InvalidInstanceIdError):
        create_instance(_settings(tmp_path))


def test_invalid_environment_instance_id_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORBIT_INSTANCE_ID", "definitely-not-a-uuid")
    with pytest.raises(InvalidInstanceIdError):
        create_instance(_settings(tmp_path))


def test_synchronous_sqlite_driver_is_rejected(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url=f"sqlite:///{tmp_path}/data/orbit.db")
    with pytest.raises(UnsupportedDatabaseError, match="sqlite\\+aiosqlite"):
        canonical_database_url(settings)
    with pytest.raises(UnsupportedDatabaseError, match="sqlite\\+aiosqlite"):
        create_engine(settings)


def test_in_memory_engine_is_rejected_with_a_clear_error(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url="sqlite+aiosqlite:///:memory:")
    with pytest.raises(UnsupportedDatabaseError, match="in-memory"):
        create_engine(settings)


def test_canonical_url_preserves_driver_and_timeout_only(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    settings = _settings(
        tmp_path,
        data_dir=data,
        database_url=f"sqlite+aiosqlite:///{data}/orbit.db?timeout=7",
    )
    canonical = canonical_database_url(settings)
    url = make_url(canonical)
    assert url.drivername == "sqlite+aiosqlite"
    assert url.database == str((data / "orbit.db").resolve())
    assert url.query.get("timeout") == "7"


@pytest.mark.parametrize(
    "suffix",
    [
        "?timeout=abc",
        "?timeout=-1",
        "?timeout=nan",
        "?timeout=NaN",
        "?timeout=inf",
        "?timeout=+inf",
        "?timeout=-inf",
        "?timeout=Infinity",
        "?timeout=1e400",
        "?timeout=2147483.648",
        "?timeout=1&timeout=2",
    ],
)
def test_invalid_timeouts_are_rejected(tmp_path: Path, suffix: str) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    settings = _settings(
        tmp_path,
        data_dir=data,
        database_url=f"sqlite+aiosqlite:///{data}/orbit.db{suffix}",
    )
    with pytest.raises(UnsupportedDatabaseError):
        canonical_database_url(settings)
    with pytest.raises(UnsupportedDatabaseError):
        create_engine(settings)


@pytest.mark.parametrize("value", ["0", "7", "30.5", "2147483.647"])
def test_finite_timeouts_are_accepted(tmp_path: Path, value: str) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    settings = _settings(
        tmp_path,
        data_dir=data,
        database_url=f"sqlite+aiosqlite:///{data}/orbit.db?timeout={value}",
    )
    canonical = canonical_database_url(settings)
    assert make_url(canonical).query.get("timeout") == value


@pytest.mark.parametrize(
    "instance_id",
    [
        "6f1e1b7c-0b7b-1c1f-9a0e-1b2c3d4e5f60",  # version 1
        "6f1e1b7c-0b7b-3c1f-9a0e-1b2c3d4e5f60",  # version 3
        "6f1e1b7c-0b7b-5c1f-9a0e-1b2c3d4e5f60",  # version 5
    ],
)
def test_non_v4_instance_ids_are_rejected(instance_id: str) -> None:
    with pytest.raises(InvalidInstanceIdError, match="UUIDv4"):
        resolve_instance_id(instance_id)


def test_v4_instance_id_is_accepted() -> None:
    v4 = "6f1e1b7c-0b7b-4c1f-9a0e-1b2c3d4e5f60"
    assert resolve_instance_id(v4) == v4


@pytest.mark.parametrize(
    "suffix",
    [
        "?uri=true",
        "?nolock=1",
        "?immutable=1",
        "?vfs=unix-dotfile",
        "?mode=memory",
        "?cache=shared",
        "?unknown=1",
    ],
)
def test_unsafe_sqlite_parameters_are_rejected(tmp_path: Path, suffix: str) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    settings = _settings(
        tmp_path,
        data_dir=data,
        database_url=f"sqlite+aiosqlite:///{data}/orbit.db{suffix}",
    )
    with pytest.raises(UnsupportedDatabaseError):
        canonical_database_url(settings)
    with pytest.raises(UnsupportedDatabaseError):
        create_engine(settings)


@pytest.mark.parametrize(
    "database",
    ["file:memdb1", "file:/tmp/x.db", "FILE:/tmp/x.db"],
)
def test_uri_filenames_are_rejected(tmp_path: Path, database: str) -> None:
    settings = _settings(
        tmp_path,
        database_url=f"sqlite+aiosqlite:///{database}?uri=true",
    )
    with pytest.raises(UnsupportedDatabaseError):
        canonical_database_url(settings)


@pytest.mark.parametrize("fs_type", ["nfs4", "cifs", "fuse.sshfs", "weirdfs"])
def test_network_and_unverifiable_filesystems_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fs_type: str
) -> None:
    monkeypatch.setattr("orbit.core.instance.filesystem_type", lambda _path: fs_type)
    with pytest.raises(UnsupportedDatabaseError):
        database_identity(_settings(tmp_path))


def test_unknown_filesystem_type_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("orbit.core.instance.filesystem_type", lambda _path: None)
    with pytest.raises(UnsupportedDatabaseError, match="cannot verify"):
        database_identity(_settings(tmp_path))


def test_local_filesystem_is_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("orbit.core.instance.filesystem_type", lambda _path: "ext4")
    assert len(database_identity(_settings(tmp_path))) == 64


def test_group_writable_database_directory_is_rejected(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o777)
    data.chmod(0o777)
    with pytest.raises(UnsupportedDatabaseError, match="group/world writable"):
        database_identity(_settings(tmp_path, data_dir=data))


def test_lock_engine_and_migrations_share_the_canonical_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    settings = _settings(tmp_path, data_dir=data)
    canonical = canonical_database_url(settings)
    assert canonical == _resolved_database_url(settings)
    assert lifetime_lock_path(settings).parent == canonical_database_path(settings).parent

    captured: dict[str, str] = {}

    def fake_upgrade(config: Any, revision: str) -> None:
        captured["url"] = config.get_main_option("sqlalchemy.url") or ""

    monkeypatch.setattr("orbit.storage.db.command.upgrade", fake_upgrade)
    run_migrations(settings)
    assert captured["url"].replace("%%", "%") == canonical


def test_create_instance_prefers_environment_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORBIT_INSTANCE_ID", "6f1e1b7c-0b7b-4c1f-9a0e-1b2c3d4e5f60")
    instance = create_instance(_settings(tmp_path))
    assert instance.instance_id == "6f1e1b7c-0b7b-4c1f-9a0e-1b2c3d4e5f60"
    assert instance.database_identity == database_identity(_settings(tmp_path))
    assert instance.pid == os.getpid()


def test_embedded_instance_tolerates_unsupported_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path, database_url="sqlite+aiosqlite:///:memory:")
    instance = create_instance(settings, require_supported=False)
    assert instance.database_identity == ""
    assert str(uuid.UUID(instance.instance_id)) == instance.instance_id


def test_short_identity_is_presentation_only(tmp_path: Path) -> None:
    identity = database_identity(_settings(tmp_path))
    short = short_database_identity(identity)
    assert len(short) == 12
    assert identity.startswith(short)
