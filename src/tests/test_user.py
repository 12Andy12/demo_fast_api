"""Пользователь: создание, регистрация, вход и выход.

Создание и вход принимают форму OAuth2 (username, password), не JSON с полем login.
После входа личность лежит в cookie access_token.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from fast_api.api.dependencies.security import password_hash
from fast_api.repository.models import User
from tests.factories import PASSWORD, app_redis, auth_headers, cookie_header, count_rows, credentials, make_user, scalar


def test_create_user(client: TestClient) -> None:
    # Форма сохраняет username в колонку login. Пароль в ответе не возвращается.
    response = client.post("/api/v1/user/create", data=credentials("alice"))

    assert response.status_code == 200
    body = response.json()
    assert body["login"] == "alice"
    assert body["email"] is None
    assert body["verification"] is False
    assert body["avatar_url"] is None

    stored = scalar(client, select(User).where(User.login == "alice"))
    assert isinstance(stored, User)
    # id в ответе — id сохранённой строки.
    assert uuid.UUID(body["id"]) == stored.id
    # В базе лежит хеш, не пароль из формы. verify проверяет, что хеш от того же пароля.
    assert stored.hashed_password != PASSWORD
    assert password_hash.verify(PASSWORD, stored.hashed_password)


def test_create_user_rejects_duplicate_login(client: TestClient) -> None:
    make_user(client, "alice")

    response = client.post("/api/v1/user/create", data=credentials("alice"))

    assert response.status_code == 400
    assert response.json() == {"detail": "User already exist"}
    # Повтор не должен создать вторую строку.
    assert count_rows(client, User, User.login == "alice") == 1


def test_create_user_rejects_missing_login(client: TestClient) -> None:
    # Нет поля username — форма не собралась, до сервиса запрос не доходит.
    response = client.post("/api/v1/user/create", data={})

    assert response.status_code == 422


def test_create_user_rejects_json_body(client: TestClient) -> None:
    # Старый контракт с JSON {"login": "..."} больше не читается: ждём form-urlencoded.
    response = client.post("/api/v1/user/create", json={"login": "alice", "password": PASSWORD})

    assert response.status_code == 422
    assert count_rows(client, User) == 0


def test_register_returns_token_and_cookie(client: TestClient) -> None:
    # Регистрация создаёт пользователя и сразу выдаёт JWT: и в теле, и в cookie.
    # HttpOnly не даёт прочитать токен из JS браузера. TestClient cookie всё равно видит.
    response = client.post("/api/v1/user/register", data=credentials("alice"))

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["login"] == "alice"
    assert body["user"]["email"] is None
    assert body["access_token"]
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert response.cookies.get("access_token") == body["access_token"]

    # Следующий запрос не передаёт заголовок: клиент сам шлёт сохранённую cookie.
    me = client.get("/api/v1/user/me")
    assert me.status_code == 200
    assert me.json()["login"] == "alice"


def test_register_rejects_duplicate_login(client: TestClient) -> None:
    make_user(client, "alice")

    response = client.post("/api/v1/user/register", data=credentials("alice"))

    assert response.status_code == 400
    assert "access_token" not in response.cookies
    assert count_rows(client, User, User.login == "alice") == 1


def test_get_me(client: TestClient) -> None:
    user = make_user(client, "alice")
    make_user(client, "bob")

    response = client.get("/api/v1/user/me", headers=auth_headers(user))

    assert response.status_code == 200
    body = response.json()
    # Токен alice не должен вернуть bob.
    assert body["login"] == "alice"
    assert uuid.UUID(body["id"]) == user.id
    assert body["email"] is None
    assert body["verification"] is False
    assert body["avatar_url"] is None


def test_login_sets_cookie(client: TestClient) -> None:
    make_user(client, "alice")

    response = client.post("/api/v1/user/login", data=credentials("alice"))

    assert response.status_code == 200
    assert response.json() == {"message": "Вход выполнен"}
    token = response.cookies.get("access_token")
    assert token

    me = client.get("/api/v1/user/me", headers=cookie_header(token))
    assert me.status_code == 200
    assert me.json()["login"] == "alice"


def test_login_rejects_wrong_password(client: TestClient) -> None:
    make_user(client, "alice")

    response = client.post("/api/v1/user/login", data=credentials("alice", "WrongPass1"))

    assert response.status_code == 401
    assert response.json()["detail"] == "Неверный email или пароль"
    assert response.headers["www-authenticate"] == "Bearer"
    assert "access_token" not in response.cookies


def test_login_hides_whether_the_user_exists(client: TestClient) -> None:
    # Оба отказа выглядят одинаково, чтобы по телу ответа нельзя было понять, есть ли логин в базе.
    # Для несуществующего пользователя сервис всё равно проверяет хеш, но уже фиктивный.
    # Время ответа здесь не измеряем.
    make_user(client, "alice")
    missing = client.post("/api/v1/user/login", data=credentials("ghost", "WrongPass1"))
    wrong = client.post("/api/v1/user/login", data=credentials("alice", "WrongPass1"))

    assert missing.status_code == wrong.status_code == 401
    assert missing.json() == wrong.json() == {"detail": "Неверный email или пароль"}


def test_logout_revokes_only_the_current_token(client: TestClient) -> None:
    # Выход пишет jti токена в Redis (blacklist). Другой токен того же пользователя остаётся живым.
    user = make_user(client, "alice")
    first = auth_headers(user)["Cookie"].split("=", 1)[1]
    second = auth_headers(user)["Cookie"].split("=", 1)[1]

    response = client.post("/api/v1/user/logout", headers=cookie_header(first))

    assert response.status_code == 200
    assert response.json() == {"message": "Вы успешно вышли из системы"}
    assert "access_token" in response.headers["set-cookie"]
    # Ключ живёт не дольше самого токена: в ttl положительное число секунд.
    blacklist = [key for key in app_redis(client).store if key.startswith("blacklist:")]
    assert len(blacklist) == 1
    assert app_redis(client).ttl[blacklist[0]] is not None
    assert app_redis(client).ttl[blacklist[0]] > 0

    revoked = client.get("/api/v1/user/me", headers=cookie_header(first))
    assert revoked.status_code == 401
    assert revoked.json()["detail"] == "Токен был отозван"

    still_valid = client.get("/api/v1/user/me", headers=cookie_header(second))
    assert still_valid.status_code == 200
    assert still_valid.json()["login"] == "alice"


def test_create_user_stores_normalized_email(client: TestClient) -> None:
    # Пробелы и регистр не должны плодить разные адреса. В ответе и в базе — один и тот же вид.
    response = client.post("/api/v1/user/create", data={**credentials("alice"), "email": " Alice@Example.com "})

    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"
    stored = scalar(client, select(User).where(User.login == "alice"))
    assert isinstance(stored, User)
    assert stored.email == "alice@example.com"


def test_create_user_treats_blank_email_as_missing(client: TestClient) -> None:
    response = client.post("/api/v1/user/create", data={**credentials("alice"), "email": "   "})

    assert response.status_code == 200
    assert response.json()["email"] is None
    stored = scalar(client, select(User).where(User.login == "alice"))
    assert isinstance(stored, User)
    assert stored.email is None


def test_create_user_rejects_invalid_email(client: TestClient) -> None:
    response = client.post("/api/v1/user/create", data={**credentials("alice"), "email": "not-an-email"})

    assert response.status_code == 422
    assert "Некорректный адрес почты" in response.text
    assert count_rows(client, User) == 0


def test_create_user_allows_shared_email(client: TestClient) -> None:
    # Один адрес может быть у нескольких аккаунтов. Регистр при этом всё равно схлопывается.
    make_user(client, "alice", email="alice@example.com")

    response = client.post("/api/v1/user/create", data={**credentials("bob"), "email": "Alice@Example.com"})

    assert response.status_code == 200
    assert response.json()["login"] == "bob"
    assert response.json()["email"] == "alice@example.com"
    assert count_rows(client, User, User.email == "alice@example.com") == 2


def test_register_stores_email(client: TestClient) -> None:
    response = client.post("/api/v1/user/register", data={**credentials("alice"), "email": "alice@example.com"})

    assert response.status_code == 201
    assert response.json()["user"]["email"] == "alice@example.com"


def test_update_email(client: TestClient) -> None:
    user = make_user(client, "alice", email="old@example.com")

    response = client.patch(
        "/api/v1/user/me",
        headers=auth_headers(user),
        json={"email": " New@Example.com "},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["login"] == "alice"
    assert body["email"] == "new@example.com"
    stored = scalar(client, select(User).where(User.id == user.id))
    assert isinstance(stored, User)
    assert stored.email == "new@example.com"


def test_update_email_clears_blank_value(client: TestClient) -> None:
    user = make_user(client, "alice", email="alice@example.com")

    response = client.patch("/api/v1/user/me", headers=auth_headers(user), json={"email": "  "})

    assert response.status_code == 200
    assert response.json()["email"] is None
    stored = scalar(client, select(User).where(User.id == user.id))
    assert isinstance(stored, User)
    assert stored.email is None


def test_update_email_allows_keeping_own_address(client: TestClient) -> None:
    user = make_user(client, "alice", email="alice@example.com")

    response = client.patch(
        "/api/v1/user/me",
        headers=auth_headers(user),
        json={"email": "alice@example.com"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"


def test_update_email_allows_address_used_by_someone_else(client: TestClient) -> None:
    make_user(client, "alice", email="alice@example.com")
    bob = make_user(client, "bob", email="bob@example.com")

    response = client.patch(
        "/api/v1/user/me",
        headers=auth_headers(bob),
        json={"email": "Alice@Example.com"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"
    stored = scalar(client, select(User).where(User.id == bob.id))
    assert isinstance(stored, User)
    assert stored.email == "alice@example.com"


def test_update_email_rejects_invalid_address(client: TestClient) -> None:
    user = make_user(client, "alice")

    response = client.patch("/api/v1/user/me", headers=auth_headers(user), json={"email": "nope"})

    assert response.status_code == 422
    assert "Некорректный адрес почты" in response.text


def test_verify_sets_the_flag(client: TestClient) -> None:
    # Заглушка не шлёт письмо: запрос текущего пользователя просто включает флаг.
    user = make_user(client, "alice", email="alice@example.com")

    response = client.post("/api/v1/user/verify", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json()["verification"] is True
    assert response.json()["email"] == "alice@example.com"
    stored = scalar(client, select(User).where(User.id == user.id))
    assert isinstance(stored, User)
    assert stored.verification is True


def test_verify_requires_auth(client: TestClient) -> None:
    response = client.post("/api/v1/user/verify")

    assert response.status_code == 401


def test_update_email_requires_auth(client: TestClient) -> None:
    response = client.patch("/api/v1/user/me", json={"email": "alice@example.com"})

    assert response.status_code == 401


def test_logout_all_revokes_tokens_issued_before_it(client: TestClient) -> None:
    # logout-all запоминает метку времени. Токен с iat не новее этой метки больше не принимается.
    user = make_user(client, "alice")
    old_token = auth_headers(user)["Cookie"].split("=", 1)[1]

    response = client.post("/api/v1/user/logout-all", headers=cookie_header(old_token))

    assert response.status_code == 200
    assert response.json() == {"message": "Вы вышли со всех устройств"}
    revoked_key = f"user_revoked_at:{user.id}"
    assert revoked_key in app_redis(client).store

    rejected = client.get("/api/v1/user/me", headers=cookie_header(old_token))
    assert rejected.status_code == 401
    assert rejected.json()["detail"] == "Токен был отозван"
