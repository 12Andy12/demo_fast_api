from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.repository import wallets as repository_wallets
from fast_api.repository.models.user import User
from fast_api.repository.models.wallet import Wallet
from fast_api.schemas.wallet_request import CreateWalletRequest
from fast_api.service.errors import InvalidWalletName, WalletAlreadyExists, WalletNotFound
from fast_api.utils.log_manager import logger


async def list_wallets(session: AsyncSession, user: User) -> list[Wallet]:
    return await repository_wallets.list_wallets(session, user.id)


async def get_wallet(session: AsyncSession, user: User, wallet_name: str) -> Wallet:
    name = _require_name(wallet_name)
    wallet = await repository_wallets.get_wallet(session, user.id, name)
    if wallet is None:
        raise WalletNotFound(name)
    return wallet


async def create_wallet(session: AsyncSession, user: User, redis: Redis, wallet_request: CreateWalletRequest) -> Wallet:
    try:
        wallet = await repository_wallets.add_wallet(session, user.id, wallet_request.name, wallet_request.initial_balance)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise WalletAlreadyExists(wallet_request.name) from None
    logger.info("Created wallet '%s' with balance %s", wallet.name, wallet.balance)
    return wallet


def _require_name(wallet_name: str) -> str:
    name = wallet_name.strip()
    if not name:
        raise InvalidWalletName()
    return name
