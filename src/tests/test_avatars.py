"""Аватар: загрузка, чтение, ссылка и удаление.

Формат определяется по первым байтам файла, не по Content-Type формы.
Файл лежит в S3 под ключом avatars/{user_id}/{uuid}.ext, ключ пишется в users.avatar_key.
В URL нет id пользователя: каждый читает и удаляет только свой ключ.
"""

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select

from fast_api.repository.models import User
from fast_api.service import avatars as avatars_service
from fast_api.service.avatars import MAX_AVATAR_BYTES
from fast_api.utils.config import settings
from tests.factories import auth_headers, make_user, scalar, storage


def _upload(client: TestClient, user: User, payload: bytes, content_type: str = "text/plain") -> Response:
    # text/plain нарочно: сервис не должен верить заголовку формы.
    return client.post(
        "/api/v1/user/avatar",
        files={"file": ("avatar.bin", payload, content_type)},
        headers=auth_headers(user),
    )


def _stored_user(client: TestClient, login: str) -> User:
    stored = scalar(client, select(User).where(User.login == login))
    assert isinstance(stored, User)
    return stored


def test_upload_detects_image_by_signature(client: TestClient) -> None:
    # Каждая сигнатура из таблицы сервиса. Расширение в ключе и Content-Type в бакете берутся из неё.
    samples = [
        (b"\xff\xd8\xff\x00", "image/jpeg", ".jpg"),
        (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
        (b"GIF87a", "image/gif", ".gif"),
        (b"GIF89a", "image/gif", ".gif"),
        (b"RIFF\x00\x00\x00\x00WEBP", "image/webp", ".webp"),
    ]
    user = make_user(client, "alice")

    for payload, content_type, extension in samples:
        response = _upload(client, user, payload)
        assert response.status_code == 201
        stored = _stored_user(client, "alice")
        assert stored.avatar_key is not None
        assert stored.avatar_key.endswith(extension)
        assert storage(client).objects[stored.avatar_key] == (payload, content_type)
        assert response.json()["url"].endswith(stored.avatar_key)


def test_upload_accepts_file_of_max_size(client: TestClient) -> None:
    # Граница включена: ровно 5 МБ ещё можно. Читаем на байт больше, чтобы отличить «больше лимита».
    user = make_user(client, "alice")
    payload = b"\xff\xd8\xff" + bytes(MAX_AVATAR_BYTES - 3)
    assert len(payload) == MAX_AVATAR_BYTES

    response = _upload(client, user, payload)

    assert response.status_code == 201


def test_upload_rejects_empty_too_big_and_unknown_bytes(client: TestClient) -> None:
    user = make_user(client, "alice")
    oversized = b"\xff\xd8\xff" + bytes(MAX_AVATAR_BYTES)

    empty = _upload(client, user, b"")
    huge = _upload(client, user, oversized)
    text = _upload(client, user, b"<html>not an image</html>")
    # RIFF без WEBP на смещении 8 — не картинка, хотя начало похоже на webp.
    fake_webp = _upload(client, user, b"RIFF\x00\x00\x00\x00WAVE")

    assert empty.status_code == 400
    assert empty.json() == {"detail": "Файл пустой"}
    assert huge.status_code == 400
    assert huge.json() == {"detail": "Аватар должен быть не больше 5 МБ"}
    assert text.status_code == 400
    assert text.json() == {"detail": "Допустимы только изображения JPEG, PNG, WEBP и GIF"}
    assert fake_webp.status_code == 400
    assert _stored_user(client, "alice").avatar_key is None
    assert storage(client).objects == {}


def test_upload_replaces_previous_object(client: TestClient) -> None:
    # Новый ключ сохраняется, старый объект удаляется. В бакете остаётся один файл.
    user = make_user(client, "alice")
    first = _upload(client, user, b"\xff\xd8\xff\x00")
    previous = _stored_user(client, "alice").avatar_key
    assert previous is not None

    second = _upload(client, user, b"\x89PNG\r\n\x1a\n")
    current = _stored_user(client, "alice").avatar_key

    assert first.status_code == 201
    assert second.status_code == 201
    assert current is not None
    assert current != previous
    assert current.endswith(".png")
    assert previous not in storage(client).objects
    assert current in storage(client).objects
    assert first.json()["url"] != second.json()["url"]


def test_upload_keeps_new_avatar_when_old_object_cannot_be_deleted(client: TestClient) -> None:
    # Ошибка удаления предыдущего файла пишется в лог и не отменяет уже сохранённый ключ.
    user = make_user(client, "alice")
    _upload(client, user, b"\xff\xd8\xff\x00")
    previous = _stored_user(client, "alice").avatar_key
    storage(client).fail_delete = True

    response = _upload(client, user, b"\x89PNG\r\n\x1a\n")
    current = _stored_user(client, "alice").avatar_key

    assert response.status_code == 201
    assert previous is not None
    assert current is not None
    assert previous in storage(client).objects
    assert current in storage(client).objects
    assert response.json()["url"].endswith(current)


def test_upload_returns_bad_gateway_when_storage_refuses_put(client: TestClient) -> None:
    user = make_user(client, "alice")
    storage(client).fail_put = True

    response = _upload(client, user, b"\xff\xd8\xff\x00")

    assert response.status_code == 502
    assert response.json() == {"detail": "Хранилище файлов недоступно"}
    assert _stored_user(client, "alice").avatar_key is None
    assert storage(client).objects == {}


def test_upload_treats_missing_public_url_as_storage_failure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Ссылка собирается уже после записи ключа. Пустой URL считается отказом хранилища.
    monkeypatch.setattr(avatars_service, "public_avatar_url", lambda _key: None)
    user = make_user(client, "alice")

    response = _upload(client, user, b"\xff\xd8\xff\x00")

    assert response.status_code == 502
    assert response.json() == {"detail": "Хранилище файлов недоступно"}
    stored = _stored_user(client, "alice")
    assert stored.avatar_key is not None
    assert stored.avatar_key in storage(client).objects


def test_avatar_url_is_built_from_public_settings(client: TestClient) -> None:
    # Ручка не ходит в бакет: она склеивает S3_PUBLIC_URL, имя бакета и ключ.
    user = make_user(client, "alice")
    uploaded = _upload(client, user, b"\xff\xd8\xff\x00")
    storage(client).fail_get = True

    response = client.get("/api/v1/user/avatar/url", headers=auth_headers(user))
    key = _stored_user(client, "alice").avatar_key
    base = settings().S3_PUBLIC_URL.rstrip("/")
    expected = f"{base}/{settings().S3_BUCKET_NAME}/{key}"

    assert uploaded.status_code == 201
    assert response.status_code == 200
    assert response.json() == {"url": expected}
    me = client.get("/api/v1/user/me", headers=auth_headers(user))
    assert me.json()["avatar_url"] == expected


def test_avatar_url_is_missing_without_avatar(client: TestClient) -> None:
    user = make_user(client, "alice")

    response = client.get("/api/v1/user/avatar/url", headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Аватар не найден"}


def test_get_avatar_returns_bytes_and_private_cache(client: TestClient) -> None:
    # Cache-Control private: общий прокси не должен сохранять чужой файл.
    user = make_user(client, "alice")
    payload = b"\xff\xd8\xff\x00jpeg"
    _upload(client, user, payload)

    response = client.get("/api/v1/user/avatar", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["content-type"].startswith("image/jpeg")
    assert response.headers["cache-control"] == "private, max-age=3600"


def test_get_avatar_reports_missing_object_and_storage_outage(client: TestClient) -> None:
    user = make_user(client, "alice")
    _upload(client, user, b"\xff\xd8\xff\x00")
    key = _stored_user(client, "alice").avatar_key
    assert key is not None

    storage(client).fail_get = True
    outage = client.get("/api/v1/user/avatar", headers=auth_headers(user))
    storage(client).fail_get = False
    del storage(client).objects[key]
    missing = client.get("/api/v1/user/avatar", headers=auth_headers(user))

    assert outage.status_code == 502
    assert outage.json() == {"detail": "Хранилище файлов недоступно"}
    # Ключ в базе при этом остаётся: пропал объект, а не запись пользователя.
    assert _stored_user(client, "alice").avatar_key == key
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Аватар не найден"}


def test_get_avatar_without_key(client: TestClient) -> None:
    user = make_user(client, "alice")

    response = client.get("/api/v1/user/avatar", headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Аватар не найден"}


def test_avatar_of_another_user_is_not_readable(client: TestClient) -> None:
    # В пути нет id. Чужой токен читает свой пустой ключ и получает 404, не файл alice.
    owner = make_user(client, "alice")
    stranger = make_user(client, "bob")
    payload = b"\xff\xd8\xffsecret"
    _upload(client, owner, payload)

    response = client.get("/api/v1/user/avatar", headers=auth_headers(stranger))

    assert response.status_code == 404
    assert response.content != payload


def test_delete_avatar_removes_key_and_object(client: TestClient) -> None:
    user = make_user(client, "alice")
    _upload(client, user, b"\xff\xd8\xff\x00")
    key = _stored_user(client, "alice").avatar_key
    assert key is not None

    response = client.delete("/api/v1/user/avatar", headers=auth_headers(user))
    again = client.delete("/api/v1/user/avatar", headers=auth_headers(user))

    assert response.status_code == 204
    assert response.content == b""
    assert _stored_user(client, "alice").avatar_key is None
    assert key not in storage(client).objects
    assert again.status_code == 404
    assert again.json() == {"detail": "Аватар не найден"}
    assert client.get("/api/v1/user/avatar", headers=auth_headers(user)).status_code == 404
    assert client.get("/api/v1/user/avatar/url", headers=auth_headers(user)).status_code == 404


def test_delete_clears_key_even_when_object_delete_fails(client: TestClient) -> None:
    # Сначала забываем ключ в базе, потом удаляем объект. Сбой бакета не возвращает ключ назад.
    user = make_user(client, "alice")
    _upload(client, user, b"\xff\xd8\xff\x00")
    key = _stored_user(client, "alice").avatar_key
    storage(client).fail_delete = True

    response = client.delete("/api/v1/user/avatar", headers=auth_headers(user))

    assert response.status_code == 204
    assert _stored_user(client, "alice").avatar_key is None
    assert key is not None
    assert key in storage(client).objects


def test_delete_without_avatar(client: TestClient) -> None:
    user = make_user(client, "alice")

    response = client.delete("/api/v1/user/avatar", headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Аватар не найден"}
