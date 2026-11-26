import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.websockets import WebSocket, WebSocketDisconnect

from fast_api.api.dependencies.authorization import TokenRejected, authenticate, is_token_revoked
from fast_api.api.infrastructure.chat_hub import ChatHub, RedisBus, publish_event
from fast_api.repository.database import async_session_maker
from fast_api.repository.models.user import User
from fast_api.schemas.chat import ReadCommand, SendCommand
from fast_api.service import chat as chat_service
from fast_api.service.errors import DomainError

HEARTBEAT_SECONDS = 30.0

_commands = TypeAdapter(SendCommand | ReadCommand)


class ChatConnection:
    """Одно сокет-соединение: авторизация, кадры, heartbeat."""

    def __init__(self, websocket: WebSocket) -> None:
        self._websocket = websocket
        self._redis: RedisBus = websocket.app.state.redis
        self._hub: ChatHub = websocket.app.state.chat_hub

    async def run(self) -> None:
        await self._websocket.accept()
        user, payload = await self._authenticate()
        if user is None:
            return

        self._hub.add(user.id, self._websocket)
        interval = float(getattr(self._websocket.app.state, "chat_heartbeat_seconds", HEARTBEAT_SECONDS))
        heartbeat = asyncio.create_task(self._heartbeat(payload, interval))
        try:
            while True:
                raw = await self._websocket.receive_text()
                await self._handle_frame(user, raw)
        except WebSocketDisconnect:
            return
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat
            self._hub.discard(user.id, self._websocket)

    async def _authenticate(self) -> tuple[User, dict[str, Any]] | tuple[None, None]:
        async with self._session() as session:
            try:
                user, payload = await authenticate(self._websocket.cookies.get("access_token"), session, self._redis)
            except TokenRejected:
                await self._websocket.close(code=4401)
                return None, None
            # Дальше сессия закроется, а id пользователя ещё нужен в цикле чтения.
            _ = (user.id, user.login)
            session.expunge(user)
        return user, payload

    async def _handle_frame(self, user: User, raw: str) -> None:
        try:
            command = _commands.validate_python(json.loads(raw))
        except (json.JSONDecodeError, ValidationError):
            await self._hub.send_json(self._websocket, {"type": "error", "detail": "Некорректное сообщение"})
            return

        try:
            async with self._session() as session:
                if isinstance(command, SendCommand):
                    await self._send(session, user, command)
                    return
                await self._read(session, user, command)
        except DomainError as exc:
            await self._hub.send_json(self._websocket, {"type": "error", "detail": exc.detail})

    async def _send(self, session: AsyncSession, user: User, command: SendCommand) -> None:
        message, recipients = await chat_service.send_message(
            session,
            user,
            command.conversation_id,
            command.client_msg_id,
            command.body,
        )
        frame: dict[str, Any] = {"type": "message", **chat_service.message_payload(message)}
        await publish_event(self._redis, recipients, frame)
        await self._hub.send_json(
            self._websocket,
            {"type": "ack", "client_msg_id": str(message.client_msg_id), "message_id": message.id},
        )

    async def _read(self, session: AsyncSession, user: User, command: ReadCommand) -> None:
        marked = await chat_service.mark_read(session, user, command.conversation_id, command.message_id)
        if marked is None:
            return
        message_id, recipients = marked
        await publish_event(
            self._redis,
            recipients,
            {
                "type": "read",
                "conversation_id": str(command.conversation_id),
                "user_id": str(user.id),
                "message_id": message_id,
            },
        )

    async def _heartbeat(self, payload: dict[str, Any], interval: float) -> None:
        try:
            while True:
                await asyncio.sleep(interval)
                if await is_token_revoked(payload, self._redis):
                    await self._websocket.close(code=4401)
                    return
                await self._hub.send_json(self._websocket, {"type": "ping"})
        except (WebSocketDisconnect, RuntimeError):
            return
        except asyncio.CancelledError:
            raise

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        maker: async_sessionmaker[AsyncSession] = getattr(self._websocket.app.state, "sessionmaker", async_session_maker)
        session = maker()
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
