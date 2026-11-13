from datetime import datetime
from decimal import Decimal
from typing import Literal

from fast_api.schemas.operations_request import OperationsRequest
from fast_api.schemas.user_request import UserRequest
from pydantic import BaseModel, ConfigDict


class UserResponse(UserRequest):
    model_config = ConfigDict(from_attributes=True)

    id: int
