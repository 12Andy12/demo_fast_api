from typing import Annotated

from fast_api.repository.database import CurrentSession
from fast_api.repository.models.user import User
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from fast_api.repository import users as repository_users

security = HTTPBearer()


def get_current_user(session: CurrentSession, credentials: HTTPAuthorizationCredentials = Depends(security)) -> User:
    login = credentials.credentials
    user: User | None = repository_users.get_user(session, login)
    if user is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
