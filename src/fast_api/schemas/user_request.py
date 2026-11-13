
from pydantic import BaseModel, Field


class UserRequest(BaseModel):
    login: str = Field(..., max_length=127)
