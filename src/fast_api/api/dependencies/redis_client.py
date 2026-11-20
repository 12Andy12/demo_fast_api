from typing import AsyncGenerator, Annotated
from fastapi import Request, Depends
from redis.asyncio import ConnectionPool, Redis
from redis.maint_notifications import MaintNotificationsConfig

from fast_api.utils.config import settings


def create_redis_pool() -> ConnectionPool:
    return ConnectionPool.from_url(
        str(settings().REDIS_URL),
        decode_responses=False,  # FastAPICache хранит bytes; строки декодируем сами
        max_connections=20,
        maint_notifications_config=MaintNotificationsConfig(enabled=False),
    )


def encode_redis(value: str) -> bytes:
    return value.encode("utf-8")


def decode_redis(value: bytes | str) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return value


async def get_redis(request: Request) -> AsyncGenerator[Redis, None]:
    # Берем клиент из состояния приложения (app.state)
    yield request.app.state.redis


RedisDep = Annotated[Redis, Depends(get_redis)]
