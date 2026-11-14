from contextlib import asynccontextmanager

from fastapi import FastAPI

from fast_api.api.exception_handlers import register_exception_handlers
from fast_api.api.v1.api import api_router
from fast_api.clients.coin_market_cap_client import CoinMarketCapClient
from fast_api.repository.database import init_db
from fast_api.utils.config import settings
from fast_api.utils.log_manager import setup_logging

setup_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    init_db()
    # Создаем один экземпляр на все приложение
    coin_market_cap_client: CoinMarketCapClient = CoinMarketCapClient(
        base_url="https://pro-api.coinmarketcap.com",
        api_key=settings().COIN_MARKET_CAP_API_KEY.get_secret_value(),
    )
    _app.state.coin_market_cap_client = coin_market_cap_client
    yield
    # Закрываем aiohttp.ClientSession при выключении
    await coin_market_cap_client.close()


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)
app.include_router(api_router)


def main() -> None:
    """Запуск uvicorn с общим форматом логов, включая процесс --reload."""
    import sys

    import uvicorn.config as uvicorn_config
    import uvicorn.main as uvicorn_main

    from fast_api.utils.log_manager import uvicorn_log_config

    uvicorn_config.LOGGING_CONFIG.clear()
    uvicorn_config.LOGGING_CONFIG.update(uvicorn_log_config())
    if len(sys.argv) == 1 or sys.argv[1].startswith("-"):
        sys.argv.insert(1, "fast_api.__main__:app")
    uvicorn_main.main()


if __name__ == "__main__":
    main()
