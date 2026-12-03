import json
import secrets
from urllib.parse import quote
from uuid import UUID

from fastapi import HTTPException, Request
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.dependencies.authorization import create_access_token, revoke_all_user_tokens, revoke_token
from fast_api.api.dependencies.redis_client import decode_redis
from fast_api.api.dependencies.security import password_hash
from fast_api.clients.mail_publisher import MailPublishError, MailPublisher, OutgoingMail
from fast_api.repository import users as repository_users
from fast_api.repository.models.user import User
from fast_api.schemas.user_response import UserResponse
from fast_api.service.avatars import public_avatar_url
from fast_api.utils.config import settings

_VERIFY_TTL_SECONDS = 60 * 60 * 24
_VERIFY_COOLDOWN_SECONDS = 60
_CONFIRM_PATH = "/email/confirm"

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


async def update_email(session: AsyncSession, redis: Redis, user: User, email: str | None) -> User:
    if user.email == email:
        return user
    await repository_users.set_email(session, user, email)
    await repository_users.set_verification(session, user, False)
    await _drop_user_token(redis, user.id)
    await redis.delete(_cooldown_key(user.id))
    await session.commit()
    return user


def _token_key(token: str) -> str:
    return f"email_verify:{token}"


def _user_token_key(user_id: UUID) -> str:
    return f"email_verify_user:{user_id}"


def _cooldown_key(user_id: UUID) -> str:
    return f"email_verify_cooldown:{user_id}"


def confirm_link(request: Request, token: str) -> str:
    return f"{public_origin(request)}{_CONFIRM_PATH}?token={quote(token)}"


def public_origin(request: Request) -> str:
    """Сайт, с которого заказали письмо. Иначе ссылка ведёт на запасной PUBLIC_SITE_URL."""
    host = _forwarded(request.headers.get("x-forwarded-host"))
    proto = _forwarded(request.headers.get("x-forwarded-proto")).lower()
    if proto in {"http", "https"} and _is_site_host(host):
        return f"{proto}://{host}"
    return settings().PUBLIC_SITE_URL.rstrip("/")


def _forwarded(value: str | None) -> str:
    if not value:
        return ""
    return value.split(",", 1)[0].strip()


def _is_site_host(host: str) -> bool:
    if not host or any(char in host for char in " /\\@"):
        return False
    name, _, port = host.partition(":")
    if name.lower() in {"app", "testserver"}:
        return False
    # 8000 — сам API. Ссылка должна открывать сайт, а не этот порт.
    return not (port == "8000" and name.lower() in {"localhost", "127.0.0.1"})


async def request_email_verification(
    redis: Redis,
    mail: MailPublisher,
    user: User,
    request: Request,
) -> User:
    if user.verification:
        return user
    email = user.email
    if not email:
        raise HTTPException(status_code=400, detail="Укажите почту")
    if await redis.get(_cooldown_key(user.id)) is not None:
        raise HTTPException(status_code=429, detail="Письмо уже отправлено. Повторите через минуту")

    token = secrets.token_urlsafe(32)
    await _store_token(redis, user, token, email)
    try:
        await mail.publish(
            OutgoingMail(
                to=email,
                template="verify_email",
                context={"login": user.login, "confirm_url": confirm_link(request, token)},
            )
        )
    except MailPublishError:
        await _drop_token(redis, user.id, token)
        raise HTTPException(status_code=503, detail="Не удалось отправить письмо") from None
    await redis.set(_cooldown_key(user.id), "1", ex=_VERIFY_COOLDOWN_SECONDS)
    return user


async def confirm_email(session: AsyncSession, redis: Redis, token: str) -> None:
    raw = await redis.get(_token_key(token))
    if raw is None:
        raise HTTPException(status_code=400, detail="Ссылка недействительна или устарела")
    user_id, email = _read_token(raw)
    user = await repository_users.get_user_by_userid(session, user_id)
    if user is None or user.email != email:
        await _drop_token(redis, user_id, token)
        raise HTTPException(status_code=400, detail="Ссылка недействительна или устарела")
    await repository_users.set_verification(session, user, True)
    await session.commit()
    await _drop_token(redis, user.id, token)


async def _store_token(redis: Redis, user: User, token: str, email: str) -> None:
    previous = await redis.get(_user_token_key(user.id))
    if previous is not None:
        await redis.delete(_token_key(decode_redis(previous)))
    payload = json.dumps({"user_id": str(user.id), "email": email})
    await redis.set(_token_key(token), payload, ex=_VERIFY_TTL_SECONDS)
    await redis.set(_user_token_key(user.id), token, ex=_VERIFY_TTL_SECONDS)


async def _drop_token(redis: Redis, user_id: UUID, token: str) -> None:
    await redis.delete(_token_key(token), _user_token_key(user_id))


async def _drop_user_token(redis: Redis, user_id: UUID) -> None:
    previous = await redis.get(_user_token_key(user_id))
    if previous is None:
        return
    await _drop_token(redis, user_id, decode_redis(previous))


def _read_token(raw: bytes | str) -> tuple[UUID, str]:
    try:
        payload = json.loads(decode_redis(raw))
        user_id = UUID(payload["user_id"])
        email = payload["email"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Ссылка недействительна или устарела") from None
    if not isinstance(email, str) or not email:
        raise HTTPException(status_code=400, detail="Ссылка недействительна или устарела")
    return user_id, email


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
