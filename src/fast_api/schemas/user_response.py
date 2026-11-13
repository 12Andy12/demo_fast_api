import uuid

from fast_api.schemas.user_request import UserRequest
from pydantic import ConfigDict


class UserResponse(UserRequest):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
