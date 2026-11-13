import uuid
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from fast_api.repository.models import Wallet
from tests.factories import bearer, make_user, make_wallet, money


def test_create_wallet(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.post(
        "/api/v1/wallets",
        json={"name": "  cash  ", "initial_balance": "10.50"},
        headers=bearer(user),
    )

    assert response.status_code == 201
    body = response.json()
    # Пробелы по краям не сохраняются.
    assert body["name"] == "cash"
    assert money(body["balance"]) == Decimal("10.50")

    db_session.expire_all()
    stored = db_session.get(Wallet, uuid.UUID(body["id"]))
    assert stored is not None
    assert stored.user_id == user.id
    assert stored.name == "cash"
    assert stored.balance == Decimal("10.50")


def test_create_wallet_uses_zero_balance_by_default(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.post("/api/v1/wallets", json={"name": "cash"}, headers=bearer(user))

    assert response.status_code == 201
    assert money(response.json()["balance"]) == Decimal("0.00")


def test_create_wallet_rejects_empty_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.post("/api/v1/wallets", json={"name": "   "}, headers=bearer(user))

    assert response.status_code == 422
    assert db_session.query(Wallet).count() == 0


def test_create_wallet_rejects_negative_balance(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.post(
        "/api/v1/wallets",
        json={"name": "cash", "initial_balance": "-1.00"},
        headers=bearer(user),
    )

    assert response.status_code == 422
    assert db_session.query(Wallet).count() == 0


def test_create_wallet_rejects_duplicate_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    make_wallet(db_session, user, "cash")

    response = client.post("/api/v1/wallets", json={"name": "cash"}, headers=bearer(user))

    assert response.status_code == 409
    assert response.json() == {"detail": "Wallet 'cash' already exists"}
    db_session.expire_all()
    assert db_session.query(Wallet).filter(Wallet.name == "cash").count() == 1


def test_list_wallets_returns_only_own_wallets_sorted_by_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    other = make_user(db_session, "other")
    make_wallet(db_session, user, "beta", Decimal("2.00"))
    make_wallet(db_session, user, "alpha", Decimal("1.00"))
    make_wallet(db_session, other, "foreign", Decimal("9.00"))

    response = client.get("/api/v1/wallets", headers=bearer(user))

    assert response.status_code == 200
    assert [(item["name"], money(item["balance"])) for item in response.json()] == [
        ("alpha", Decimal("1.00")),
        ("beta", Decimal("2.00")),
    ]


def test_list_wallets_is_empty_without_wallets(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.get("/api/v1/wallets", headers=bearer(user))

    assert response.status_code == 200
    assert response.json() == []


def test_get_wallet(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)
    wallet = make_wallet(db_session, user, "cash", Decimal("15.00"))

    response = client.get("/api/v1/wallets/cash", headers=bearer(user))

    assert response.status_code == 200
    body = response.json()
    assert uuid.UUID(body["id"]) == wallet.id
    assert body["name"] == "cash"
    assert money(body["balance"]) == Decimal("15.00")


def test_get_wallet_rejects_unknown_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.get("/api/v1/wallets/missing", headers=bearer(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}


def test_get_wallet_hides_another_users_wallet(db_session: Session, client: TestClient) -> None:
    owner = make_user(db_session, "owner")
    stranger = make_user(db_session, "stranger")
    make_wallet(db_session, owner, "cash", Decimal("15.00"))

    response = client.get("/api/v1/wallets/cash", headers=bearer(stranger))

    # Чужой кошелёк выглядит так же, как отсутствующий.
    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'cash' not found"}


def test_get_wallet_rejects_blank_name(db_session: Session, client: TestClient) -> None:
    user = make_user(db_session)

    response = client.get("/api/v1/wallets/%20%20", headers=bearer(user))

    assert response.status_code == 400
    assert response.json() == {"detail": "Wallet name can not be empty"}
