from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.dependencies.authorization import create_access_token, revoke_token, revoke_all_user_tokens
from fast_api.api.dependencies.security import password_hash
from fast_api.repository.models.user import User
from fast_api.repository import users as repository_users
from fastapi import HTTPException


async def create_user(session: AsyncSession, _login, password) -> User:
    if await repository_users.get_user_by_username(session, _login):
        raise HTTPException(status_code=400, detail="User already exist")

    _new_user: User = await repository_users.create_user(session, _login, password)
    await session.commit()
    return _new_user


async def login(session: AsyncSession, _login, password) -> str:
    user: User = await repository_users.get_user_by_username(session, _login)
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
    token = create_access_token(subject=user.id)
    return token


async def logout(redis: Redis, token: str):
    await revoke_token(redis, token)
    return {"message": "Вы успешно вышли из системы"}


async def logout_all(redis: Redis, user_id: str):
    await revoke_all_user_tokens(redis, user_id)
    return {"message": "Вы успешно вышли из системы"}
