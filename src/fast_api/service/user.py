from fast_api.repository.database import CurrentSession
from fast_api.repository.models.user import User
from fast_api.schemas.operation_response import OperationResponse
from fast_api.schemas.user_request import UserRequest
from fast_api.schemas.user_response import UserResponse
from fast_api.repository import users as repository_users
from fastapi import HTTPException


def create_user(session: CurrentSession, user: UserRequest) -> User:
    if repository_users.get_user(session, user.login):
        raise HTTPException(status_code=400, detail="User already exist")

    _new_user: User = repository_users.create_user(session, user.login)
    session.commit()
    return _new_user
