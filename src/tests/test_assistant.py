"""Прокси чата с моделью. Оркестратор подменяется, сеть не нужна."""

from collections.abc import AsyncIterator

from fastapi.testclient import TestClient

from fast_api.__main__ import app
from fast_api.clients.orchestra import OrchestraError
from tests.factories import auth_headers, make_user


class FakeOrchestra:
    def __init__(self, frames: bytes = b'event: delta\ndata: {"text": "hi"}\n\n', fail: OrchestraError | None = None) -> None:
        self.frames = frames
        self.fail = fail
        self.turns: list[tuple[str, str | None, str]] = []
        self.uploads: list[tuple[str, str, bytes]] = []
        self.deleted: list[tuple[str, str]] = []
        self.downloads: list[tuple[str, str]] = []

    async def iter_turn(self, user_id: str, thread_id: str | None, text: str) -> AsyncIterator[bytes]:
        self.turns.append((user_id, thread_id, text))
        if self.fail is not None:
            raise self.fail
        yield self.frames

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
    assert 'event: delta' in response.text
    assert fake.turns == [(str(user.id), None, "привет")]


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
