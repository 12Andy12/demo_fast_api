from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status

from fast_api.api.dependencies.authorization import CurrentUser, LoginFormData, get_current_user
from fast_api.api.dependencies.limiter import limiter
from fast_api.api.dependencies.redis_client import RedisDep
from fast_api.api.dependencies.s3 import CurrentS3Storage
from fast_api.clients.mail_publisher import MailDep
from fast_api.repository.database import CurrentSession
from fast_api.schemas.user_request import EmailUpdate, UserCreateForm
from fast_api.schemas.user_response import AvatarResponse, RegisterResponse, UserResponse
from fast_api.service import avatars as avatars_service
from fast_api.service import user as user_service
from fast_api.utils.config import settings

router = APIRouter(prefix="/user", tags=["user"])
UserCreateFormData = Annotated[UserCreateForm, Form()]


def _set_access_cookie(response: Response, access_token: str) -> None:
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=settings().ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/create", response_model=UserResponse)
@limiter.limit("3/hour")
async def create_user(
    request: Request,
    session: CurrentSession,
    form_data: UserCreateFormData,
) -> UserResponse:
    created = await user_service.create_user(session, form_data.username, form_data.password, form_data.email)
    return user_service.to_response(created)


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("3/hour")
async def register(
    request: Request,
    response: Response,
    session: CurrentSession,
    form_data: UserCreateFormData,
) -> RegisterResponse:
    user, access_token = await user_service.register(
        session, form_data.username, form_data.password, form_data.email
    )
    _set_access_cookie(response, access_token)
    return RegisterResponse(access_token=access_token, user=user_service.to_response(user))


@router.get("/me", response_model=UserResponse)
async def get_me(
    user: CurrentUser,
) -> UserResponse:
    return user_service.to_response(user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    session: CurrentSession,
    redis: RedisDep,
    user: CurrentUser,
    body: EmailUpdate,
) -> UserResponse:
    updated = await user_service.update_email(session, redis, user, body.email)
    return user_service.to_response(updated)


@router.post("/verify", response_model=UserResponse)
async def verify_email(
    request: Request,
    redis: RedisDep,
    mail: MailDep,
    user: CurrentUser,
) -> UserResponse:
    updated = await user_service.request_email_verification(redis, mail, user, request)
    return user_service.to_response(updated)


@router.get("/verify/confirm")
@limiter.limit("30/hour")
async def confirm_email(
    request: Request,
    session: CurrentSession,
    redis: RedisDep,
    token: Annotated[str, Query(min_length=1, max_length=256)],
) -> dict[str, str]:
    await user_service.confirm_email(session, redis, token)
    return {"detail": "Почта подтверждена"}


@router.post("/avatar", response_model=AvatarResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("30/hour")
async def upload_avatar(
    request: Request,
    session: CurrentSession,
    user: CurrentUser,
    storage: CurrentS3Storage,
    file: Annotated[UploadFile, File()],
) -> AvatarResponse:
    data = await file.read(avatars_service.MAX_AVATAR_BYTES + 1)
    url = await avatars_service.upload_avatar(session, storage, user, data)
    return AvatarResponse(url=url)


@router.get("/avatar/url", response_model=AvatarResponse)
async def get_avatar_url(user: CurrentUser) -> AvatarResponse:
    return AvatarResponse(url=avatars_service.get_avatar_url(user))


@router.get(
    "/avatar",
    responses={200: {"content": {"image/*": {}}}, 404: {"description": "Аватар не найден"}},
)
async def get_avatar(user: CurrentUser, storage: CurrentS3Storage) -> Response:
    body, content_type = await avatars_service.get_avatar(storage, user)
    return Response(content=body, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})


@router.delete("/avatar", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("30/hour")
async def delete_avatar(
    request: Request,
    session: CurrentSession,
    user: CurrentUser,
    storage: CurrentS3Storage,
) -> None:
    await avatars_service.delete_avatar(session, storage, user)


@router.post("/login")
@limiter.limit("5/minute")
async def login(
    request: Request,
    response: Response,
    session: CurrentSession,
    form_data: LoginFormData,
):
    access_token = await user_service.login(session, form_data.username, form_data.password)
    _set_access_cookie(response, access_token)
    return {"message": "Вход выполнен"}


@router.post(
    "/logout",
    dependencies=[Depends(get_current_user)],
)
@limiter.limit("5/minute")
async def logout(response: Response, request: Request, redis: RedisDep):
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
