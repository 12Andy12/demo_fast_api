from decimal import Decimal

from sqlalchemy.orm import Session

from fast_api.repository.models import User, Wallet


def money(value: object) -> Decimal:
    # str() одинаково читает и "10.00" из JSON, и число.
    return Decimal(str(value))


def make_user(session: Session, login: str = "tester") -> User:
    user = User(login=login)
    session.add(user)
    # commit отпускает savepoint: пользователь остаётся видимым для запроса.
    session.commit()
    return user


def bearer(user: User) -> dict[str, str]:
    # Токен — логин, его ищет get_current_user.
    return {"Authorization": f"Bearer {user.login}"}


def make_wallet(
    session: Session,
    user: User,
    name: str = "cash",
    balance: Decimal = Decimal("0.00"),
) -> Wallet:
    wallet = Wallet(name=name, balance=balance, user=user)
    session.add(wallet)
    session.commit()
    return wallet
