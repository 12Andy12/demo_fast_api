import json

from fastapi import HTTPException
from redis.asyncio import Redis

from fast_api.api.dependencies.redis_client import decode_redis, encode_redis
from fast_api.clients.coin_market_cap_client import CoinMarketCapClient
from fast_api.schemas.cryptocyrency_response import CryptocurrencyResponse

_CACHE_TTL_SECONDS = 60
_LISTINGS_KEY = "cmc:listings"
_CURRENCY_KEY = "cmc:currency:{currency_id}"


def _one(raw: object) -> dict | None:
    # quotes/latest тоже отдаёт data массивом, даже для одного id.
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if not isinstance(raw, dict):
        return None
    return raw


def _loads(raw: bytes | str) -> object:
    return json.loads(decode_redis(raw))


def _dumps(payload: object) -> bytes:
    return encode_redis(json.dumps(payload))


async def get_cryptocurrencies(
    coin_market_cap_client: CoinMarketCapClient,
    redis: Redis,
) -> list[CryptocurrencyResponse]:
    cached = await redis.get(_LISTINGS_KEY)
    if cached is not None:
        payload = _loads(cached)
        if isinstance(payload, list):
            return [CryptocurrencyResponse.model_validate(item) for item in payload]

    cryptocurrencies = await coin_market_cap_client.get_listings()
    if not cryptocurrencies:
        raise HTTPException(status_code=404, detail="Cryptocurrencies not found")
    result = [CryptocurrencyResponse.model_validate(item) for item in cryptocurrencies]
    await redis.set(
        _LISTINGS_KEY,
        _dumps([item.model_dump(mode="json") for item in result]),
        ex=_CACHE_TTL_SECONDS,
    )
    return result


async def get_cryptocurrency(
    coin_market_cap_client: CoinMarketCapClient,
    redis: Redis,
    currency_id: int,
) -> CryptocurrencyResponse:
    key = _CURRENCY_KEY.format(currency_id=currency_id)
    cached = await redis.get(key)
    if cached is not None:
        payload = _loads(cached)
        if isinstance(payload, dict):
            return CryptocurrencyResponse.model_validate(payload)

    cryptocurrency = _one(await coin_market_cap_client.get_currency(currency_id))
    if cryptocurrency is None:
        raise HTTPException(status_code=404, detail="Cryptocurrency not found")
    result = CryptocurrencyResponse.model_validate(cryptocurrency)
    await redis.set(key, _dumps(result.model_dump(mode="json")), ex=_CACHE_TTL_SECONDS)
    return result
