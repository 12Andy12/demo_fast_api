from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict


class OperationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    wallet_name: str
    amount: Decimal
    type: Literal["income", "expense"]
    description: str
    balance_after: Decimal
    created_at: datetime
