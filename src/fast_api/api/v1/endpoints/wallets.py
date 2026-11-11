from typing import Annotated

from fast_api.repository.database import get_db, CurrentSession
from fastapi import APIRouter

from fast_api.schemas.create_wallet_request import CreateWalletRequest
from fast_api.service import wallets as wallets_service
from sqlalchemy.orm import Session

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.get("/get")
def get_balance(wallet_name: str | None = None, *, session: CurrentSession):
    wallets_service.get_balance(session, wallet_name)


@router.post("/create")
def create_wallet(wallet: CreateWalletRequest, session: CurrentSession):
    wallets_service.create_wallet(session, wallet)
