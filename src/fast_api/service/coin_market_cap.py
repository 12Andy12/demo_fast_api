from fastapi import HTTPException

from fast_api.clients.coin_market_cap_client import CoinMarketCapClient
from fast_api.schemas.cryptocyrency_response import CryptocurrencyResponse


def _one(raw: object) -> dict | None:
    # quotes/latest тоже отдаёт data массивом, даже для одного id.
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if not isinstance(raw, dict):
        return None
    return raw


async def get_cryptocurrencies(
    coin_market_cap_client: CoinMarketCapClient,
) -> list[CryptocurrencyResponse]:
    print("qwewqeqweqwe")
    cryptocurrencies = await coin_market_cap_client.get_listings()
    if not cryptocurrencies:
        raise HTTPException(status_code=404, detail="Cryptocurrencies not found")
    return [CryptocurrencyResponse.model_validate(item) for item in cryptocurrencies]


async def get_cryptocurrency(
    coin_market_cap_client: CoinMarketCapClient,
    currency_id: int,
) -> CryptocurrencyResponse:
    cryptocurrency = _one(await coin_market_cap_client.get_currency(currency_id))
    if cryptocurrency is None:
        raise HTTPException(status_code=404, detail="Cryptocurrency not found")
    return CryptocurrencyResponse.model_validate(cryptocurrency)
