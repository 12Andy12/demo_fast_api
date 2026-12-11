"""Прокси чата с моделью. Оркестратор подменяется, сеть не нужна."""

import asyncio
from collections.abc import AsyncIterator

from fastapi.testclient import TestClient

from fast_api.__main__ import app
from fast_api.clients.orchestra import OrchestraError
from fast_api.utils.sse import format_sse, iter_sse_events, parse_sse_frame
from tests.factories import auth_headers, make_user


class FakeOrchestra:
    def __init__(
        self,
        events: list[dict[str, object]] | None = None,
        fail: OrchestraError | None = None,
        fail_after: int | None = None,
    ) -> None:
        self.events = events if events is not None else [{"event": "delta", "text": "hi"}]
        self.fail = fail
        self.fail_after = fail_after
        self.turns: list[tuple[str, str | None, str, str | None]] = []
        self.model_list: dict[str, object] = {
            "default": "qwen",
            "models": [
                {"id": "qwen", "label": "Qwen"},
                {"id": "openai/gpt-5-mini", "label": "ChatGPT"},
                {"id": "deepseek/deepseek-v4.1-flash", "label": "DeepSeek"},
                {"id": "google/gemini-4-hydrogen", "label": "Gemini"},
            ],
        }
        self.cancelled: list[tuple[str, str]] = []
        self.uploads: list[tuple[str, str, bytes]] = []
        self.deleted: list[tuple[str, str]] = []
        self.downloads: list[tuple[str, str]] = []

    async def list_models(self, user_id: str) -> dict[str, object]:
        del user_id
        if self.fail is not None:
            raise self.fail
        return self.model_list

    async def iter_turn(
        self,
        user_id: str,
        thread_id: str | None,
        text: str,
        model: str | None = None,
    ) -> AsyncIterator[dict[str, object]]:
        self.turns.append((user_id, thread_id, text, model))
        if self.fail is not None and self.fail_after is None:
            raise self.fail
        for index, event in enumerate(self.events):
            if self.fail is not None and self.fail_after == index:
                raise self.fail
            yield event
        if self.fail is not None and self.fail_after == len(self.events):
            raise self.fail

    async def cancel_turn(self, user_id: str, turn_id: str) -> None:
        if self.fail is not None:
            raise self.fail
        self.cancelled.append((user_id, turn_id))

    async def upload_document(self, user_id: str, filename: str, content: bytes, content_type: str) -> dict[str, object]:
        self.uploads.append((user_id, filename, content))
        if self.fail is not None:
            raise self.fail
        return {"document_id": "doc-1", "filename": filename, "chunks": 2}

    async def list_documents(self, user_id: str) -> dict[str, object]:
        if self.fail is not None:
            raise self.fail
        return {"documents": [{"document_id": "doc-1", "filename": "notes.pdf", "chunks": 2}]}

    async def delete_document(self, user_id: str, document_id: str) -> None:
        self.deleted.append((user_id, document_id))
        if self.fail is not None:
            raise self.fail

    async def download_document(self, user_id: str, document_id: str) -> tuple[bytes, str | None]:
        self.downloads.append((user_id, document_id))
        if self.fail is not None:
            raise self.fail
        return b"%PDF-1.4", 'attachment; filename="notes.pdf"'

    async def get_thread(self, user_id: str, thread_id: str) -> dict[str, object]:
        if self.fail is not None:
            raise self.fail
        return {"id": thread_id, "messages": [{"role": "user", "content": "hi"}]}


def test_turn_requires_a_session(client: TestClient) -> None:
    response = client.post("/api/v1/assistant/turns", json={"text": "hi"})
    assert response.status_code == 401


def test_turn_is_unavailable_without_orchestra(client: TestClient) -> None:
    user = make_user(client, "alice")
    response = client.post("/api/v1/assistant/turns", json={"text": "hi"}, headers=auth_headers(user))
    assert response.status_code == 503


def test_turn_streams_the_orchestra_body(client: TestClient) -> None:
    user = make_user(client, "alice")
    fake = FakeOrchestra()
    app.state.orchestra = fake

    response = client.post(
        "/api/v1/assistant/turns",
        json={"thread_id": None, "text": "привет"},
        headers=auth_headers(user),
    )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert "event: delta" in response.text
    assert fake.turns == [(str(user.id), None, "привет", None)]


def test_turn_forwards_the_selected_model(client: TestClient) -> None:
    user = make_user(client, "alice")
    fake = FakeOrchestra()
    app.state.orchestra = fake

    response = client.post(
        "/api/v1/assistant/turns",
        json={"text": "привет", "model": "openai/gpt-5-mini"},
        headers=auth_headers(user),
    )

    assert response.status_code == 200
    assert fake.turns == [(str(user.id), None, "привет", "openai/gpt-5-mini")]


