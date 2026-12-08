"""Canonical database identity, instance identity and the lifetime lock (ADR-023).

Everything here is library code shared by the API factory and the server
bootstrap. It never imports the CLI: the backend must not depend on it.

Platform and filesystem scope (ADR-023 §14–15):

* The lifetime lock uses ``fcntl.flock`` and ``/proc`` and therefore only works
  on POSIX systems. On Windows ``fcntl`` is unavailable and ``LifetimeLock``
  refuses to start a managed server; Windows support is designed, not
  implemented, and no guarantee is claimed.
* Network filesystems (NFS, CIFS, FUSE network mounts) are rejected: the
  lifetime lock relies on advisory locking, which those filesystems do not
  provide reliably. Detection is conservative and Linux-only (``/proc``
  mountinfo); if the filesystem type cannot be identified, the database is
  treated as unverifiable and start is refused.

Stop prerequisites (future M4-CLI.3.5): before signalling anything, the CLI
must validate the *complete* process identity — pid, start ticks and executable
path must all be present and match the record (an empty value is a mismatch,
not a match). This module only reads those values; it never signals.

Relative database URLs (for example ``sqlite+aiosqlite:///./orbit.db``) are
resolved against the process working directory. Documentation must state that
a relative URL only keeps a stable identity when the server always starts from
the same directory; absolute paths are recommended.
"""

from __future__ import annotations

import hashlib
import math
import os
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from sqlalchemy.engine import URL, make_url

from orbit.core.config import Settings

LOCK_SUFFIX: Final = ".server.lock"
_PERMISSION_MASK: Final = 0o077
_WRITE_BITS_FOR_OTHERS: Final = 0o022

#: Only connection options that cannot change which database is opened.
ALLOWED_SQLITE_QUERY_KEYS: Final = frozenset({"timeout"})

#: SQLite's busy timeout is expressed in milliseconds internally; a 32-bit
#: signed millisecond count is the largest value it can represent.
MAX_SQLITE_TIMEOUT_SECONDS: Final = 2_147_483.647

_LOCAL_FILESYSTEMS: Final = frozenset(
    {
        "ext2",
        "ext3",
        "ext4",
        "xfs",
        "btrfs",
        "f2fs",
        "jfs",
        "reiserfs",
        "zfs",
        "tmpfs",
        "ramfs",
        "overlay",
        "vfat",
        "exfat",
        "ntfs",
        "ntfs3",
        "fuseblk",
        "hfs",
        "hfsplus",
        "apfs",
        "ubifs",
        "erofs",
        "squashfs",
    }
)

_NETWORK_FILESYSTEMS: Final = frozenset(
    {
        "nfs",
        "nfs4",
        "cifs",
        "smb3",
        "smbfs",
        "afs",
        "9p",
        "davfs",
        "glusterfs",
        "ceph",
        "lustre",
        "gpfs",
        "beegfs",
        "sshfs",
        "fuse.sshfs",
        "fuse.rclone",
        "fuse.s3fs",
        "fuse.glusterfs",
        "fuse.ceph",
    }
)

try:  # POSIX-only; the lock is refused elsewhere until a Windows design exists.
    import fcntl
except ImportError:  # pragma: no cover - exercised on Windows builds
    fcntl = None  # type: ignore[assignment]


class UnsupportedDatabaseError(RuntimeError):
    """Raised when the database cannot be given a verifiable identity."""


class InvalidInstanceIdError(ValueError):
    """Raised when ``ORBIT_INSTANCE_ID`` is set but is not a valid UUID."""


class LockError(RuntimeError):
    """Raised when a lock file is unsafe or cannot be used."""


class LockUnavailable(LockError):
    """Raised when another process already holds the lifetime lock."""


def _unescape_mountinfo(value: str) -> str:
    """Decode the octal escapes used by /proc/self/mountinfo."""

    for escape, character in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        value = value.replace(escape, character)
    return value


