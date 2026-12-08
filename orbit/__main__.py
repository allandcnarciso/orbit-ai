"""Run the ORBIT AI API with ``python -m orbit`` (development entry point).

Operational failures are reported as a single line on stderr with a stable exit
code instead of a traceback:

* ``75`` (EX_TEMPFAIL) — another server already holds this database's lifetime
  lock (ADR-023 §2).
* ``78`` (EX_CONFIG) — unsupported database URL, invalid ``ORBIT_INSTANCE_ID``
  or an unsafe lock file.
"""

from __future__ import annotations

import sys

from orbit.core.bootstrap import run_server
from orbit.core.config import get_settings
from orbit.core.instance import (
    InvalidInstanceIdError,
    LockError,
    LockUnavailable,
    UnsupportedDatabaseError,
)

EXIT_LOCKED = 75
EXIT_CONFIG = 78


def main() -> None:
    try:
        run_server(get_settings())
    except LockUnavailable as exc:
        print(f"orbit: another server already serves this database: {exc}", file=sys.stderr)
        raise SystemExit(EXIT_LOCKED) from None
    except LockError as exc:
        print(f"orbit: unsafe lock file: {exc}", file=sys.stderr)
        raise SystemExit(EXIT_CONFIG) from None
    except (UnsupportedDatabaseError, InvalidInstanceIdError) as exc:
        print(f"orbit: configuration error: {exc}", file=sys.stderr)
        raise SystemExit(EXIT_CONFIG) from None


if __name__ == "__main__":
    main()
