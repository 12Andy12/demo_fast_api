from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class UserRequest(BaseModel):
    login: str = Field(..., max_length=127)