def filesystem_type(path: Path) -> str | None:
    """Return the mounted filesystem type for ``path`` (Linux), or ``None``.

    The longest matching mount point wins. ``None`` means the type could not be
    determined, which is treated as unverifiable by the caller.
    """

    mountinfo = Path("/proc/self/mountinfo")
    if not mountinfo.exists():  # pragma: no cover - non-Linux
        return None
    try:
        lines = mountinfo.read_text(encoding="utf-8").splitlines()
    except OSError:  # pragma: no cover - defensive
        return None
    target = str(path)
    best: tuple[int, str] | None = None
    for line in lines:
        before, _, after = line.partition(" - ")
        fields = before.split()
        trailing = after.split()
        if len(fields) < 5 or not trailing:
            continue
        mount_point = _unescape_mountinfo(fields[4])
        prefix = mount_point.rstrip("/")
        if (target == mount_point or target.startswith(prefix + "/")) and (
            best is None or len(mount_point) > best[0]
        ):
            best = (len(mount_point), trailing[0])
    return best[1] if best is not None else None


def _existing_ancestor(path: Path) -> Path:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def ensure_local_filesystem(path: Path) -> None:
    """Reject network or unverifiable filesystems for a lifecycle-owned database."""

    fs_type = filesystem_type(_existing_ancestor(path))
    if fs_type is None:
        raise UnsupportedDatabaseError(
            "cannot verify the database filesystem type; a local Linux filesystem is required"
        )
    if fs_type in _NETWORK_FILESYSTEMS:
        raise UnsupportedDatabaseError(
            f"network filesystems are not supported for the managed database (found {fs_type!r})"
        )
    if fs_type not in _LOCAL_FILESYSTEMS:
        raise UnsupportedDatabaseError(
            f"unverifiable filesystem type {fs_type!r}; use a local Linux filesystem"
        )


def _validate_sqlite_target(url: URL) -> None:
    """Reject SQLite URL shapes whose opened database cannot be guaranteed.

    ``uri=true``, ``file:`` names, ``mode=``, ``nolock``, ``immutable``, ``vfs``
    and any unknown option can change which database is opened or disable the
    locking the identity relies on; only ``timeout`` is allowed.
    """

    database = url.database
    if not database:
        raise UnsupportedDatabaseError("SQLite URL has no database path")
    if database == ":memory:":
        raise UnsupportedDatabaseError("in-memory databases have no verifiable identity")
    if database.lower().startswith("file:"):
        raise UnsupportedDatabaseError(
            "SQLite URI filenames ('file:') are not supported; use a plain filesystem path"
        )
    unknown = sorted(set(url.query) - ALLOWED_SQLITE_QUERY_KEYS)
    if unknown:
        raise UnsupportedDatabaseError(
            "unsupported SQLite URL parameter(s): "
            + ", ".join(unknown)
            + " (only 'timeout' is allowed)"
        )
    raw_timeout = url.query.get("timeout")
    if raw_timeout is not None:
        if isinstance(raw_timeout, tuple):
            raise UnsupportedDatabaseError(
                "the SQLite 'timeout' parameter must be provided only once"
            )
        try:
            seconds = float(raw_timeout)
        except (TypeError, ValueError) as exc:
            raise UnsupportedDatabaseError(
                "the SQLite 'timeout' parameter must be a number"
            ) from exc
        if not math.isfinite(seconds):
            raise UnsupportedDatabaseError("the SQLite 'timeout' parameter must be a finite number")
        if seconds < 0:
            raise UnsupportedDatabaseError("the SQLite 'timeout' parameter must be >= 0")
        if seconds > MAX_SQLITE_TIMEOUT_SECONDS:
            raise UnsupportedDatabaseError(
                f"the SQLite 'timeout' parameter must be <= {MAX_SQLITE_TIMEOUT_SECONDS} seconds"
            )


def _validate_directory_safety(path: Path, *, role: str) -> None:
    """Refuse a directory that others could write to (no permission changes)."""

    if not path.exists():
        return
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise UnsupportedDatabaseError(f"{role} is not a directory: {path}")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        raise UnsupportedDatabaseError(f"{role} is not owned by the current user: {path}")
    if stat.S_IMODE(info.st_mode) & _WRITE_BITS_FOR_OTHERS:
        raise UnsupportedDatabaseError(f"{role} must not be group/world writable: {path}")


