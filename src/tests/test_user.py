import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from fast_api.repository.models import User
from tests.factories import bearer, make_user


def test_create_user(db_session: Session, client: TestClient) -> None:
    response = client.post("/api/v1/user/create", json={"login": "alice"})

    # У создания пользователя статус не переопределён, поэтому это 200.
    assert response.status_code == 200
    body = response.json()
    assert body["login"] == "alice"

    db_session.expire_all()
    stored = db_session.query(User).filter(User.login == "alice").one()
    # id в ответе должен быть id сохранённой строки.
    assert uuid.UUID(body["id"]) == stored.id


def test_create_user_rejects_duplicate_login(db_session: Session, client: TestClient) -> None:
    make_user(db_session, "alice")

    response = client.post("/api/v1/user/create", json={"login": "alice"})

    assert response.status_code == 400
    assert response.json() == {"detail": "User already exist"}
    db_session.expire_all()
    # Повтор не должен создать вторую строку.
    assert db_session.query(User).filter(User.login == "alice").count() == 1


def test_create_user_rejects_missing_login(client: TestClient) -> None:
    response = client.post("/api/v1/user/create", json={})

    assert response.status_code == 422


def test_get_me(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session, "alice")
    make_user(db_session, "bob")

    response = client.get("/api/v1/user/users/me", headers=bearer(user))

    assert response.status_code == 200
    body = response.json()
    # Токен alice не должен вернуть bob.
    assert body["login"] == "alice"
    assert uuid.UUID(body["id"]) == user.id


def test_get_me_rejects_unknown_token(client: TestClient) -> None:
    response = client.get("/api/v1/user/users/me", headers={"Authorization": "Bearer nobody"})

    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}
