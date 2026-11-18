from typing import Annotated

from fastapi import APIRouter, Path, status

from fast_api.api.dependencies.authorization import CurrentUser, LoginFormData
from fast_api.api.dependencies.redis_client import RedisDep
from fast_api.repository.database import CurrentSession
from fast_api.repository.models.wallet import Wallet
from fast_api.schemas.wallet_request import CreateWalletRequest
from fast_api.schemas.wallet_response import WalletResponse
from fast_api.service import wallets as wallets_service

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.get("", response_model=list[WalletResponse])
async def list_wallets(session: CurrentSession, user: CurrentUser) -> list[Wallet]:
    return await wallets_service.list_wallets(session, user)


@router.get("/{wallet_name}", response_model=WalletResponse)
async def get_wallet(
    session: CurrentSession,
    user: CurrentUser,
    wallet_name: Annotated[str, Path(min_length=1, max_length=127)],
) -> Wallet:
    return await wallets_service.get_wallet(session, user, wallet_name)


@router.post("", response_model=WalletResponse, status_code=status.HTTP_201_CREATED)
async def create_wallet(
    wallet: CreateWalletRequest,
    redis: RedisDep,
    session: CurrentSession,
    user: CurrentUser
) -> Wallet:
    return await wallets_service.create_wallet(session, user, redis, wallet)
