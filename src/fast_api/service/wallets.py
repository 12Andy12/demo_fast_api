from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from fast_api.repository import wallets as repository_wallets
from fast_api.repository.models.wallet import Wallet
from fast_api.schemas.create_wallet_request import CreateWalletRequest
from fast_api.service.errors import InvalidWalletName, WalletAlreadyExists, WalletNotFound
from fast_api.utils.log_manager import logger


def list_wallets(session: Session) -> list[Wallet]:
    return repository_wallets.list_wallets(session)


def get_wallet(session: Session, wallet_name: str) -> Wallet:
    name = _require_name(wallet_name)
    wallet = repository_wallets.get_wallet(session, name)
    if wallet is None:
        raise WalletNotFound(name)
    return wallet


def create_wallet(session: Session, wallet_request: CreateWalletRequest) -> Wallet:
    try:
        wallet = repository_wallets.add_wallet(session, wallet_request.name, wallet_request.initial_balance)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise WalletAlreadyExists(wallet_request.name) from None
    logger.info("Created wallet '%s' with balance %s", wallet.name, wallet.balance)
    return wallet


def _require_name(wallet_name: str) -> str:
    name = wallet_name.strip()
    if not name:
        raise InvalidWalletName()
    return name
