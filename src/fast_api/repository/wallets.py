import uuid
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.repository.models.wallet import Wallet


async def list_wallets(session: AsyncSession, user_id: uuid.UUID) -> list[Wallet]:
    result = await session.scalars(select(Wallet).where(Wallet.user_id == user_id).order_by(Wallet.name))
    return list(result)


async def get_wallet(session: AsyncSession, user_id: uuid.UUID, wallet_name: str) -> Wallet | None:
    result = await session.scalars(select(Wallet).where(Wallet.user_id == user_id, Wallet.name == wallet_name))
    return result.one_or_none()


async def add_wallet(session: AsyncSession, user_id: uuid.UUID, wallet_name: str, initial_balance: Decimal) -> Wallet:
    wallet = Wallet(name=wallet_name, balance=initial_balance, user_id=user_id)
    session.add(wallet)
    await session.flush()
    return wallet


async def adjust_balance(session: AsyncSession, user_id: uuid.UUID, wallet_name: str, delta: Decimal) -> Wallet | None:
    criteria = [Wallet.name == wallet_name, Wallet.user_id == user_id]
    if delta < 0:
        criteria.append(Wallet.balance >= -delta)
    statement = update(Wallet).where(*criteria).values(balance=Wallet.balance + delta).returning(Wallet)
    result = await session.scalars(statement)
    return result.one_or_none()
