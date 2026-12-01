"""Курсы CoinMarketCap.

Сервис сначала читает Redis. Попадание в кеш не вызывает клиент.
Пустой ответ API не кешируется: следующий запрос пробует снова.
Кривой JSON в кеше тоже не используется, сервис идёт в клиент.
"""

import json
from decimal import Decimal

from fastapi.testclient import TestClient

from fast_api.api.dependencies.redis_client import encode_redis
from fast_api.service import coin_market_cap as cmc_service
from tests.factories import app_redis, auth_headers, make_user, market


def _listing(currency_id: int = 1, name: str = "Bitcoin") -> dict[str, object]:
    # Лишнее поле ignored схема отбрасывает (extra=ignore). quote обязателен.
    return {
        "id": currency_id,
        "name": name,
        "symbol": "BTC",
        "slug": "bitcoin",
        "cmc_rank": 1,
        "quote": [{"id": 2781, "symbol": "USD", "price": "100.50"}],
        "ignored": "drop me",
    }


def test_listings_are_cached_for_one_minute(client: TestClient) -> None:
    # Второй GET не увеличивает счётчик клиента: ответ взят из Redis по ключу cmc:listings.
    user = make_user(client, verification=True)
    market(client).listings = [_listing()]

    first = client.get("/api/v1/coin_market_cap/cryptocurrency", headers=auth_headers(user))
    second = client.get("/api/v1/coin_market_cap/cryptocurrency", headers=auth_headers(user))

    assert first.status_code == 200
    assert second.json() == first.json()
    body = first.json()[0]
    assert body["name"] == "Bitcoin"
    assert "ignored" not in body
    assert Decimal(str(body["quote"][0]["price"])) == Decimal("100.50")
    assert market(client).listing_calls == 1
    assert app_redis(client).ttl[cmc_service._LISTINGS_KEY] == cmc_service._CACHE_TTL_SECONDS


def test_empty_listings_are_not_cached(client: TestClient) -> None:
    # 404 не записывается в Redis, поэтому следующий запрос снова идёт в клиент.
    user = make_user(client, verification=True)
    market(client).listings = []

    first = client.get("/api/v1/coin_market_cap/cryptocurrency", headers=auth_headers(user))
    second = client.get("/api/v1/coin_market_cap/cryptocurrency", headers=auth_headers(user))

    assert first.status_code == 404
    assert first.json() == {"detail": "Cryptocurrencies not found"}
    assert second.status_code == 404
    assert market(client).listing_calls == 2
    assert cmc_service._LISTINGS_KEY not in app_redis(client).store


def test_listings_ignore_cache_that_is_not_a_list(client: TestClient) -> None:
    # В ключе лежит объект, а сервис ждёт список. Такой кеш пропускается, данные берутся у клиента.
    user = make_user(client, verification=True)
    app_redis(client).store[cmc_service._LISTINGS_KEY] = encode_redis(json.dumps({"unexpected": True}))
    market(client).listings = [_listing()]

    response = client.get("/api/v1/coin_market_cap/cryptocurrency", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json()[0]["id"] == 1
    assert market(client).listing_calls == 1


def test_currency_accepts_list_or_object_and_then_uses_cache(client: TestClient) -> None:
    # quotes/latest иногда отдаёт data массивом, иногда одним объектом. _one понимает оба варианта.
    # Повтор того же id читает Redis и клиент больше не зовётся.
    user = make_user(client, verification=True)
    market(client).currencies[1] = [_listing(1)]
    market(client).currencies[2] = _listing(2, name="Ether")

    as_list = client.get("/api/v1/coin_market_cap/cryptocurrency/1", headers=auth_headers(user))
    again = client.get("/api/v1/coin_market_cap/cryptocurrency/1", headers=auth_headers(user))
    as_object = client.get("/api/v1/coin_market_cap/cryptocurrency/2", headers=auth_headers(user))

    assert as_list.status_code == 200
    assert as_list.json()["id"] == 1
    assert "ignored" not in as_list.json()
    assert again.json() == as_list.json()
    assert as_object.status_code == 200
    assert as_object.json()["name"] == "Ether"
    assert market(client).currency_calls == 2
    key = cmc_service._CURRENCY_KEY.format(currency_id=1)
    assert app_redis(client).ttl[key] == cmc_service._CACHE_TTL_SECONDS


def test_currency_not_found(client: TestClient) -> None:
    user = make_user(client, verification=True)
    market(client).currencies[3] = []
    market(client).currencies[4] = "nope"

    empty = client.get("/api/v1/coin_market_cap/cryptocurrency/3", headers=auth_headers(user))
    garbage = client.get("/api/v1/coin_market_cap/cryptocurrency/4", headers=auth_headers(user))

    assert empty.status_code == 404
    assert empty.json() == {"detail": "Cryptocurrency not found"}
    assert garbage.status_code == 404
    assert garbage.json() == {"detail": "Cryptocurrency not found"}


def test_currency_ignores_cache_that_is_not_an_object(client: TestClient) -> None:
    # Для одной монеты в кеше должен лежать объект. Список считается промахом.
    user = make_user(client, verification=True)
    key = cmc_service._CURRENCY_KEY.format(currency_id=5)
    app_redis(client).store[key] = encode_redis(json.dumps([_listing(5)]))
    market(client).currencies[5] = _listing(5)

    response = client.get("/api/v1/coin_market_cap/cryptocurrency/5", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json()["id"] == 5
    assert market(client).currency_calls == 1


def test_cryptocurrency_rejects_unverified_user(client: TestClient) -> None:
    user = make_user(client)

    response = client.get("/api/v1/coin_market_cap/cryptocurrency", headers=auth_headers(user))

    assert response.status_code == 403
    assert response.json()["detail"] == "Почта не подтверждена"
    assert market(client).currency_calls == 0


def test_currency_id_must_be_an_integer(client: TestClient) -> None:
    user = make_user(client, verification=True)

    response = client.get("/api/v1/coin_market_cap/cryptocurrency/abc", headers=auth_headers(user))

    assert response.status_code == 422
    assert market(client).currency_calls == 0
