from datetime import datetime
from decimal import Decimal
from typing import Literal

from fast_api.schemas.operations_request import OperationsRequest
from pydantic import BaseModel, ConfigDict


class OperationResponse(OperationsRequest):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: Literal["income", "expense"]
    balance_after: Decimal
    created_at: datetime
