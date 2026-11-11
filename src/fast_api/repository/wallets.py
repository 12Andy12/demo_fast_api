from decimal import Decimal

from fast_api.repository.database import LocalSession
from fast_api.repository.models import Wallet
from fast_api.utils.log_manager import logger


def is_wallets_exist(db: LocalSession, wallet_name: str) -> bool | None:
    try:
        return db.query(Wallet).filter(Wallet.name == wallet_name).first() is not None
    except Exception as err:
        logger.exception(f"Check wallets '{wallet_name}' exist failed: {err}")
        return None


def add_income(db: LocalSession, wallet_name: str, amount: Decimal) -> Wallet | None:
    try:
        _wallet: Wallet = db.query(Wallet).filter(Wallet.name == wallet_name).first()
        _wallet.balance += amount
        return _wallet
    except Exception as err:
        logger.exception(f"Failed to income amount to '{wallet_name}': {err}")
        return None


def add_expanse(db: LocalSession, wallet_name: str, amount: Decimal) -> Wallet | None:
    try:
        _wallet: Wallet = db.query(Wallet).filter(Wallet.name == wallet_name).first()
        _wallet.balance -= amount
        db.commit()
        return _wallet
    except Exception as err:
        logger.exception(f"Failed to expanse amount to '{wallet_name}': {err}")
        return None


def get_all_wallets(db: LocalSession) -> list[Wallet] | None:
    try:
        _wallets: list[Wallet] = db.query(Wallet).all()
        return _wallets
    except Exception as err:
        logger.exception(f"Failed to get all wallets: {err}")
        return None


def get_wallet(db: LocalSession, wallet_name: str) -> Wallet | None:
    try:
        _wallet: Wallet = db.query(Wallet).filter(Wallet.name == wallet_name).first()
        return _wallet
    except Exception as err:
        logger.exception(f"Failed to find wallet '{wallet_name}': {err}")
        return None


def create_wallet(db: LocalSession, wallet_name: str, initial_balance) -> Wallet | None:
    try:
        _wallet = Wallet(name=wallet_name, balance=initial_balance)
        db.add(_wallet)
        db.flush()
        return _wallet
    except Exception as err:
        logger.exception(f"Failed to find wallet '{wallet_name}': {err}")
        return None
