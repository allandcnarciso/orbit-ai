"""Incremental Server-Sent Events parser (ADR-022 §7).

The parser is a pure function over byte chunks so it can be tested without any
HTTP stack. It handles transport fragmentation, CRLF/LF/CR line endings,
incremental UTF-8, comment (keep-alive) lines, multi-line ``data:`` fields,
unknown event names and a 1 MiB frame cap. An incomplete trailing frame at EOF
is discarded, as the ADR specifies; callers detect a missing terminal event.
"""

from __future__ import annotations

import codecs
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Final

import httpx

MAX_FRAME_BYTES: Final = 1024 * 1024


@dataclass(frozen=True, slots=True)
class SseEvent:
    """One dispatched SSE event."""

    event: str
    data: str


class SseProtocolError(Exception):
    """Raised when a frame exceeds the size limit."""


@dataclass(slots=True)
class _State:
    """Mutable parse state shared across chunks."""

    buffer: str = ""
    event_name: str = "message"
    data_lines: list[str] = field(default_factory=list)
    frame_bytes: int = 0


def parse_sse(chunks: Iterable[bytes]) -> Iterator[SseEvent]:
    """Yield :class:`SseEvent` objects from raw response chunks."""

    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    state = _State()
    for raw in chunks:
        yield from _feed(state, decoder.decode(raw))
    tail = decoder.decode(b"", final=True)
    if tail:
        yield from _feed(state, tail)
    if state.buffer.endswith("\r"):
        # A trailing lone CR is a complete line terminator; feed the LF half so
        # the final blank line dispatches the pending frame.
        yield from _feed(state, "\n")


def iter_sse(response: httpx.Response) -> Iterator[SseEvent]:
    """Yield events from a streaming :class:`httpx.Response`."""

    return parse_sse(response.iter_bytes())


def _feed(state: _State, text: str) -> Iterator[SseEvent]:
    state.buffer += text
    while True:
        extracted = _extract_line(state.buffer)
        if extracted is None:
            return
        line, state.buffer = extracted
        state.frame_bytes += len(line.encode("utf-8")) + 1
        if state.frame_bytes > MAX_FRAME_BYTES:
            raise SseProtocolError(f"SSE frame exceeds {MAX_FRAME_BYTES} bytes")
        if line == "":
            payload = "\n".join(state.data_lines)
            if payload:
                yield SseEvent(event=state.event_name, data=payload)
            state.event_name = "message"
            state.data_lines = []
            state.frame_bytes = 0
            continue
        if line.startswith(":"):
            continue
        name, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if name == "event":
            state.event_name = value or "message"
        elif name == "data":
            state.data_lines.append(value)
        # ``id`` and ``retry`` are accepted and ignored: no resume support.


def _extract_line(buffer: str) -> tuple[str, str] | None:
    """Split the first complete line off ``buffer`` (handles CRLF/LF/CR)."""

    for index, char in enumerate(buffer):
        if char == "\n":
            return buffer[:index], buffer[index + 1 :]
        if char == "\r":
            if index + 1 == len(buffer):
                return None  # could be the first half of CRLF; wait for more data
            if buffer[index + 1] == "\n":
                return buffer[:index], buffer[index + 2 :]
            return buffer[:index], buffer[index + 1 :]
    return None
