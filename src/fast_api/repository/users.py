from uuid import UUID

from sqlalchemy import select

from fast_api.api.dependencies.security import password_hash
from fast_api.repository.models.user import User
from sqlalchemy.orm import Session


def get_user(session: Session, login: str) -> User | None:
    return session.query(User).filter(User.login == login).scalar()


def get_user_by_username(session: Session, username: str) -> User | None:
    return session.scalar(select(User).where(User.login == username))


def get_user_by_userid(session: Session, user_id: UUID) -> User | None:
    return session.scalar(select(User).where(User.id == user_id))


def create_user(session: Session, login: str, password) -> User:
    _new_user = User(login=login, hashed_password=password_hash.hash(password))
    session.add(_new_user)
    session.flush()
    return _new_user
