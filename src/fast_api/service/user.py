from fast_api.api.dependencies.authorization import create_access_token
from fast_api.api.dependencies.security import password_hash
from fast_api.repository.database import CurrentSession
from fast_api.repository.models.user import User
from fast_api.repository import users as repository_users
from fastapi import HTTPException


def create_user(session: CurrentSession, _login, password) -> User:
    if repository_users.get_user(session, _login):
        raise HTTPException(status_code=400, detail="User already exist")

    _new_user: User = repository_users.create_user(session, _login, password)
    session.commit()
    return _new_user


def login(session: CurrentSession, _login, password) -> str:
    user = repository_users.get_user_by_username(session, _login)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Неверный email или пароль",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    if not password_hash.verify(password, user.hashed_password):
        raise HTTPException(
            status_code=401,
            detail="Неверный email или пароль",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    return create_access_token(subject=user.id)
