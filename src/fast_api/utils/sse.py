"""SSE framing shared by the assistant turn proxy."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from typing import Any


def format_sse(event: Mapping[str, object]) -> bytes:
    """One SSE frame: event name + JSON data payload."""
    name = str(event.get("event") or "error")
    payload = {key: value for key, value in event.items() if key != "event"}
    body = json.dumps(payload, ensure_ascii=False)
    return f"event: {name}\ndata: {body}\n\n".encode()


def parse_sse_frame(frame: str) -> dict[str, object] | None:
    """Parse one SSE frame into an event dict. Returns None for empty/broken frames."""
    name = "message"
    data_lines: list[str] = []
    for line in frame.split("\n"):
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].strip())
    if not data_lines:
        return None
    try:
        payload: Any = json.loads("\n".join(data_lines))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    event: dict[str, object] = dict(payload)
    event["event"] = name
    return event


async def iter_sse_events(chunks: AsyncIterator[bytes]) -> AsyncIterator[dict[str, object]]:
    """Buffer byte chunks, split on blank lines, yield parsed SSE events."""
    buffer = ""
    async for chunk in chunks:
        buffer += chunk.decode("utf-8", errors="replace")
        while True:
            sep = buffer.find("\n\n")
            if sep < 0:
                break
            frame = buffer[:sep]
            buffer = buffer[sep + 2 :]
            event = parse_sse_frame(frame)
            if event is not None:
                yield event
    if buffer.strip():
        event = parse_sse_frame(buffer)
        if event is not None:
            yield event
