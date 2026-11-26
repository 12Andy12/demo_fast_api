"""Личные диалоги: история по HTTP, живая доставка по сокету.

Сокет берёт ту же cookie access_token, что и остальные ручки.
Повтор client_msg_id не создаёт вторую строку. Курсор прочитанности двигается только вперёд.
"""

import asyncio
import json
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from fast_api.api.dependencies.authorization import create_access_token
from fast_api.api.infrastructure.chat_hub import ChatHub, publish_event
from fast_api.repository.models import ConversationMember, Message
from fast_api.utils.config import settings
from tests.factories import PASSWORD, app_redis, auth_headers, cookie_header, count_rows, make_user, scalar
from tests.fakes import MemoryRedis


def _open(client: TestClient, user, peer_login: str) -> dict:
    response = client.post(
        "/api/v1/conversations",
        json={"login": peer_login},
        headers=auth_headers(user),
    )
    assert response.status_code == 200
    return response.json()


def _frame(ws, expected: str) -> dict:
    # По сокету приходят и message, и ack. Берём первый кадр нужного типа.
    for _ in range(6):
        frame = ws.receive_json()
        if frame["type"] == expected:
            return frame
    raise AssertionError(expected)


def test_open_conversation_is_idempotent(client: TestClient) -> None:
    alice = make_user(client, "alice")
    make_user(client, "bob")

    first = _open(client, alice, "bob")
    second = _open(client, alice, "bob")

    assert first["id"] == second["id"]
    assert first["peer_login"] == "bob"
    assert first["last_message"] is None
    assert first["unread_count"] == 0
    assert count_rows(client, ConversationMember) == 2


def test_open_conversation_rejects_self_and_unknown_login(client: TestClient) -> None:
    alice = make_user(client, "alice")

    missing = client.post("/api/v1/conversations", json={"login": "ghost"}, headers=auth_headers(alice))
    assert missing.status_code == 404

    himself = client.post("/api/v1/conversations", json={"login": "alice"}, headers=auth_headers(alice))
    assert himself.status_code == 400
    assert count_rows(client, ConversationMember) == 0


def test_history_pages_backwards(client: TestClient) -> None:
    alice = make_user(client, "alice")
    bob = make_user(client, "bob")
    conversation = _open(client, alice, "bob")

    with client.websocket_connect("/api/v1/ws", headers=auth_headers(alice)) as ws:
        for text in ("one", "two", "three"):
            ws.send_json(
                {
                    "type": "send",
                    "conversation_id": conversation["id"],
                    "client_msg_id": str(uuid.uuid4()),
                    "body": text,
                }
            )
            _frame(ws, "ack")

    latest = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        params={"limit": 2},
        headers=auth_headers(bob),
    )
    assert latest.status_code == 200
    bodies = [item["body"] for item in latest.json()["messages"]]
    assert bodies == ["two", "three"]

    older = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        params={"limit": 2, "before": latest.json()["messages"][0]["id"]},
        headers=auth_headers(bob),
    )
    assert [item["body"] for item in older.json()["messages"]] == ["one"]


def test_stranger_does_not_see_history(client: TestClient) -> None:
    alice = make_user(client, "alice")
    make_user(client, "bob")
    carol = make_user(client, "carol")
    conversation = _open(client, alice, "bob")

    response = client.get(
        f"/api/v1/conversations/{conversation['id']}/messages",
        headers=auth_headers(carol),
    )

    assert response.status_code == 404


def test_message_is_delivered_and_replay_does_not_duplicate(client: TestClient) -> None:
    alice = make_user(client, "alice")
    bob = make_user(client, "bob")
    conversation = _open(client, alice, "bob")
    client_msg_id = str(uuid.uuid4())
    payload = {
        "type": "send",
        "conversation_id": conversation["id"],
        "client_msg_id": client_msg_id,
        "body": "  привет  ",
    }

    with (
        client.websocket_connect("/api/v1/ws", headers=auth_headers(alice)) as alice_ws,
        client.websocket_connect("/api/v1/ws", headers=auth_headers(bob)) as bob_ws,
    ):
        alice_ws.send_json(payload)
        ack = _frame(alice_ws, "ack")
        incoming = _frame(bob_ws, "message")

        assert incoming["body"] == "привет"
        assert incoming["id"] == ack["message_id"]
        assert incoming["sender_id"] == str(alice.id)
        assert incoming["client_msg_id"] == client_msg_id

        alice_ws.send_json(payload)
        replay = _frame(alice_ws, "ack")
        assert replay["message_id"] == ack["message_id"]

    assert count_rows(client, Message) == 1

    listed = client.get("/api/v1/conversations", headers=auth_headers(bob))
    assert listed.status_code == 200
    assert listed.json()[0]["unread_count"] == 1
    assert listed.json()[0]["last_message"]["body"] == "привет"


