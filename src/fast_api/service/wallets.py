from fast_api.repository.database import LocalSession
from fast_api.repository.models import Wallet
from fast_api.schemas.create_wallet_request import CreateWalletRequest
from fast_api.utils.log_manager import logger
from fast_api.repository import wallets as repository_wallets
from sqlalchemy.orm import Session


def get_balance(session: Session, wallet_name: str | None = None):
    try:
        pass
    except Exception as err:
        logger.exception(f": {err}")


def create_wallet(session: Session, wallet_request: CreateWalletRequest):
    try:
        pass
        # _new_wallet: Wallet | None = repository_wallets.create_wallet(db, wallet_request.name,
        # wallet_request.initial_balance)
    except Exception as err:
        logger.exception(f": {err}")
