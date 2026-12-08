"""Unit tests for the incremental SSE parser (ADR-022 §7)."""

from __future__ import annotations

import pytest

from orbit.cli.client.sse import MAX_FRAME_BYTES, SseEvent, SseProtocolError, parse_sse


def _events(*chunks: bytes) -> list[SseEvent]:
    return list(parse_sse(chunks))


def test_single_frame_split_across_chunks() -> None:
    assert _events(b"event: message.started\nda", b'ta: {"a":1}\n\n') == [
        SseEvent(event="message.started", data='{"a":1}')
    ]


def test_default_event_name_is_message() -> None:
    assert _events(b"data: hello\n\n") == [SseEvent(event="message", data="hello")]


def test_multiple_data_lines_are_joined_with_newline() -> None:
    assert _events(b"event: content.delta\ndata: one\ndata: two\n\n") == [
        SseEvent(event="content.delta", data="one\ntwo")
    ]


def test_comments_and_keep_alive_are_ignored() -> None:
    events = _events(b": keep-alive\n\n:another\ndata: x\n\n")
    assert events == [SseEvent(event="message", data="x")]


@pytest.mark.parametrize("ending", [b"\r\n", b"\n", b"\r"])
def test_all_line_endings_are_accepted(ending: bytes) -> None:
    chunk = b"event: message.completed" + ending + b"data: done" + ending + ending
    assert _events(chunk) == [SseEvent(event="message.completed", data="done")]


def test_crlf_split_between_chunks() -> None:
    assert _events(b"data: a\r", b"\n\r", b"\n") == [SseEvent(event="message", data="a")]


def test_utf8_split_mid_codepoint() -> None:
    payload = "olá".encode()
    assert _events(b"data: " + payload[:4], payload[4:] + b"\n\n") == [
        SseEvent(event="message", data="olá")
    ]


def test_unknown_event_names_are_yielded() -> None:
    events = _events(b"event: custom.thing\ndata: x\n\n")
    assert events == [SseEvent(event="custom.thing", data="x")]


def test_incomplete_trailing_frame_is_discarded() -> None:
    assert _events(b"data: complete\n\n", b"data: truncated") == [
        SseEvent(event="message", data="complete")
    ]


def test_field_without_colon_has_empty_value() -> None:
    assert _events(b"data\n\nevent\n\n") == []


def test_frame_size_limit_is_enforced() -> None:
    oversized = b"data: " + b"x" * (MAX_FRAME_BYTES + 10) + b"\n\n"
    with pytest.raises(SseProtocolError):
        _events(oversized)


def test_id_and_retry_fields_are_ignored() -> None:
    assert _events(b"id: 7\nretry: 100\ndata: body\n\n") == [SseEvent(event="message", data="body")]
