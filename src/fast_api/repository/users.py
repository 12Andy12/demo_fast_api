from fast_api.repository.models.user import User
from sqlalchemy.orm import Session


def get_user(session: Session, login: str) -> User | None:
    return session.query(User).filter(User.login == login).scalar()


def create_user(session: Session, login: str) -> User:
    _new_user = User(login=login)
    session.add(_new_user)
    session.flush()
    return _new_user
