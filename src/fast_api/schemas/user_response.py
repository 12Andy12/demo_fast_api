import uuid

from pydantic import BaseModel, ConfigDict

from fast_api.schemas.user_request import UserRequest


class UserResponse(UserRequest):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None = None
    verification: bool = False
    avatar_url: str | None = None


class AvatarResponse(BaseModel):
    url: str


class RegisterResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
