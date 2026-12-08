"""Regression tests for operational exit codes of ``python -m orbit``."""

from __future__ import annotations

from pathlib import Path

import pytest

import orbit.__main__ as entry
from orbit.core.config import Settings
from orbit.core.instance import (
    InvalidInstanceIdError,
    LockError,
    LockUnavailable,
    UnsupportedDatabaseError,
)


def _exit_for(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> int:
    def boom(*_args: object) -> None:
        raise error

    monkeypatch.setattr(entry, "run_server", boom)
    with pytest.raises(SystemExit) as excinfo:
        entry.main()
    code = excinfo.value.code
    assert isinstance(code, int)
    return code


def test_lock_conflict_exits_75_without_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _exit_for(monkeypatch, LockUnavailable("another server holds the lock"))
    assert code == 75
    captured = capsys.readouterr()
    assert "another server already serves this database" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""


def test_unsafe_lock_exits_78(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _exit_for(monkeypatch, LockError("lock file is not regular"))
    assert code == 78
    captured = capsys.readouterr()
    assert "unsafe lock file" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize(
    "error",
    [
        UnsupportedDatabaseError("in-memory SQLite is not supported"),
        InvalidInstanceIdError("ORBIT_INSTANCE_ID is not a valid UUID"),
    ],
)
def test_configuration_errors_exit_78(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: BaseException,
) -> None:
    code = _exit_for(monkeypatch, error)
    assert code == 78
    captured = capsys.readouterr()
    assert "configuration error" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("timeout", ["nan", "inf", "-inf", "1e400", "-1", "1&timeout=2"])
def test_invalid_timeout_exits_78_before_creating_anything(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    timeout: str,
) -> None:
    settings = Settings(
        _env_file=None,
        env="test",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        log_level="WARNING",
        log_json=False,
        cors_origins=[],
        database_url=f"sqlite+aiosqlite:///{tmp_path}/data/orbit.db?timeout={timeout}",
    )
    monkeypatch.setattr(entry, "get_settings", lambda: settings)
    with pytest.raises(SystemExit) as excinfo:
        entry.main()
    assert excinfo.value.code == 78
    captured = capsys.readouterr()
    assert "configuration error" in captured.err
    assert "Traceback" not in captured.err
    # Nothing was created: no data directory, database or lock file.
    assert not (tmp_path / "data").exists()