def test_stranger_send_returns_error_frame(client: TestClient) -> None:
    alice = make_user(client, "alice")
    make_user(client, "bob")
    carol = make_user(client, "carol")
    conversation = _open(client, alice, "bob")

    with client.websocket_connect("/api/v1/ws", headers=auth_headers(carol)) as ws:
        ws.send_json(
            {
                "type": "send",
                "conversation_id": conversation["id"],
                "client_msg_id": str(uuid.uuid4()),
                "body": "чужое",
            }
        )
        frame = ws.receive_json()

    assert frame["type"] == "error"
    assert count_rows(client, Message) == 0


def test_empty_message_returns_error_frame(client: TestClient) -> None:
    alice = make_user(client, "alice")
    make_user(client, "bob")
    conversation = _open(client, alice, "bob")

    with client.websocket_connect("/api/v1/ws", headers=auth_headers(alice)) as ws:
        ws.send_json(
            {
                "type": "send",
                "conversation_id": conversation["id"],
                "client_msg_id": str(uuid.uuid4()),
                "body": "   ",
            }
        )
        frame = ws.receive_json()

    assert frame == {"type": "error", "detail": "Сообщение не может быть пустым"}
    assert count_rows(client, Message) == 0


def test_socket_without_cookie_closes(client: TestClient) -> None:
    with client.websocket_connect("/api/v1/ws") as ws, pytest.raises(WebSocketDisconnect) as caught:
        ws.receive_json()

    assert caught.value.code == 4401


def test_read_cursor_moves_only_forward(client: TestClient) -> None:
    alice = make_user(client, "alice")
    bob = make_user(client, "bob")
    conversation = _open(client, alice, "bob")

    with (
        client.websocket_connect("/api/v1/ws", headers=auth_headers(alice)) as alice_ws,
        client.websocket_connect("/api/v1/ws", headers=auth_headers(bob)) as bob_ws,
    ):
        message_ids: list[int] = []
        for text in ("one", "two"):
            alice_ws.send_json(
                {
                    "type": "send",
                    "conversation_id": conversation["id"],
                    "client_msg_id": str(uuid.uuid4()),
                    "body": text,
                }
            )
            message_ids.append(_frame(alice_ws, "ack")["message_id"])
            _frame(bob_ws, "message")

        bob_ws.send_json({"type": "read", "conversation_id": conversation["id"], "message_id": message_ids[1]})
        read_forward = _frame(alice_ws, "read")
        assert read_forward["message_id"] == message_ids[1]
        assert read_forward["user_id"] == str(bob.id)

        bob_ws.send_json({"type": "read", "conversation_id": conversation["id"], "message_id": message_ids[0]})
        # Второе read не публикуется: курсор уже впереди. Сокет остаётся открытым.
        alice_ws.send_json(
            {
                "type": "send",
                "conversation_id": conversation["id"],
                "client_msg_id": str(uuid.uuid4()),
                "body": "tail",
            }
        )
        tail = _frame(alice_ws, "ack")
        following = _frame(bob_ws, "message")
        assert following["id"] == tail["message_id"]

    stored = scalar(
        client,
        select(ConversationMember).where(
            ConversationMember.conversation_id == uuid.UUID(conversation["id"]),
            ConversationMember.user_id == bob.id,
        ),
    )
    assert isinstance(stored, ConversationMember)
    assert stored.last_read_message_id == message_ids[1]


def test_revoked_token_closes_socket(client: TestClient) -> None:
    user = make_user(client, "alice", PASSWORD)
    token = create_access_token(subject=user.id)
    payload = jwt.decode(token, settings().SECRET_KEY.get_secret_value(), algorithms=["HS256"])
    client.app.state.chat_heartbeat_seconds = 0.3

    with client.websocket_connect("/api/v1/ws", headers=cookie_header(token)) as ws:
        app_redis(client).store[f"blacklist:{payload['jti']}"] = b"revoked"
        code: int | None = None
        for _ in range(4):
            try:
                frame = ws.receive_json()
            except WebSocketDisconnect as exc:
                code = exc.code
                break
            assert frame["type"] == "ping"
        assert code == 4401


class _Outbound:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


def test_hub_resubscribes_after_redis_drop() -> None:
    asyncio.run(_hub_resubscribes())


async def _hub_resubscribes() -> None:
    redis = MemoryRedis()
    hub = ChatHub(retry_seconds=0.05)
    socket = _Outbound()
    user_id = uuid.uuid4()
    await hub.start(redis)
    hub.add(user_id, socket)  # type: ignore[arg-type]
    try:
        await publish_event(redis, [user_id], {"type": "message", "id": 1})
        await _wait_for(socket, 1)

        dropped = list(redis._listeners.get("chat:events", ()))
        for listener in dropped:
            await listener.aclose()

        for _ in range(40):
            current = redis._listeners.get("chat:events", set())
            if current and all(listener not in dropped for listener in current):
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("подписка не восстановилась")

        await publish_event(redis, [user_id], {"type": "message", "id": 2})
        await _wait_for(socket, 2)
    finally:
        await hub.stop()


async def _wait_for(socket: _Outbound, message_id: int) -> None:
    for _ in range(30):
        if any(json.loads(item).get("id") == message_id for item in socket.sent):
            return
        await asyncio.sleep(0.05)
    raise AssertionError(message_id)
