"""Bootstrap ordering and real-process concurrency tests (ADR-023 §6, §9).

Synchronisation is deterministic: children announce HELD/BUSY on stdout and
block on stdin until the test releases them — no fixed sleeps.
"""

from __future__ import annotations

import select
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from orbit.core.bootstrap import run_server
from orbit.core.config import Settings
from orbit.core.instance import LifetimeLock, LockUnavailable, lifetime_lock_path

REPO_ROOT = Path(__file__).resolve().parents[2]

HOLDER_SCRIPT = textwrap.dedent(
    """
    import sys
    from pathlib import Path

    from orbit.core.config import Settings
    from orbit.core.instance import LifetimeLock, lifetime_lock_path

    data = Path(sys.argv[1])
    settings = Settings(
        _env_file=None,
        env="test",
        data_dir=data,
        log_dir=data / "logs",
        log_level="WARNING",
        log_json=False,
        cors_origins=[],
    )
    lock = LifetimeLock(lifetime_lock_path(settings))
    try:
        lock.acquire()
    except Exception:
        print("BUSY", flush=True)
        sys.exit(2)
    print("HELD", flush=True)
    sys.stdin.readline()
    lock.release()
    """
)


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


def _holder_script(tmp_path: Path) -> Path:
    script = tmp_path / "hold_lock.py"
    script.write_text(HOLDER_SCRIPT, encoding="utf-8")
    return script


def _start(script: Path, data_dir: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(  # noqa: S603 - fixed argv, repo-local script
        [sys.executable, str(script), str(data_dir)],
        cwd=REPO_ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _line(process: subprocess.Popen[str], timeout: float = 10.0) -> str:
    assert process.stdout is not None
    ready, _, _ = select.select([process.stdout], [], [], timeout)
    assert ready, "timed out waiting for the child to announce its state"
    return process.stdout.readline().strip()


def _release(process: subprocess.Popen[str]) -> None:
    assert process.stdin is not None
    process.stdin.write("\n")
    process.stdin.flush()


def test_run_server_takes_the_lock_before_create_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    observed: dict[str, bool] = {}

    def fake_create_app(*_args: object, **_kwargs: object) -> object:
        probe = LifetimeLock(lifetime_lock_path(settings))
        try:
            probe.acquire()
        except LockUnavailable:
            observed["locked"] = True
        else:
            probe.release()
            observed["locked"] = False
        return object()

    monkeypatch.setattr("orbit.core.bootstrap.create_app", fake_create_app)
    monkeypatch.setattr("orbit.core.bootstrap.uvicorn.run", lambda *a, **k: None)
    run_server(settings)
    assert observed["locked"] is True
    # Released after uvicorn returns.
    LifetimeLock(lifetime_lock_path(settings)).acquire()


def test_second_process_is_refused(tmp_path: Path) -> None:
    script = _holder_script(tmp_path)
    data = tmp_path / "data"
    holder = _start(script, data)
    try:
        assert _line(holder) == "HELD"
        second = _start(script, data)
        assert _line(second) == "BUSY"
        assert second.wait(timeout=10) == 2
    finally:
        _release(holder)
        assert holder.wait(timeout=10) == 0


def test_crash_releases_the_lock(tmp_path: Path) -> None:
    script = _holder_script(tmp_path)
    data = tmp_path / "data"
    holder = _start(script, data)
    assert _line(holder) == "HELD"
    holder.kill()
    holder.wait(timeout=10)

    after = _start(script, data)
    try:
        assert _line(after) == "HELD"
    finally:
        _release(after)
        assert after.wait(timeout=10) == 0


def test_simultaneous_start_only_one_holds(tmp_path: Path) -> None:
    script = _holder_script(tmp_path)
    data = tmp_path / "data"
    processes = [_start(script, data) for _ in range(4)]
    outcomes = [_line(process) for process in processes]
    assert sorted(outcomes) == ["BUSY", "BUSY", "BUSY", "HELD"]
    holder = processes[outcomes.index("HELD")]
    _release(holder)
    codes = [process.wait(timeout=15) for process in processes]
    assert sorted(codes) == [0, 2, 2, 2]


def test_distinct_data_dirs_share_the_database_lock(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o700)
    url = f"sqlite+aiosqlite:///{shared}/orbit.db"
    first = _settings(tmp_path / "a", database_url=url)
    second = _settings(tmp_path / "b", database_url=url)
    assert lifetime_lock_path(first) == lifetime_lock_path(second)
    lock = LifetimeLock(lifetime_lock_path(first))
    lock.acquire()
    try:
        with pytest.raises(LockUnavailable):
            LifetimeLock(lifetime_lock_path(second)).acquire()
    finally:
        lock.release()
