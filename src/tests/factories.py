"""Сборка пользователей, кошельков и чтение базы из синхронного теста.

TestClient крутит приложение в своём event loop. portal.call выполняет
async-функцию в том же цикле, где создан sqlite-engine. Отдельный asyncio.run
получил бы другой цикл и не увидел бы таблицы.
"""

from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import cast

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.dependencies.authorization import create_access_token
from fast_api.repository import users as repository_users
from fast_api.repository.models import User, Wallet
from tests.fakes import FakeCoinMarketCap, FakeMail, FakeS3, MemoryRedis

# Подходит под правила схемы UserCreate: заглавная, строчная, цифра, длина от 8.
PASSWORD = "Secret123"


def money(value: object) -> Decimal:
    # str() одинаково читает и "10.00" из JSON, и число.
    return Decimal(str(value))


def db[T](client: TestClient, fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Открывает сессию на engine теста и возвращает то, что вернула fn."""

    async def run() -> T:
        async with client.app.state.sessionmaker() as session:
            return await fn(session)

    return cast(T, client.portal.call(run))


def _loaded[T](session: AsyncSession, obj: T) -> T:
    # close() сессии сбрасывает атрибуты. expunge оставляет уже прочитанные поля на объекте.
    session.expunge(obj)
    return obj


def make_user(
    client: TestClient,
    login: str = "tester",
    password: str = PASSWORD,
    email: str | None = None,
    verification: bool = False,
) -> User:
    async def run(session: AsyncSession) -> User:
        user = await repository_users.create_user(session, login, password, email)
        user.verification = verification
        await session.commit()
        # Читаем поля здесь: после закрытия сессии ленивая подгрузка уже невозможна.
        _ = (user.id, user.login, user.hashed_password, user.avatar_key, user.email, user.verification)
        return _loaded(session, user)

    return db(client, run)


def make_wallet(
    client: TestClient,
    user: User,
    name: str = "cash",
    balance: Decimal = Decimal("0.00"),
) -> Wallet:
    async def run(session: AsyncSession) -> Wallet:
        # Пишем модель напрямую, без ручки POST /wallets.
        wallet = Wallet(name=name, balance=balance, user_id=user.id)
        session.add(wallet)
        await session.commit()
        _ = (wallet.id, wallet.name, wallet.balance, wallet.user_id)
        return _loaded(session, wallet)

    return db(client, run)


def credentials(username: str, password: str = PASSWORD) -> dict[str, str]:
    # Ручки create, register и login читают OAuth2-форму, не JSON.
    return {"username": username, "password": password}


def auth_headers(user: User) -> dict[str, str]:
    # Текущего пользователя достают из cookie access_token. Заголовок Authorization не смотрят.
    token = create_access_token(subject=user.id)
    return {"Cookie": f"access_token={token}"}


def cookie_header(token: str) -> dict[str, str]:
    return {"Cookie": f"access_token={token}"}


def get_row(client: TestClient, model: type[object], ident: object) -> object:
    async def run(session: AsyncSession) -> object:
        obj = await session.get(model, ident)  # type: ignore[arg-type]
        if obj is not None:
            session.expunge(obj)
        return obj

    return db(client, run)


def scalar(client: TestClient, statement: object) -> object:
    async def run(session: AsyncSession) -> object:
        obj = await session.scalar(statement)  # type: ignore[arg-type]
        if obj is not None and hasattr(obj, "_sa_instance_state"):
            session.expunge(obj)
        return obj

    return db(client, run)


def scalars(client: TestClient, statement: object) -> list[object]:
    async def run(session: AsyncSession) -> list[object]:
        rows = list(await session.scalars(statement))  # type: ignore[arg-type]
        for row in rows:
            session.expunge(row)
        return rows

    return db(client, run)


def count_rows(client: TestClient, model: type[object], *criteria: object) -> int:
    from sqlalchemy import func, select

    async def run(session: AsyncSession) -> int:
        statement = select(func.count()).select_from(model)
        if criteria:
            statement = statement.where(*criteria)  # type: ignore[arg-type]
        value = await session.scalar(statement)
        return int(value or 0)

    return db(client, run)


def storage(client: TestClient) -> FakeS3:
    return cast(FakeS3, client.app.state.s3_storage)


def market(client: TestClient) -> FakeCoinMarketCap:
    return cast(FakeCoinMarketCap, client.app.state.coin_market_cap_client)


def app_redis(client: TestClient) -> MemoryRedis:
    return cast(MemoryRedis, client.app.state.redis)


def mail(client: TestClient) -> FakeMail:
    return cast(FakeMail, client.app.state.mail)
