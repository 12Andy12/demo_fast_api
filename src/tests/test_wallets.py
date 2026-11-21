"""Кошельки: создание, список, карточка и кеш списка.

Список и карточка обёрнуты в fastapi-cache. Ключ строится из id пользователя и имени,
поэтому ответы разных людей не смешиваются. Запись (создание кошелька, операция)
чистит namespace wallets.
"""

import uuid
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.v1.endpoints.wallets import wallets_cache_key
from fast_api.repository.models import Wallet
from tests.factories import auth_headers, count_rows, db, get_row, make_user, make_wallet, money


def test_create_wallet(client: TestClient) -> None:
    user = make_user(client)

    response = client.post(
        "/api/v1/wallets",
        json={"name": "  cash  ", "initial_balance": "10.50"},
        headers=auth_headers(user),
    )

    assert response.status_code == 201
    body = response.json()
    # Пробелы по краям не сохраняются.
    assert body["name"] == "cash"
    assert money(body["balance"]) == Decimal("10.50")

    stored = get_row(client, Wallet, uuid.UUID(body["id"]))
    assert isinstance(stored, Wallet)
    assert stored.user_id == user.id
    assert stored.name == "cash"
    assert stored.balance == Decimal("10.50")


def test_create_wallet_uses_zero_balance_by_default(client: TestClient) -> None:
    user = make_user(client)

    response = client.post("/api/v1/wallets", json={"name": "cash"}, headers=auth_headers(user))

    assert response.status_code == 201
    assert money(response.json()["balance"]) == Decimal("0.00")


def test_create_wallet_rejects_empty_name(client: TestClient) -> None:
    user = make_user(client)

    response = client.post("/api/v1/wallets", json={"name": "   "}, headers=auth_headers(user))

    assert response.status_code == 422
    assert count_rows(client, Wallet) == 0


def test_create_wallet_rejects_negative_balance(client: TestClient) -> None:
    user = make_user(client)

    response = client.post(
        "/api/v1/wallets",
        json={"name": "cash", "initial_balance": "-1.00"},
        headers=auth_headers(user),
    )

    assert response.status_code == 422
    assert count_rows(client, Wallet) == 0


def test_create_wallet_rejects_too_many_decimal_places(client: TestClient) -> None:
    # В схеме две цифры после запятой. Лишняя — ошибка разбора, строка не создаётся.
    user = make_user(client)

    response = client.post(
        "/api/v1/wallets",
        json={"name": "cash", "initial_balance": "10.555"},
        headers=auth_headers(user),
    )

    assert response.status_code == 422
    assert count_rows(client, Wallet) == 0


def test_create_wallet_rejects_too_long_name(client: TestClient) -> None:
    user = make_user(client)

    response = client.post("/api/v1/wallets", json={"name": "a" * 128}, headers=auth_headers(user))

    assert response.status_code == 422
    assert count_rows(client, Wallet) == 0


def test_create_wallet_rejects_duplicate_name(client: TestClient) -> None:
    user = make_user(client)
    make_wallet(client, user, "cash")

    response = client.post("/api/v1/wallets", json={"name": "cash"}, headers=auth_headers(user))

    assert response.status_code == 409
    assert response.json() == {"detail": "Wallet 'cash' already exists"}
    assert count_rows(client, Wallet, Wallet.name == "cash") == 1


def test_list_wallets_returns_only_own_wallets_sorted_by_name(client: TestClient) -> None:
    user = make_user(client)
    other = make_user(client, "other")
    make_wallet(client, user, "beta", Decimal("2.00"))
    make_wallet(client, user, "alpha", Decimal("1.00"))
    make_wallet(client, other, "foreign", Decimal("9.00"))

    response = client.get("/api/v1/wallets", headers=auth_headers(user))

    assert response.status_code == 200
    assert [(item["name"], money(item["balance"])) for item in response.json()] == [
        ("alpha", Decimal("1.00")),
        ("beta", Decimal("2.00")),
    ]