def validate_async_driver(settings: Settings) -> None:
    """Reject SQLite URLs that would select the synchronous driver.

    ``sqlite:///`` makes SQLAlchemy load ``pysqlite``, which the async engine
    cannot use and which fails late inside the lifespan. Failing here turns an
    opaque runtime error into an actionable configuration error.
    """

    url = make_url(settings.resolved_database_url)
    if url.get_backend_name() != "sqlite":
        return
    if url.drivername != "sqlite+aiosqlite":
        raise UnsupportedDatabaseError(
            f"SQLite URLs must use the async driver 'sqlite+aiosqlite://' (got {url.drivername!r})"
        )


def validate_engine_database(settings: Settings) -> None:
    """Validate the URL the async engine will actually open.

    In-memory SQLite gives every connection its own database, so the Alembic
    migrations applied on one connection are invisible to the others; the
    lifespan would fail later with "no such table". The server therefore
    requires a file-backed database and says so up front.
    """

    validate_async_driver(settings)
    url = make_url(settings.resolved_database_url)
    if url.get_backend_name() == "sqlite" and url.database in (None, "", ":memory:"):
        raise UnsupportedDatabaseError(
            "in-memory SQLite is not supported by the server lifespan; use a file-backed database"
        )
    # Query-shape and filesystem checks apply to the engine as well, so the
    # opened database is always the one the lock protects.
    canonical_database_url(settings)


def canonical_database_url(settings: Settings) -> str:
    """Return the database URL with a fully resolved local file path."""

    url = make_url(settings.resolved_database_url)
    if url.get_backend_name() != "sqlite":
        raise UnsupportedDatabaseError(
            f"only local SQLite databases are supported (got {url.get_backend_name()})"
        )
    if url.drivername != "sqlite+aiosqlite":
        raise UnsupportedDatabaseError(
            f"SQLite URLs must use the async driver 'sqlite+aiosqlite://' (got {url.drivername!r})"
        )
    _validate_sqlite_target(url)
    path = Path(url.database or "").expanduser().resolve(strict=False)
    ensure_local_filesystem(path)
    return url.set(database=str(path)).render_as_string(hide_password=False)


def canonical_database_path(settings: Settings) -> Path:
    """Return the resolved path of the file-backed SQLite database."""

    raw = make_url(canonical_database_url(settings)).database
    if raw is None:  # pragma: no cover - canonical_database_url already rejects this
        raise UnsupportedDatabaseError("database URL has no file path")
    return Path(raw)


def ensure_supported_database(settings: Settings) -> Path:
    """Validate that the database can be identified and locked (ADR-023 §2–3)."""

    path = canonical_database_path(settings)
    _validate_directory_safety(path.parent, role="database directory")
    if path.exists() and path.stat().st_nlink > 1:
        raise UnsupportedDatabaseError(f"hardlinked database files are not supported: {path}")
    return path


def database_identity(settings: Settings) -> str:
    """Return the full SHA-256 identity of the canonical database path."""

    path = ensure_supported_database(settings)
    return hashlib.sha256(str(path).encode("utf-8")).hexdigest()


def short_database_identity(identity: str) -> str:
    """Abbreviate an identity for presentation only."""

    return identity[:12]


def lifetime_lock_path(settings: Settings) -> Path:
    """Lock file next to the database, derived from the canonical identity."""

    path = canonical_database_path(settings)
    return path.parent / f".orbit.{path.name}{LOCK_SUFFIX}"


