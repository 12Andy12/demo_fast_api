from fastapi import APIRouter, Depends

from fast_api.api.dependencies.authorization import require_verified_user
from fast_api.api.dependencies.crypto import CurrentCoinMarketCapClient
from fast_api.api.dependencies.redis_client import RedisDep
from fast_api.schemas.cryptocyrency_response import CryptocurrencyResponse
from fast_api.service import coin_market_cap as coin_market_cap_service

router = APIRouter(prefix="/coin_market_cap", tags=["coin_market_cap"])


@router.get(
    "/cryptocurrency",
    response_model=list[CryptocurrencyResponse],
    response_model_exclude_none=True,
    dependencies=[Depends(require_verified_user)],
)
async def get_cryptocurrencies(
    coin_market_cap_client: CurrentCoinMarketCapClient,
    redis: RedisDep,
) -> list[CryptocurrencyResponse]:
    return await coin_market_cap_service.get_cryptocurrencies(coin_market_cap_client, redis)


@router.get(
    "/cryptocurrency/{currency_id}",
    response_model=CryptocurrencyResponse,
    response_model_exclude_none=True,
    dependencies=[Depends(require_verified_user)],
)
async def get_cryptocurrency(
    coin_market_cap_client: CurrentCoinMarketCapClient,
    redis: RedisDep,
    currency_id: int,
) -> CryptocurrencyResponse:
    return await coin_market_cap_service.get_cryptocurrency(coin_market_cap_client, redis, currency_id)
