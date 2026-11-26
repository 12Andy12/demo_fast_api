import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Any, Protocol
from uuid import UUID

from starlette.websockets import WebSocket, WebSocketDisconnect

CHAT_CHANNEL = "chat:events"
logger = logging.getLogger("fast_api.chat")


class RedisListener(Protocol):
    async def subscribe(self, *channels: str) -> None: ...

    async def unsubscribe(self, *channels: str) -> None: ...

    def listen(self) -> AsyncIterator[dict[str, Any]]: ...

    async def aclose(self) -> None: ...


class RedisBus(Protocol):
    def pubsub(self) -> RedisListener: ...

    async def publish(self, channel: str, message: str) -> int: ...


class ChatHub:
    """Сокеты этого процесса и доставка событий из общего канала Redis."""

    def __init__(self, retry_seconds: float = 1.0) -> None:
        self.sockets: dict[UUID, set[WebSocket]] = {}
        self._send_locks: dict[int, asyncio.Lock] = {}
        self._listener: asyncio.Task[None] | None = None
        self._retry_seconds = retry_seconds

    def add(self, user_id: UUID, websocket: WebSocket) -> None:
        self.sockets.setdefault(user_id, set()).add(websocket)
        self._send_locks[id(websocket)] = asyncio.Lock()

    def discard(self, user_id: UUID, websocket: WebSocket) -> None:
        sockets = self.sockets.get(user_id)
        if sockets is not None:
            sockets.discard(websocket)
            if not sockets:
                self.sockets.pop(user_id, None)
        self._send_locks.pop(id(websocket), None)

    async def start(self, redis: RedisBus) -> None:
        if self._listener is not None:
            return
        ready = asyncio.Event()
        self._listener = asyncio.create_task(self._listen(redis, ready))
        await ready.wait()
        if self._listener.done():
            error = self._listener.exception()
            if error is not None:
                raise error

    async def stop(self) -> None:
        listener = self._listener
        self._listener = None
        if listener is None:
            return
        listener.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await listener

    async def send_json(self, websocket: WebSocket, payload: dict[str, Any]) -> None:
        await self._send_text(websocket, json.dumps(payload))

    async def _listen(self, redis: RedisBus, ready: asyncio.Event) -> None:
        delay = self._retry_seconds
        while True:
            pubsub = redis.pubsub()
            try:
                try:
                    await pubsub.subscribe(CHAT_CHANNEL)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Не удалось подписаться на %s", CHAT_CHANNEL)
                    if not ready.is_set():
                        ready.set()
                        raise
                else:
                    ready.set()
                    delay = self._retry_seconds
                    try:
                        async for incoming in pubsub.listen():
                            await self._deliver(incoming)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logger.exception("Подписка %s оборвалась", CHAT_CHANNEL)
                    else:
                        logger.warning("Подписка %s закрылась, подключаюсь снова", CHAT_CHANNEL)
            finally:
                with contextlib.suppress(Exception):
                    await pubsub.unsubscribe(CHAT_CHANNEL)
                with contextlib.suppress(Exception):
                    await pubsub.aclose()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 5.0)

    async def _deliver(self, incoming: dict[str, Any]) -> None:
        if _text(incoming.get("type")) != "message":
            return
        raw = incoming.get("data")
        if not isinstance(raw, (bytes, str)):
            return
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return
        frame = payload.get("frame")
        recipients = payload.get("recipients")
        if not isinstance(frame, dict) or not isinstance(recipients, list):
            return
        text = json.dumps(frame)
        for item in recipients:
            try:
                user_id = UUID(str(item))
            except ValueError:
                continue
            dead: list[WebSocket] = []
            for websocket in list(self.sockets.get(user_id, ())):
                try:
                    await self._send_text(websocket, text)
                except (RuntimeError, WebSocketDisconnect):
                    dead.append(websocket)
            for websocket in dead:
                self.discard(user_id, websocket)

    async def _send_text(self, websocket: WebSocket, text: str) -> None:
        lock = self._send_locks.get(id(websocket))
        if lock is None:
            await websocket.send_text(text)
            return
        async with lock:
            await websocket.send_text(text)


async def publish_event(redis: RedisBus, recipients: list[UUID], frame: dict[str, Any]) -> None:
    body = json.dumps({"recipients": [str(item) for item in recipients], "frame": frame})
    await redis.publish(CHAT_CHANNEL, body)


def _text(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode()
    return str(value)
