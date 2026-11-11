from typing import Annotated

from fastapi import APIRouter, Path, status

from fast_api.repository.database import CurrentSession
from fast_api.repository.models.wallet import Wallet
from fast_api.schemas.create_wallet_request import CreateWalletRequest
from fast_api.schemas.wallet_response import WalletResponse
from fast_api.service import wallets as wallets_service

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.get("", response_model=list[WalletResponse])
def list_wallets(session: CurrentSession) -> list[Wallet]:
    return wallets_service.list_wallets(session)


@router.get("/{wallet_name}", response_model=WalletResponse)
def get_wallet(
    session: CurrentSession,
    wallet_name: Annotated[str, Path(min_length=1, max_length=127)],
) -> Wallet:
    return wallets_service.get_wallet(session, wallet_name)


@router.post("", response_model=WalletResponse, status_code=status.HTTP_201_CREATED)
def create_wallet(wallet: CreateWalletRequest, session: CurrentSession) -> Wallet:
    return wallets_service.create_wallet(session, wallet)