def test_models_are_proxied(client: TestClient) -> None:
    user = make_user(client, "alice")
    app.state.orchestra = FakeOrchestra()

    response = client.get("/api/v1/assistant/models", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json() == {
        "default": "qwen",
        "models": [
            {"id": "qwen", "label": "Qwen"},
            {"id": "openai/gpt-5-mini", "label": "ChatGPT"},
            {"id": "deepseek/deepseek-v4.1-flash", "label": "DeepSeek"},
            {"id": "google/gemini-4-hydrogen", "label": "Gemini"},
        ],
    }


def test_models_are_unavailable_without_orchestra(client: TestClient) -> None:
    user = make_user(client, "alice")
    response = client.get("/api/v1/assistant/models", headers=auth_headers(user))
    assert response.status_code == 503


def test_turn_streams_multiple_events(client: TestClient) -> None:
    user = make_user(client, "alice")
    app.state.orchestra = FakeOrchestra(
        events=[
            {"event": "delta", "text": "привет"},
            {"event": "done", "thread_id": "thread-1"},
        ]
    )

    response = client.post(
        "/api/v1/assistant/turns",
        json={"thread_id": None, "text": "hi"},
        headers=auth_headers(user),
    )

    assert response.status_code == 200
    assert "event: delta" in response.text
    assert 'data: {"text": "привет"}' in response.text
    assert "event: done" in response.text
    assert 'data: {"thread_id": "thread-1"}' in response.text


def test_turn_proxies_status_and_turn_id(client: TestClient) -> None:
    user = make_user(client, "alice")
    app.state.orchestra = FakeOrchestra(
        events=[
            {"event": "status", "status": "running", "turn_id": "turn-1"},
            {"event": "delta", "text": "привет"},
            {"event": "status", "status": "done"},
            {"event": "done", "thread_id": "thread-1"},
        ]
    )

    response = client.post(
        "/api/v1/assistant/turns",
        json={"text": "hi"},
        headers=auth_headers(user),
    )

    assert response.status_code == 200
    assert "event: status" in response.text
    assert '"status": "running"' in response.text
    assert '"turn_id": "turn-1"' in response.text
    assert '"status": "done"' in response.text


def test_cancel_requires_a_session(client: TestClient) -> None:
    response = client.post("/api/v1/assistant/turns/turn-1/cancel")
    assert response.status_code == 401


def test_cancel_is_proxied(client: TestClient) -> None:
    user = make_user(client, "alice")
    fake = FakeOrchestra()
    app.state.orchestra = fake

    response = client.post("/api/v1/assistant/turns/turn-1/cancel", headers=auth_headers(user))

    assert response.status_code == 204
    assert fake.cancelled == [(str(user.id), "turn-1")]


def test_cancel_missing_turn_is_404(client: TestClient) -> None:
    user = make_user(client, "alice")
    app.state.orchestra = FakeOrchestra(fail=OrchestraError(404, "ход не найден"))

    response = client.post("/api/v1/assistant/turns/missing/cancel", headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json()["detail"] == "ход не найден"


def test_mid_stream_orchestra_error_becomes_sse_error(client: TestClient) -> None:
    user = make_user(client, "alice")
    app.state.orchestra = FakeOrchestra(
        events=[{"event": "delta", "text": "часть"}],
        fail=OrchestraError(503, "оркестратор недоступен"),
        fail_after=1,
    )

    response = client.post(
        "/api/v1/assistant/turns",
        json={"text": "hi"},
        headers=auth_headers(user),
    )

    assert response.status_code == 200
    assert "event: delta" in response.text
    assert "event: error" in response.text
    assert "оркестратор недоступен" in response.text


def test_missing_thread_stays_404(client: TestClient) -> None:
    user = make_user(client, "alice")
    app.state.orchestra = FakeOrchestra(fail=OrchestraError(404, "диалог не найден"))

    response = client.get("/api/v1/assistant/threads/missing", headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json()["detail"] == "диалог не найден"


def test_pdf_upload_is_proxied(client: TestClient) -> None:
    user = make_user(client, "alice")
    fake = FakeOrchestra()
    app.state.orchestra = fake

    response = client.post(
        "/api/v1/assistant/documents",
        files={"file": ("notes.pdf", b"%PDF-1.4", "application/pdf")},
        headers=auth_headers(user),
    )

    assert response.status_code == 200
    assert response.json()["chunks"] == 2
    assert fake.uploads[0][0] == str(user.id)
    assert fake.uploads[0][1] == "notes.pdf"


def test_document_list_and_delete_are_proxied(client: TestClient) -> None:
    user = make_user(client, "alice")
    fake = FakeOrchestra()
    app.state.orchestra = fake

    listed = client.get("/api/v1/assistant/documents", headers=auth_headers(user))
    deleted = client.delete("/api/v1/assistant/documents/doc-1", headers=auth_headers(user))

    assert listed.status_code == 200
    assert listed.json()["documents"][0]["filename"] == "notes.pdf"
    assert deleted.status_code == 204
    assert fake.deleted == [(str(user.id), "doc-1")]

    loaded = client.get("/api/v1/assistant/documents/doc-1/file", headers=auth_headers(user))
    assert loaded.status_code == 200
    assert loaded.content.startswith(b"%PDF")
    assert loaded.headers["content-disposition"] == 'attachment; filename="notes.pdf"'
    assert fake.downloads == [(str(user.id), "doc-1")]


def test_format_sse_matches_orchestra_shape() -> None:
    frame = format_sse({"event": "delta", "text": "hi"}).decode()
    assert frame == 'event: delta\ndata: {"text": "hi"}\n\n'


def test_parse_sse_frame_roundtrip() -> None:
    event = parse_sse_frame('event: done\ndata: {"thread_id": "t1"}')
    assert event == {"event": "done", "thread_id": "t1"}


def test_iter_sse_events_handles_split_chunks() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        payload = format_sse({"event": "delta", "text": "hello"})
        mid = len(payload) // 2
        yield payload[:mid]
        yield payload[mid:]
        yield format_sse({"event": "done", "thread_id": "t1"})

    async def collect() -> list[dict[str, object]]:
        return [event async for event in iter_sse_events(chunks())]

    assert asyncio.run(collect()) == [
        {"event": "delta", "text": "hello"},
        {"event": "done", "thread_id": "t1"},
    ]
