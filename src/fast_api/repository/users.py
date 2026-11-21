from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.dependencies.security import password_hash
from fast_api.repository.models.user import User


async def get_user_by_username(session: AsyncSession, username: str) -> User | None:
    return await session.scalar(select(User).where(User.login == username))


async def get_user_by_userid(session: AsyncSession, user_id: UUID) -> User | None:
    return await session.scalar(select(User).where(User.id == user_id))


async def create_user(session: AsyncSession, login: str, password) -> User:
    _new_user = User(login=login, hashed_password=password_hash.hash(password))
    session.add(_new_user)
    await session.flush()
    return _new_user


async def set_avatar_key(session: AsyncSession, user: User, avatar_key: str | None) -> None:
    user.avatar_key = avatar_key
    await session.flush()
