from fastapi import APIRouter, Depends

from fast_api.api.dependencies.authorization import CurrentUser, get_current_user
from fast_api.api.dependencies.crypto import CurrentCoinMarketCapClient
from fast_api.schemas.cryptocyrency_response import CryptocurrencyResponse
from fast_api.service import coin_market_cap as coin_market_cap_service

router = APIRouter(prefix="/coin_market_cap", tags=["coin_market_cap"])


@router.get(
    "/cryptocurrency",
    response_model=list[CryptocurrencyResponse],
    response_model_exclude_none=True,
    dependencies=[Depends(get_current_user)],
)
async def get_cryptocurrencies(
    coin_market_cap_client: CurrentCoinMarketCapClient,
) -> list[CryptocurrencyResponse]:
    # TODO: кешировать через Redis
    return await coin_market_cap_service.get_cryptocurrencies(coin_market_cap_client)


@router.get(
    "/cryptocurrency/{currency_id}",
    response_model=CryptocurrencyResponse,
    response_model_exclude_none=True,
    dependencies=[Depends(get_current_user)],
)
async def get_cryptocurrency(
    coin_market_cap_client: CurrentCoinMarketCapClient,
    currency_id: int,
) -> CryptocurrencyResponse:
    # TODO: кешировать через Redis
    return await coin_market_cap_service.get_cryptocurrency(coin_market_cap_client, currency_id)
