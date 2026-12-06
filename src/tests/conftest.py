"""Общее окружение API-тестов.

На каждый тест поднимается свой TestClient:
- база — пустая sqlite в памяти, схема создаётся из моделей;
- Redis, S3 и CoinMarketCap — подмены из fakes.py;
- лимитер выключен, иначе несколько тестов с одного IP упрутся в 3/hour.

JWT подписывается ключом из .env проекта: токен, который собирает тест,
должен проходить ту же проверку, что и токен из ручки логина.
Рабочие Postgres, Redis и MinIO при этом не используются.
"""

import sqlite3
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from fastapi_cache import FastAPICache
from fastapi_cache.backends.inmemory import InMemoryBackend
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import Integer, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from fast_api.__main__ import app
from fast_api.api.dependencies.limiter import limiter
from fast_api.api.infrastructure.chat_hub import ChatHub
from fast_api.repository.database import Base, get_db
from fast_api.repository.models import Conversation, ConversationMember, Message, Operation, User, Wallet
from tests.fakes import FakeCoinMarketCap, FakeMail, FakeS3, MemoryRedis


class IsolatedMemoryBackend(InMemoryBackend):
    """Свой словарь и свой Lock на каждый тест.

    У библиотечного бэкенда хранилище и Lock — поля класса.
    Lock, взятый в цикле прошлого теста, в новом цикле падает.
    """

    def __init__(self) -> None:
        from asyncio import Lock

        self._store: dict[str, object] = {}
        self._lock = Lock()


def _sqlite_engine() -> AsyncEngine:
    # StaticPool держит одно соединение. Иначе каждая сессия получила бы свою пустую :memory:.
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection: sqlite3.Connection, _: object) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@asynccontextmanager
async def test_lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    # Ссылка на модели регистрирует таблицы в Base.metadata до create_all.
    _ = (User, Wallet, Operation, Conversation, ConversationMember, Message)
    # В Postgres это BIGINT IDENTITY. SQLite подставляет id только колонке INTEGER PRIMARY KEY.
    Message.__table__.c.id.type = Integer()
    engine = _sqlite_engine()
    # Сессия запроса и сессия проверки в тесте делят этот engine, поэтому commit виден обеим.
    _app.state.sessionmaker = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    _app.state.redis = MemoryRedis()
    _app.state.chat_heartbeat_seconds = 30
    chat_hub = ChatHub()
    _app.state.chat_hub = chat_hub
    await chat_hub.start(_app.state.redis)
    _app.state.s3_storage = FakeS3()
    _app.state.mail = FakeMail()
    _app.state.coin_market_cap_client = FakeCoinMarketCap()
    _app.state.orchestra = None
    # Обработчик 429 читает app.state.limiter. Без этой строки он упадёт, когда лимит включат.
    _app.state.limiter = limiter
    limiter.enabled = False

    FastAPICache.reset()
    FastAPICache.init(IsolatedMemoryBackend(), prefix="api-cache")
    _app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    try:
        yield
    finally:
        await chat_hub.stop()
        FastAPICache.reset()
        await engine.dispose()


async def get_test_db(request: Request) -> AsyncGenerator[AsyncSession]:
    # Та же схема, что у боевого get_db, но сессия смотрит на sqlite этого теста.
    session = request.app.state.sessionmaker()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


@pytest.fixture()
def client() -> Generator[TestClient]:
    # Подмена живёт только на время теста: импорт app не должен навсегда отрезать боевой lifespan.
    original_lifespan = app.router.lifespan_context
    app.router.lifespan_context = test_lifespan
    app.dependency_overrides[get_db] = get_test_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.router.lifespan_context = original_lifespan
        limiter.enabled = False
