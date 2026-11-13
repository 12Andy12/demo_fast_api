from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


def _strip_wallet_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("Wallet name can not be empty")
    return name


class OperationsRequest(BaseModel):
    wallet_name: str = Field(..., max_length=127)
    amount: Decimal = Field(..., ge=0, max_digits=18, decimal_places=2)
    description: str = Field(..., max_length=1000)

    @field_validator("wallet_name")
    @classmethod
    def wallet_name_not_empty(cls, value: str) -> str:
        return _strip_wallet_name(value)


class TransferRequest(BaseModel):
    from_wallet_name: str = Field(..., max_length=127)
    to_wallet_name: str = Field(..., max_length=127)
    amount: Decimal = Field(..., ge=0, max_digits=18, decimal_places=2)
    description: str = Field(..., max_length=1000)

    @field_validator("from_wallet_name", "to_wallet_name")
    @classmethod
    def wallet_name_not_empty(cls, value: str) -> str:
        return _strip_wallet_name(value)
