from pydantic import BaseModel, Field, field_validator


class CreateWalletRequest(BaseModel):
    name: str = Field(..., max_length=127)
    initial_balance: float = 0

    @field_validator("name")
    def name_not_empty(cls, value: str):
        if not value.strip():
            raise ValueError("Name can not be empty")
        return value

    @field_validator("initial_balance")
    def initial_balance_not_negative(cls, value: float):
        if value < 0:
            raise ValueError("Initial balance cannot be negative")
        return value


