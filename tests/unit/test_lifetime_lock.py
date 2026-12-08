"""Unit tests for the lifetime lock hardening (ADR-023 §5, §14)."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from orbit.core.instance import LifetimeLock, LockError, LockUnavailable


def _lock(tmp_path: Path) -> LifetimeLock:
    return LifetimeLock(tmp_path / ".orbit.orbit.db.server.lock")


def test_acquire_and_release_keeps_the_file(tmp_path: Path) -> None:
    lock = _lock(tmp_path)
    lock.acquire()
    try:
        assert lock.held
        assert lock.path.exists()
        assert stat.S_IMODE(lock.path.stat().st_mode) == 0o600
    finally:
        lock.release()
    assert not lock.held
    assert lock.path.exists()  # never deleted
    lock.acquire()
    lock.release()


def test_second_holder_is_refused(tmp_path: Path) -> None:
    first = _lock(tmp_path)
    second = _lock(tmp_path)
    first.acquire()
    try:
        with pytest.raises(LockUnavailable):
            second.acquire()
    finally:
        first.release()
    second.acquire()
    second.release()


def test_symlinked_lock_path_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.touch()
    link = tmp_path / ".orbit.orbit.db.server.lock"
    link.symlink_to(target)
    with pytest.raises(LockError):
        LifetimeLock(link).acquire()


def test_world_readable_lock_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".orbit.orbit.db.server.lock"
    path.touch()
    path.chmod(0o644)
    with pytest.raises(LockError):
        LifetimeLock(path).acquire()


def test_hardlinked_lock_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".orbit.orbit.db.server.lock"
    path.touch()
    path.chmod(0o600)
    os.link(path, tmp_path / "second-link")
    with pytest.raises(LockError):
        LifetimeLock(path).acquire()


def test_foreign_owner_check_uses_current_uid(tmp_path: Path) -> None:
    path = tmp_path / ".orbit.orbit.db.server.lock"
    lock = LifetimeLock(path)
    lock.acquire()
    try:
        assert path.stat().st_uid == os.getuid()
    finally:
        lock.release()


def test_directory_lock_path_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".orbit.orbit.db.server.lock"
    path.mkdir()
    with pytest.raises(LockError):
        LifetimeLock(path).acquire()


def test_platform_without_fcntl_refuses_to_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("orbit.core.instance.fcntl", None)
    with pytest.raises(LockError, match="not supported"):
        _lock(tmp_path).acquire()


def test_group_writable_lock_directory_is_rejected(tmp_path: Path) -> None:
    unsafe = tmp_path / "unsafe"
    unsafe.mkdir()
    unsafe.chmod(0o777)
    with pytest.raises(LockError, match="group/world writable"):
        LifetimeLock(unsafe / ".orbit.orbit.db.server.lock").acquire()
