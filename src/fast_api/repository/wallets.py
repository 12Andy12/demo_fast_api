from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from fast_api.repository.models.wallet import Wallet


def list_wallets(session: Session) -> list[Wallet]:
    return list(session.scalars(select(Wallet).order_by(Wallet.name)))


def get_wallet(session: Session, wallet_name: str) -> Wallet | None:
    return session.scalars(select(Wallet).where(Wallet.name == wallet_name)).one_or_none()


def add_wallet(session: Session, wallet_name: str, initial_balance: Decimal) -> Wallet:
    wallet = Wallet(name=wallet_name, balance=initial_balance)
    session.add(wallet)
    session.flush()
    return wallet


def adjust_balance(session: Session, wallet_name: str, delta: Decimal) -> Wallet | None:
    criteria = [Wallet.name == wallet_name]
    if delta < 0:
        criteria.append(Wallet.balance >= -delta)
    statement = update(Wallet).where(*criteria).values(balance=Wallet.balance + delta).returning(Wallet)
    return session.scalars(statement).one_or_none()
