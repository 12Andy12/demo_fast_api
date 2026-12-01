from fastapi import HTTPException, Request
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.dependencies.authorization import create_access_token, revoke_all_user_tokens, revoke_token
from fast_api.api.dependencies.security import password_hash
from fast_api.repository import users as repository_users
from fast_api.repository.models.user import User
from fast_api.schemas.user_response import UserResponse
from fast_api.service.avatars import public_avatar_url

FAKE_HASH = password_hash.hash("dummy_password_for_timing_protection")


def to_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        login=user.login,
        email=user.email,
        verification=user.verification,
        avatar_url=public_avatar_url(user.avatar_key),
    )


async def create_user(session: AsyncSession, _login: str, password: str, email: str | None = None) -> User:
    if await repository_users.get_user_by_username(session, _login):
        raise HTTPException(status_code=400, detail="User already exist")

    _new_user: User = await repository_users.create_user(session, _login, password, email)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=400, detail="User already exist") from None
    return _new_user


async def register(session: AsyncSession, _login: str, password: str, email: str | None = None) -> tuple[User, str]:
    user = await create_user(session, _login, password, email)
    return user, create_access_token(subject=user.id)


async def update_email(session: AsyncSession, user: User, email: str | None) -> User:
    await repository_users.set_email(session, user, email)
    await session.commit()
    return user


async def verify_user(session: AsyncSession, user: User) -> User:
    # Заглушка: письма нет, флаг просто включается.
    await repository_users.set_verification(session, user, True)
    await session.commit()
    return user


async def login(session: AsyncSession, _login, password) -> str:
    user: User = await repository_users.get_user_by_username(session, _login)
    if not user:
        print("нет пользователя в бд", _login, password)
        """
        Защита от Timing Attacks: При проверке несуществующего пользователя 
        вызывается функция проверки хеша на фиктивном хеше,
        чтобы время ответа сервера не выдавало наличие email в базе.
        """
        password_hash.verify(password, FAKE_HASH)
        raise HTTPException(
            status_code=401,
            detail="Неверный email или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not password_hash.verify(password, user.hashed_password):
        print("Пароль говна поел")
        raise HTTPException(
            status_code=401,
            detail="Неверный email или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token(subject=user.id)
    return token


async def logout(request: Request, redis: Redis):
    await revoke_token(request, redis)
    return {"message": "Вы успешно вышли из системы"}


async def logout_all(redis: Redis, user_id: str):
    await revoke_all_user_tokens(redis, user_id)
    return {"message": "Вы успешно вышли из системы"}
