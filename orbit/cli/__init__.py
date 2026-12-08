"""Native command-line interface for ORBIT AI (ADR-022).

The CLI is a thin HTTP/SSE client of the local API: commands never import the
storage, conversation or chat layers and never open the SQLite database. Only
``orbit serve`` (a later milestone) builds the application via ``create_app``.
"""

from __future__ import annotations

__all__ = ["main"]
