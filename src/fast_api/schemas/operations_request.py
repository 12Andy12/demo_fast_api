from pydantic import BaseModel, Field, field_validator


class OperationsRequest(BaseModel):
    wallet_name: str = Field(..., max_length=127)
    amount: float
    descriptions: str

    @field_validator("amount")
    def amount_must_be_positive(cls, value: float) -> float:
        if value < 0:
            raise ValueError("Amount must be positive")
        return value

    @field_validator("wallet_name")
    def wallet_name_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Wallet name can not be empty")
        return value
