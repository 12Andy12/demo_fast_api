from decimal import Decimal
from pydantic import BaseModel, Field, field_validator


class CreateWalletRequest(BaseModel):
    name: str = Field(..., max_length=127)
    initial_balance: Decimal = Field(default=Decimal(0), ge=0, max_digits=18, decimal_places=2)

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Name can not be empty")
        return name
