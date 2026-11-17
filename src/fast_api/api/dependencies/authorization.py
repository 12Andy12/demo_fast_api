
from datetime import timedelta, datetime, timezone
from typing import Annotated, Any
from uuid import UUID, uuid4

import jwt

from fast_api.repository.database import CurrentSession
from fast_api.repository.models.user import User
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm

from fast_api.repository import users as repository_users
from fast_api.utils.config import settings

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/user/login")
ALGORITHMS = ["HS256"]

def get_current_user(session: CurrentSession, token: str = Depends(oauth2_scheme)) -> User:
    try:
        payload = jwt.decode(token, settings().SECRET_KEY.get_secret_value(), algorithms=ALGORITHMS)
        user_id: str | None = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=401,
                detail="Невалидный токен",
                headers={
                    "WWW-Authenticate": "Bearer"
                },
            )
        user: User | None = repository_users.get_user_by_userid(session, UUID(user_id))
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


def create_access_token(
    subject: str | Any,
    expires_delta: timedelta | None = None
) -> str:
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings().ACCESS_TOKEN_EXPIRE_MINUTES
        )

    # По стандарту JWT значение 'sub' должно быть строкой
    to_encode: dict = {
        "exp": expire,
        "sub": str(subject),
        "jti": str(uuid4()),
    }

    encoded_jwt: str = jwt.encode(
        to_encode,
        settings().SECRET_KEY.get_secret_value(),
        algorithm=ALGORITHMS
    )
    return encoded_jwt


CurrentUser = Annotated[User, Depends(get_current_user)]
LoginFormData = Annotated[OAuth2PasswordRequestForm, Depends()]
