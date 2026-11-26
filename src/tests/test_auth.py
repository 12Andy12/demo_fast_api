"""Кто пускается в закрытые ручки.

Личность берётся только из cookie access_token. Битый, просроченный и отозванный токен
отклоняется в get_current_user до сервиса. Отдельные ветки revoke_token снаружи не видны:
logout сначала сам проходит через get_current_user, и до отзыва дело не доходит.
Их вызываем напрямую.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from fast_api.api.dependencies.authorization import is_token_revoked, revoke_token
from fast_api.api.dependencies.limiter import limiter
from fast_api.utils.config import settings
from tests.factories import PASSWORD, auth_headers, cookie_header, credentials, make_user
from tests.fakes import MemoryRedis

# Минимальный JPEG, чтобы загрузка аватара споткнулась об авторизацию, а не об формат файла.
_JPEG = b"\xff\xd8\xff\x00"

# Эндпоинты, которым нужен текущий пользователь. Тело валидное, чтобы ответ был именно про авторизацию.
PROTECTED_REQUESTS = [
    ("GET", "/api/v1/user/me", None, None),
    ("POST", "/api/v1/user/avatar", None, {"file": ("a.jpg", _JPEG, "image/jpeg")}),
    ("GET", "/api/v1/user/avatar/url", None, None),
    ("GET", "/api/v1/user/avatar", None, None),
    ("DELETE", "/api/v1/user/avatar", None, None),
    ("POST", "/api/v1/user/logout", None, None),
    ("POST", "/api/v1/user/logout-all", None, None),
    ("GET", "/api/v1/wallets", None, None),
    ("GET", "/api/v1/wallets/cash", None, None),
    ("POST", "/api/v1/wallets", {"name": "cash"}, None),
    ("GET", "/api/v1/operations", None, None),
    ("POST", "/api/v1/operations/income", {"wallet_name": "cash", "amount": "1.00", "description": "pay"}, None),
    ("POST", "/api/v1/operations/expense", {"wallet_name": "cash", "amount": "1.00", "description": "pay"}, None),
    (
        "POST",
        "/api/v1/operations/transfer",
        {
            "from_wallet_name": "cash",
            "to_wallet_name": "bank",
            "amount": "1.00",
            "description": "pay",
        },
        None,
    ),
    ("GET", "/api/v1/coin_market_cap/cryptocurrency", None, None),
    ("GET", "/api/v1/coin_market_cap/cryptocurrency/1", None, None),
    ("POST", "/api/v1/conversations", {"login": "alice"}, None),
    ("GET", "/api/v1/conversations", None, None),
    ("GET", "/api/v1/conversations/11111111-1111-1111-1111-111111111111/messages", None, None),
]


def _request(
    client: TestClient,
    method: str,
    url: str,
    body: dict[str, str] | None,
    files: dict | None,
    headers: dict[str, str] | None,
) -> object:
    kwargs: dict[str, object] = {}
    if body is not None:
        kwargs["json"] = body
    if files is not None:
        kwargs["files"] = files
    if headers is not None:
        kwargs["headers"] = headers
    return client.request(method, url, **kwargs)  # type: ignore[arg-type]


def _token(*, drop: set[str] | None = None, **overrides: object) -> str:
    # Собираем JWT тем же алгоритмом и секретом, что и create_access_token, но с нужными претензиями.
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "exp": now + timedelta(minutes=30),
        "iat": int(now.timestamp()),
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
    }
    payload.update(overrides)
    for name in drop or ():
        payload.pop(name, None)
    return jwt.encode(payload, settings().SECRET_KEY.get_secret_value(), algorithm="HS256")


def _request_with_cookie(token: str | None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if token is not None:
        headers.append((b"cookie", f"access_token={token}".encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/user/logout",
        "raw_path": b"/api/v1/user/logout",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 123),
        "server": ("testserver", 80),
    }
    return Request(scope)


@pytest.mark.parametrize(
    ("method", "url", "body", "files"),
    PROTECTED_REQUESTS,
    ids=[url for _, url, _, _ in PROTECTED_REQUESTS],
)
def test_protected_endpoints_reject_missing_token(
    client: TestClient,
    method: str,
    url: str,
    body: dict[str, str] | None,
    files: dict | None,
) -> None:
    # Cookie нет. jwt.decode(None) попадает в общий except PyJWTError.
    response = _request(client, method, url, body, files, None)

    assert response.status_code == 401  # type: ignore[attr-defined]
    assert response.json()["detail"] == "Ошибка проверки токена"  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("method", "url", "body", "files"),
    PROTECTED_REQUESTS,
    ids=[url for _, url, _, _ in PROTECTED_REQUESTS],
)
def test_protected_endpoints_reject_unknown_user(
    client: TestClient,
    method: str,
    url: str,
    body: dict[str, str] | None,
    files: dict | None,
) -> None:
    # Подпись верная, но sub — случайный uuid, строки пользователя с ним нет.
    response = _request(client, method, url, body, files, cookie_header(_token()))

    assert response.status_code == 401  # type: ignore[attr-defined]
    assert response.json() == {"detail": "Такого пользователя нет"}  # type: ignore[attr-defined]


def test_me_rejects_malformed_token(client: TestClient) -> None:
    response = client.get("/api/v1/user/me", headers=cookie_header("not-a-jwt"))

    assert response.status_code == 401
    assert response.json()["detail"] == "Ошибка проверки токена"


def test_me_rejects_token_with_wrong_signature(client: TestClient) -> None:
    # Тот же payload, но другой секрет. Подпись не сойдётся с SECRET_KEY приложения.
    foreign = jwt.encode(
        {"sub": "x", "jti": "y"}, "not-the-application-secret-not-the-application-secret", algorithm="HS256"
    )
    response = client.get("/api/v1/user/me", headers=cookie_header(foreign))

    assert response.status_code == 401
    assert response.json()["detail"] == "Ошибка проверки токена"


def test_me_rejects_expired_token(client: TestClient) -> None:
    user = make_user(client, "alice")
    expired = _token(sub=str(user.id), exp=datetime.now(UTC) - timedelta(minutes=1))

    response = client.get("/api/v1/user/me", headers=cookie_header(expired))

    assert response.status_code == 401
    assert response.json()["detail"] == "Срок действия токена истек"


def test_me_rejects_token_without_jti(client: TestClient) -> None:
    # jti нужен, чтобы отозвать конкретный токен. Без него сессия считается недействительной.
    user = make_user(client, "alice")
    raw = _token(sub=str(user.id), drop={"jti"})

    response = client.get("/api/v1/user/me", headers=cookie_header(raw))

    assert response.status_code == 401
    assert response.json()["detail"] == "В токене отсутствует jti"


def test_me_rejects_token_without_subject(client: TestClient) -> None:
    raw = _token(drop={"sub"})

    response = client.get("/api/v1/user/me", headers=cookie_header(raw))

    assert response.status_code == 401
    assert response.json()["detail"] == "Невалидный токен"


def test_me_rejects_subject_that_is_not_uuid(client: TestClient) -> None:
    # sub есть, но это не UUID. До поиска в базе дело не доходит, ответ тот же, что и для пустой выборки.
    raw = _token(sub="alice")

    response = client.get("/api/v1/user/me", headers=cookie_header(raw))

    assert response.status_code == 401
    assert response.json()["detail"] == "Такого пользователя нет"


def test_authorization_header_is_ignored(client: TestClient) -> None:
    # Раньше токеном был сам логин в Bearer. Сейчас этот заголовок не читается.
    user = make_user(client, "alice")

    response = client.get("/api/v1/user/me", headers={"Authorization": f"Bearer {user.login}"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Ошибка проверки токена"

    # Тот же пользователь с cookie проходит.
    opened = client.get("/api/v1/user/me", headers=auth_headers(user))
    assert opened.status_code == 200


def test_is_token_revoked_checks_blacklist_then_user_timestamp() -> None:
    # Две независимые метки в Redis.
    # blacklist:{jti} гасит один токен (logout).
    # user_revoked_at:{id} гасит всё, что выпущено не позже метки (logout-all).

    async def scenario() -> None:
        redis = MemoryRedis()
        payload = {"jti": "abc", "sub": "user-1", "iat": 100}
        assert await is_token_revoked(payload, redis) is False

        await redis.setex(name="blacklist:abc", time=30, value=b"revoked")
        assert await is_token_revoked(payload, redis) is True

        other_device = {"jti": "other", "sub": "user-1", "iat": 100}
        assert await is_token_revoked(other_device, redis) is False

        await redis.set(key="user_revoked_at:user-1", value=b"150")
        assert await is_token_revoked(other_device, redis) is True
        # Токен, выпущенный после метки, остаётся рабочим.
        later = {"jti": "later", "sub": "user-1", "iat": 151}
        assert await is_token_revoked(later, redis) is False
        # Без iat массовый отзыв не с чем сравнить, токен не считается отозванным этой веткой.
        without_iat = {"jti": "no-iat", "sub": "user-1"}
        assert await is_token_revoked(without_iat, redis) is False

    asyncio.run(scenario())


def test_revoke_token_rejects_garbage_without_writing_redis() -> None:
    # logout до этой функции не дойдёт: get_current_user уже ответит 401.
    # Здесь проверяем собственный отказ revoke_token.

    async def scenario() -> None:
        redis = MemoryRedis()
        with pytest.raises(HTTPException) as exc:
            await revoke_token(_request_with_cookie("not-a-jwt"), redis)
        assert exc.value.status_code == 401
        assert exc.value.detail == "Не валидный токен"
        assert redis.store == {}

        with pytest.raises(HTTPException) as missing_jti:
            await revoke_token(_request_with_cookie(_token(drop={"jti"})), redis)
        assert missing_jti.value.detail == "Не валидный токен"
        assert redis.store == {}

    asyncio.run(scenario())


def test_create_user_is_limited_to_three_per_hour(client: TestClient) -> None:
    # В остальных тестах лимитер выключен. Здесь включаем его на памяти,
    # чтобы счётчик не попал в рабочий Redis и не заблокировал настоящие запросы.
    from limits.storage import storage_from_string
    from limits.strategies import STRATEGIES

    previous_storage = limiter._storage
    previous_limiter = limiter._limiter
    storage = storage_from_string("memory://")
    limiter._storage = storage
    limiter._limiter = STRATEGIES["fixed-window"](storage)
    limiter._storage_dead = False
    limiter.enabled = True
    try:
        statuses = [
            client.post("/api/v1/user/create", data=credentials(f"user-{index}", PASSWORD)).status_code
            for index in range(4)
        ]
    finally:
        limiter._storage = previous_storage
        limiter._limiter = previous_limiter
        limiter.enabled = False

    # Декоратор ручки: 3/hour. Четвёртый запрос с того же IP отсекается до создания пользователя.
    assert statuses == [200, 200, 200, 429]
