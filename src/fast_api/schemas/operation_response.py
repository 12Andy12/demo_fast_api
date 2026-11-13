import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

from fast_api.schemas.operations_request import OperationsRequest


class OperationResponse(OperationsRequest):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: Literal["income", "expense", "transfer"]
    balance_after: Decimal
    created_at: datetime
    # Заполнены только у перевода: откуда списано и куда зачислено.
    from_wallet_name: str | None = None
    to_wallet_name: str | None = None


class TransferResponse(BaseModel):
    from_operation: OperationResponse
    to_operation: OperationResponse
