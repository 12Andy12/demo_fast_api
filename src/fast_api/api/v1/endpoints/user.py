from fastapi import Response, Request

from fast_api.api.dependencies.authorization import get_current_user, LoginFormData, CurrentUser
from fast_api.api.dependencies.limiter import limiter
from fast_api.api.dependencies.redis_client import RedisDep
from fast_api.schemas.user_response import UserResponse
from fastapi import APIRouter, Depends

from fast_api.repository.database import CurrentSession
from fast_api.service import user as user_service
from fast_api.utils.config import settings

router = APIRouter(prefix="/user", tags=["user"])


@router.post("/create", response_model=UserResponse)
@limiter.limit("3/hour")
async def create_user(
    request: Request,
    session: CurrentSession,
    form_data: LoginFormData,
) -> UserResponse:
    return await user_service.create_user(session, form_data.username, form_data.password)


@router.get("/me", response_model=UserResponse)
async def get_me(
    user: CurrentUser,
) -> UserResponse:
    return UserResponse(id=user.id, login=user.login)


@router.post("/login")
@limiter.limit("5/minute")
async def login(
    request: Request,
    response: Response,
    session: CurrentSession,
    form_data: LoginFormData,
):
    access_token = await user_service.login(session, form_data.username, form_data.password)
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,  # Защита от XSS (JS не сможет прочитать куку)
        samesite="lax",  # Защита от CSRF
        secure=False,  # Поставьте True в продакшене (требует HTTPS)
        max_age=settings().ACCESS_TOKEN_EXPIRE_MINUTES * 60  # Время жизни в секундах
    )
    return {"message": "Вход выполнен"}


@router.post(
    "/logout",
    dependencies=[Depends(get_current_user)],
)
@limiter.limit("5/minute")
async def logout(
    response: Response,
    request: Request,
    redis: RedisDep
):
    await user_service.logout(request, redis)
    response.delete_cookie(key="access_token")
    return {"message": "Вы успешно вышли из системы"}


@router.post("/logout-all")
@limiter.limit("5/minute")
async def logout_all(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    redis: RedisDep,
):
    await user_service.logout_all(redis, current_user.id)
    response.delete_cookie(key="access_token")
    return {"message": "Вы вышли со всех устройств"}
