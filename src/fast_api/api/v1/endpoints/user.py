from fast_api.api.dependencies.authorization import get_current_user, LoginFormData, CurrentUser, oauth2_scheme
from fast_api.api.dependencies.redis_client import RedisDep
from fast_api.repository.models.user import User
from fast_api.schemas.user_request import UserRequest
from fast_api.schemas.user_response import UserResponse
from fastapi import APIRouter, Depends

from fast_api.repository.database import CurrentSession
from fast_api.service import user as user_service
from fast_api.utils.log_manager import logger

router = APIRouter(prefix="/user", tags=["user"])


@router.post("/create", response_model=UserResponse)
async def create_user(session: CurrentSession, form_data: LoginFormData) -> UserResponse:
    return await user_service.create_user(session, form_data.username, form_data.password)


@router.get("/users/me", response_model=UserResponse)
async def get_me(user: CurrentUser) -> UserResponse:
    return UserResponse(id=user.id, login=user.login)


@router.post("/login")
async def login(session: CurrentSession, form_data: LoginFormData):
    # Достаем данные через точку: form_data.username и form_data.password
    access_token = await user_service.login(session, form_data.username, form_data.password)
    return {"access_token": access_token, "token_type": "bearer"}


@router.post(
    "/logout",
    dependencies=[Depends(get_current_user)],
)
async def logout(
    redis: RedisDep,
    token: str = Depends(oauth2_scheme)
):
    await user_service.logout(redis, token)
    return {"message": "Вы успешно вышли из системы"}


@router.post("/logout-all")
async def logout_all(
    current_user: CurrentUser,
    redis: RedisDep,
):
    await user_service.logout_all(redis, current_user.id)
    return {"message": "Вы вышли со всех устройств"}