def resolve_instance_id(raw: str | None) -> str:
    """Return the provided UUID, or a new one only when none was supplied.

    ``None`` means the variable is absent and a fresh UUIDv4 is generated.
    Any provided value — including an empty or whitespace-only string — must be
    a valid UUID; otherwise the configuration is rejected. The value is never
    echoed in the error message (it may be arbitrary user input).
    """

    if raw is None:
        return str(uuid.uuid4())
    try:
        parsed = uuid.UUID(raw)
    except (ValueError, AttributeError, TypeError) as exc:
        raise InvalidInstanceIdError("ORBIT_INSTANCE_ID is not a valid UUID") from exc
    if parsed.version != 4:
        raise InvalidInstanceIdError("ORBIT_INSTANCE_ID must be a UUIDv4")
    return str(parsed)


def process_start_ticks(pid: int) -> int:
    """Read the process start time in clock ticks (Linux); 0 when unavailable."""

    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        fields = raw.rsplit(")", 1)[1].split()
        return int(fields[19])
    except (OSError, IndexError, ValueError):  # pragma: no cover - defensive
        return 0


def process_executable(pid: int) -> str:
    """Return the executable path for ``pid`` (Linux); empty when unavailable."""

    try:
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:  # pragma: no cover - defensive
        return ""


@dataclass(frozen=True, slots=True)
class ServerInstance:
    """Identity of one server run (ADR-023 §1)."""

    instance_id: str
    database_identity: str
    pid: int
    start_ticks: int
    executable: str


def create_instance(settings: Settings, *, require_supported: bool = True) -> ServerInstance:
    """Build the instance identity for this process.

    ``require_supported=False`` is used by embedded ``create_app`` usage (tests,
    ASGI transports), which is outside the exclusivity contract: an unsupported
    database yields an empty ``database_identity`` instead of failing.
    """

    if require_supported:
        identity = database_identity(settings)
    else:
        try:
            identity = database_identity(settings)
        except UnsupportedDatabaseError:
            identity = ""
    pid = os.getpid()
    return ServerInstance(
        instance_id=resolve_instance_id(os.environ.get("ORBIT_INSTANCE_ID")),
        database_identity=identity,
        pid=pid,
        start_ticks=process_start_ticks(pid),
        executable=process_executable(pid),
    )


def _validate_lock_fd(fd: int, path: Path) -> None:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        raise LockError(f"lock path is not a regular file: {path}")
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        raise LockError(f"lock file is not owned by the current user: {path}")
    if stat.S_IMODE(info.st_mode) & _PERMISSION_MASK:
        raise LockError(f"lock file must be 0600 (found {stat.S_IMODE(info.st_mode):o}): {path}")
    if info.st_nlink != 1:
        raise LockError(f"lock file must not be hardlinked: {path}")


class LifetimeLock:
    """Exclusive advisory lock held for the whole server lifetime (ADR-023 §5–6)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self) -> None:
        """Create/validate the lock file and take it, or raise."""

        if self._fd is not None:
            raise LockError("lock is already held by this object")
        if fcntl is None:  # pragma: no cover - Windows
            raise LockError("advisory locking is not supported on this platform")
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        info = parent.stat()
        if not stat.S_ISDIR(info.st_mode):
            raise LockError(f"lock directory is not a directory: {parent}")
        if hasattr(os, "getuid") and info.st_uid != os.getuid():
            raise LockError(f"lock directory is not owned by the current user: {parent}")
        if stat.S_IMODE(info.st_mode) & _WRITE_BITS_FOR_OTHERS:
            raise LockError(f"lock directory must not be group/world writable: {parent}")
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(self.path, flags, 0o600)
        except OSError as exc:
            raise LockError(f"cannot open lock file {self.path}: {exc.strerror}") from exc
        try:
            _validate_lock_fd(fd, self.path)
        except LockError:
            os.close(fd)
            raise
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(fd)
            raise LockUnavailable(f"another server holds {self.path}") from exc
        except OSError as exc:  # pragma: no cover - defensive
            os.close(fd)
            raise LockError(f"cannot lock {self.path}: {exc.strerror}") from exc
        self._fd = fd

    def release(self) -> None:
        """Release the lock; the file is never deleted (ADR-023 §5)."""

        if self._fd is None:
            return
        fd, self._fd = self._fd, None
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def __enter__(self) -> LifetimeLock:
        self.acquire()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()
