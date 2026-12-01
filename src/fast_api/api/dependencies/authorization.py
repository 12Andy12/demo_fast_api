from datetime import datetime, timedelta, timezone
from typing import Annotated, Any
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.api.dependencies.redis_client import RedisDep, decode_redis, encode_redis
from fast_api.repository import users as repository_users
from fast_api.repository.database import CurrentSession
from fast_api.repository.models.user import User
from fast_api.utils.config import settings

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/user/login")
ALGORITHM = "HS256"


def create_access_token(
    subject: str | Any,
    expires_delta: timedelta | None = None
) -> str:
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(
            minutes=settings().ACCESS_TOKEN_EXPIRE_MINUTES
        )

    # По стандарту JWT значение 'sub' должно быть строкой
    to_encode: dict = {
        "exp": expire,
        "iat": int(now.timestamp()),  # Время создания
        "sub": str(subject),
        "jti": str(uuid4()),
    }

    encoded_jwt: str = jwt.encode(
        to_encode,
        settings().SECRET_KEY.get_secret_value(),
        algorithm=ALGORITHM
    )
    return encoded_jwt


async def revoke_token(request: Request, redis: RedisDep) -> None:
    try:
        token = request.cookies.get("access_token")
        # Декодируем токен (проверяем подпись, но игнорируем истечение срока, если нужно)
        payload = jwt.decode(token, settings().SECRET_KEY.get_secret_value(), algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Не валидный токен",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    jti = payload.get("jti")
    exp = payload.get("exp")

    if not jti or not exp:
        raise HTTPException(
            status_code=401,
            detail="Не валидный токен",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    # Вычисляем оставшееся время жизни токена в секундах
    now = int(datetime.now(timezone.utc).timestamp())
    time_to_live = exp - now

    # Сохраняем в Redis только если токен еще не протух
    if time_to_live > 0:
        await redis.setex(name=f"blacklist:{jti}", time=time_to_live, value=encode_redis("revoked"))


async def revoke_all_user_tokens(redis: Redis, user_id: int | str, ) -> None:
    now = int(datetime.now(timezone.utc).timestamp())
    await redis.setex(
        name=f"user_revoked_at:{user_id}",
        time=settings().ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        value=encode_redis(str(now)),
    )


async def is_token_revoked(payload: dict, redis: Redis) -> bool:
    jti = payload.get("jti")
    user_id = payload.get("sub")
    iat = payload.get("iat")

    # 1. Точечный отзыв (одно устройство)
    if jti and await redis.exists(f"blacklist:{jti}"):
        return True

    # 2. Массовый отзыв (logout_all или смена пароля)
    if user_id and iat:
        revoked_at = await redis.get(f"user_revoked_at:{user_id}")
        if revoked_at is not None and int(iat) <= int(decode_redis(revoked_at)):
            return True

    return False


class TokenRejected(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


async def authenticate(token: str | None, session: AsyncSession, redis: Redis) -> tuple[User, dict[str, Any]]:
    """Та же проверка, что у HTTP-сессии. Для сокета ошибка не становится HTTPException."""
    try:
        payload = jwt.decode(token, settings().SECRET_KEY.get_secret_value(), algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise TokenRejected("Срок действия токена истек") from None
    except jwt.PyJWTError:
        raise TokenRejected("Ошибка проверки токена") from None

    jti = payload.get("jti")
    if not jti:
        raise TokenRejected("В токене отсутствует jti")

    if await is_token_revoked(payload, redis):
        raise TokenRejected("Токен был отозван")

    user_id: str | None = payload.get("sub")
    if user_id is None:
        raise TokenRejected("Невалидный токен")
    try:
        normalized_id = UUID(user_id)
    except ValueError:
        raise TokenRejected("Такого пользователя нет") from None

    user = await repository_users.get_user_by_userid(session, normalized_id)
    if user is None:
        raise TokenRejected("Такого пользователя нет")
    return user, payload


async def get_current_user(request: Request, session: CurrentSession, redis: RedisDep) -> User:
    try:
        user, _payload = await authenticate(request.cookies.get("access_token"), session, redis)
    except TokenRejected as exc:
        raise HTTPException(
            status_code=401,
            detail=exc.detail,
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_verified_user(user: CurrentUser) -> User:
    if not user.verification:
        raise HTTPException(status_code=403, detail="Почта не подтверждена")
    return user


VerifiedUser = Annotated[User, Depends(require_verified_user)]
LoginFormData = Annotated[OAuth2PasswordRequestForm, Depends()]