def test_list_wallets_is_empty_without_wallets(client: TestClient) -> None:
    user = make_user(client)

    response = client.get("/api/v1/wallets", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json() == []


def test_get_wallet(client: TestClient) -> None:
    user = make_user(client)
    wallet = make_wallet(client, user, "cash", Decimal("15.00"))

    response = client.get("/api/v1/wallets/cash", headers=auth_headers(user))

    assert response.status_code == 200
    body = response.json()
    assert uuid.UUID(body["id"]) == wallet.id
    assert body["name"] == "cash"
    assert money(body["balance"]) == Decimal("15.00")


def test_get_wallet_strips_name(client: TestClient) -> None:
    # Имя в пути обрезается в сервисе. Пробелы по краям не мешают найти кошелёк.
    user = make_user(client)
    make_wallet(client, user, "cash", Decimal("15.00"))

    response = client.get("/api/v1/wallets/%20cash%20", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json()["name"] == "cash"


def test_get_wallet_rejects_unknown_name(client: TestClient) -> None:
    user = make_user(client)

    response = client.get("/api/v1/wallets/missing", headers=auth_headers(user))

    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'missing' not found"}


def test_get_wallet_hides_another_users_wallet(client: TestClient) -> None:
    owner = make_user(client, "owner")
    stranger = make_user(client, "stranger")
    make_wallet(client, owner, "cash", Decimal("15.00"))

    response = client.get("/api/v1/wallets/cash", headers=auth_headers(stranger))

    # Чужой кошелёк отвечает так же, как отсутствующий.
    assert response.status_code == 404
    assert response.json() == {"detail": "Wallet 'cash' not found"}


def test_get_wallet_rejects_blank_name(client: TestClient) -> None:
    user = make_user(client)

    response = client.get("/api/v1/wallets/%20%20", headers=auth_headers(user))

    assert response.status_code == 400
    assert response.json() == {"detail": "Wallet name can not be empty"}


def test_wallet_list_cache_is_per_user(client: TestClient) -> None:
    # Сначала в кеш попадает список other. Запрос alice не должен получить этот ответ.
    user = make_user(client)
    other = make_user(client, "other")
    make_wallet(client, other, "foreign", Decimal("9.00"))

    foreign = client.get("/api/v1/wallets", headers=auth_headers(other))
    own = client.get("/api/v1/wallets", headers=auth_headers(user))

    assert foreign.status_code == 200
    assert [item["name"] for item in foreign.json()] == ["foreign"]
    assert own.status_code == 200
    assert own.json() == []


def test_wallet_list_stays_cached_until_a_write(client: TestClient) -> None:
    # Первый GET кладёт ответ в кеш. Прямая правка баланса в базе его не сбрасывает.
    # Создание другого кошелька чистит весь namespace wallets, и следующий GET читает базу.
    user = make_user(client)
    created = client.post(
        "/api/v1/wallets",
        json={"name": "cash", "initial_balance": "10.00"},
        headers=auth_headers(user),
    )
    assert created.status_code == 201

    first = client.get("/api/v1/wallets", headers=auth_headers(user))
    assert first.headers["x-fastapi-cache"] == "MISS"
    assert money(first.json()[0]["balance"]) == Decimal("10.00")

    async def change_balance(session: AsyncSession) -> None:
        wallet = await session.scalar(select(Wallet).where(Wallet.user_id == user.id, Wallet.name == "cash"))
        assert wallet is not None
        wallet.balance = Decimal("50.00")
        await session.commit()

    db(client, change_balance)

    cached = client.get("/api/v1/wallets", headers=auth_headers(user))
    assert cached.headers["x-fastapi-cache"] == "HIT"
    assert money(cached.json()[0]["balance"]) == Decimal("10.00")

    other = client.post("/api/v1/wallets", json={"name": "bank"}, headers=auth_headers(user))
    assert other.status_code == 201

    fresh = client.get("/api/v1/wallets", headers=auth_headers(user))
    assert fresh.headers["x-fastapi-cache"] == "MISS"
    assert [(item["name"], money(item["balance"])) for item in fresh.json()] == [
        ("bank", Decimal("0.00")),
        ("cash", Decimal("50.00")),
    ]


def test_get_wallet_stays_cached_until_a_write(client: TestClient) -> None:
    # Карточка кешируется отдельно от списка, но лежит в том же namespace и сбрасывается вместе с ним.
    user = make_user(client)
    client.post(
        "/api/v1/wallets",
        json={"name": "cash", "initial_balance": "10.00"},
        headers=auth_headers(user),
    )
    first = client.get("/api/v1/wallets/cash", headers=auth_headers(user))
    assert first.headers["x-fastapi-cache"] == "MISS"

    async def change_balance(session: AsyncSession) -> None:
        wallet = await session.scalar(select(Wallet).where(Wallet.user_id == user.id, Wallet.name == "cash"))
        assert wallet is not None
        wallet.balance = Decimal("50.00")
        await session.commit()

    db(client, change_balance)

    cached = client.get("/api/v1/wallets/cash", headers=auth_headers(user))
    assert cached.headers["x-fastapi-cache"] == "HIT"
    assert money(cached.json()["balance"]) == Decimal("10.00")

    client.post("/api/v1/wallets", json={"name": "bank"}, headers=auth_headers(user))
    fresh = client.get("/api/v1/wallets/cash", headers=auth_headers(user))
    assert fresh.headers["x-fastapi-cache"] == "MISS"
    assert money(fresh.json()["balance"]) == Decimal("50.00")


def test_wallets_cache_key_uses_user_id_and_wallet_name() -> None:
    # key_builder получает kwargs эндпоинта. Сессия и сам объект User каждый запрос новые,
    # в ключ из них берётся только id. Имя кошелька отличает карточку от списка и карточки друг от друга.

    def endpoint() -> None:
        return None

    class UserLike:
        def __init__(self, user_id: str) -> None:
            self.id = user_id

    same_a = wallets_cache_key(
        endpoint,
        "api-cache:wallets",
        kwargs={"session": object(), "user": UserLike("1"), "wallet_name": "cash"},
    )
    same_b = wallets_cache_key(
        endpoint,
        "api-cache:wallets",
        kwargs={"session": object(), "user": UserLike("1"), "wallet_name": "cash"},
    )
    other_user = wallets_cache_key(
        endpoint,
        "api-cache:wallets",
        kwargs={"session": object(), "user": UserLike("2"), "wallet_name": "cash"},
    )
    other_name = wallets_cache_key(
        endpoint,
        "api-cache:wallets",
        kwargs={"user": UserLike("1"), "wallet_name": "bank"},
    )
    listing = wallets_cache_key(endpoint, "api-cache:wallets", kwargs={"user": UserLike("1")})

    assert same_a == same_b
    assert len({same_a, other_user, other_name, listing}) == 4
