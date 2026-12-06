from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_cache import FastAPICache
from fastapi_cache.backends.redis import RedisBackend
from prometheus_fastapi_instrumentator import Instrumentator
from redis.asyncio import Redis
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from fast_api.api.dependencies.limiter import limiter
from fast_api.api.dependencies.redis_client import create_redis_pool
from fast_api.api.exception_handlers import register_exception_handlers
from fast_api.api.infrastructure.chat_hub import ChatHub
from fast_api.api.v1.api import api_router
from fast_api.clients.coin_market_cap_client import CoinMarketCapClient
from fast_api.clients.mail_publisher import FastStreamMailPublisher
from fast_api.clients.orchestra import OrchestraClient
from fast_api.clients.s3_storage import S3Storage

# from fast_api.repository.database import init_db
from fast_api.utils.config import settings
from fast_api.utils.log_manager import setup_logging

ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5177",
    "http://127.0.0.1:5177",
]

setup_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    # await init_db()
    # Создаем один экземпляр на все приложение
    coin_market_cap_client: CoinMarketCapClient = CoinMarketCapClient(
        base_url="https://pro-api.coinmarketcap.com",
        api_key=settings().COIN_MARKET_CAP_API_KEY.get_secret_value(),
    )
    _app.state.coin_market_cap_client = coin_market_cap_client

    pool = create_redis_pool()
    redis_client = Redis(connection_pool=pool)
    await redis_client.ping()  # Упадет при старте, если Redis недоступен
    _app.state.redis = redis_client
    chat_hub = ChatHub()
    _app.state.chat_hub = chat_hub
    await chat_hub.start(redis_client)

    s3_storage = S3Storage.from_settings()
    await s3_storage.connect()
    _app.state.s3_storage = s3_storage

    mail = FastStreamMailPublisher(settings().RABBITMQ_URL)
    await mail.connect()
    _app.state.mail = mail

    orchestra = OrchestraClient(
        settings().ORCHESTRA_URL,
        settings().ORCHESTRA_SERVICE_TOKEN.get_secret_value(),
    )
    _app.state.orchestra = orchestra if orchestra.configured else None
    # Клиент Redis создаётся заново на каждый lifespan, бэкенд кеша должен смотреть на него.
    FastAPICache.reset()
    FastAPICache.init(RedisBackend(redis_client), prefix="api-cache")

    _app.state.limiter = limiter
    _app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    yield
    # Закрываем aiohttp.ClientSession при выключении
    await chat_hub.stop()
    await coin_market_cap_client.close()
    await s3_storage.close()
    await mail.close()
    await orchestra.close()
    await redis_client.aclose()
    await pool.aclose()


app = FastAPI(lifespan=lifespan)
register_exception_handlers(app)

# Автоматически создаст эндпоинт /metrics со всеми HTTP-метриками
Instrumentator().instrument(app).expose(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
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
    # Иначе uvicorn включает permessage-deflate с окном 12 бит, и Safari не может отправить кадр.
    if "--ws-per-message-deflate" not in sys.argv:
        sys.argv.extend(["--ws-per-message-deflate", "false"])
    uvicorn_main.main()


if __name__ == "__main__":
    main()
