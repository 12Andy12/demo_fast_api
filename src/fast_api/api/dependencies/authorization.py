from datetime import timedelta, datetime, timezone
from typing import Annotated, Any
from uuid import UUID, uuid4
from fastapi import Request
import jwt
from redis.asyncio import Redis

from fast_api.api.dependencies.redis_client import RedisDep, decode_redis, encode_redis
from fast_api.repository.database import CurrentSession
from fast_api.repository.models.user import User
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from fast_api.repository import users as repository_users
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


async def get_current_user(request: Request, session: CurrentSession, redis: RedisDep) -> User:
    try:
        token = request.cookies.get("access_token")
        payload = jwt.decode(token, settings().SECRET_KEY.get_secret_value(), algorithms=[ALGORITHM])

        jti = payload.get("jti")
        if not jti:
            raise HTTPException(
                status_code=401,
                detail="В токене отсутствует jti",
                headers={
                    "WWW-Authenticate": "Bearer"
                },
            )

        is_revoked = await is_token_revoked(payload, redis)
        if is_revoked:
            raise HTTPException(
                status_code=401,
                detail="Токен был отозван",
                headers={
                    "WWW-Authenticate": "Bearer"
                },
            )

        user_id: str | None = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=401,
                detail="Невалидный токен",
                headers={
                    "WWW-Authenticate": "Bearer"
                },
            )
        try:
            normalized_id: UUID = UUID(user_id)
        except ValueError:
            raise HTTPException(
                status_code=401,
                detail="Такого пользователя нет",
                headers={
                    "WWW-Authenticate": "Bearer"
                },
            )
        user: User | None = await repository_users.get_user_by_userid(session, normalized_id)
        if user is None:
            raise HTTPException(
                status_code=401,
                detail="Такого пользователя нет",
                headers={
                    "WWW-Authenticate": "Bearer"
                },
            )
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Срок действия токена истек",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=401,
            detail="Ошибка проверки токена",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )


CurrentUser = Annotated[User, Depends(get_current_user)]
LoginFormData = Annotated[OAuth2PasswordRequestForm, Depends()]
