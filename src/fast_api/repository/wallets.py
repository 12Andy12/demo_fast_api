import uuid
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from fast_api.repository.models.wallet import Wallet


def list_wallets(session: Session, user_id: uuid.UUID) -> list[Wallet]:
    return list(session.scalars(select(Wallet).where(Wallet.user_id == user_id).order_by(Wallet.name)))


def get_wallet(session: Session, user_id: uuid.UUID, wallet_name: str) -> Wallet | None:
    return session.scalars(select(Wallet).where(Wallet.user_id == user_id, Wallet.name == wallet_name)).one_or_none()


def add_wallet(session: Session, user_id: uuid.UUID, wallet_name: str, initial_balance: Decimal) -> Wallet:
    wallet = Wallet(name=wallet_name, balance=initial_balance, user_id=user_id)
    session.add(wallet)
    session.flush()
    return wallet


def adjust_balance(session: Session, user_id: uuid.UUID, wallet_name: str, delta: Decimal) -> Wallet | None:
    criteria = [Wallet.name == wallet_name, Wallet.user_id == user_id]
    if delta < 0:
        criteria.append(Wallet.balance >= -delta)
    statement = update(Wallet).where(*criteria).values(balance=Wallet.balance + delta).returning(Wallet)
    return session.scalars(statement).one_or_none()
