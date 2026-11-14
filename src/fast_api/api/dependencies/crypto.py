from typing import Annotated
from fastapi import Depends, Request

from fast_api.clients.coin_market_cap_client import CoinMarketCapClient


def get_coin_market_cap_client(request: Request) -> CoinMarketCapClient:
    return request.app.state.coin_market_cap_client


# Создаем готовый тип для клиента
CurrentCoinMarketCapClient = Annotated[CoinMarketCapClient, Depends(get_coin_market_cap_client)]
