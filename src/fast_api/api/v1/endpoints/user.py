from fast_api.authorization import get_current_user
from fast_api.repository.models.user import User
from fast_api.schemas.user_request import UserRequest
from fast_api.schemas.user_response import UserResponse
from fastapi import APIRouter, status, Depends

from fast_api.repository.database import CurrentSession
from fast_api.schemas.operation_response import OperationResponse
from fast_api.schemas.operations_request import OperationsRequest
from fast_api.service import user as operations_service

router = APIRouter(prefix="/user", tags=["user"])


@router.post("/create", response_model=UserResponse)
def create_user(session: CurrentSession, user_request: UserRequest) -> UserResponse:
    return operations_service.create_user(session, user_request)


@router.get("/users/me", response_model=UserResponse)
def get_current_user(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
