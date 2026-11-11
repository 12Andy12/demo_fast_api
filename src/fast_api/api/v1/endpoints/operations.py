from fastapi import APIRouter, status

from fast_api.repository.database import CurrentSession
from fast_api.schemas.operation_response import OperationResponse
from fast_api.schemas.operations_request import OperationsRequest
from fast_api.service import operations as operations_service
from fast_api.service.operations import RecordedOperation

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("", response_model=list[OperationResponse])
def list_operations(session: CurrentSession, wallet_name: str | None = None) -> list[RecordedOperation]:
    return operations_service.list_operations(session, wallet_name)


@router.post("/income", response_model=OperationResponse, status_code=status.HTTP_201_CREATED)
def add_income(operation: OperationsRequest, session: CurrentSession) -> RecordedOperation:
    return operations_service.add_income(session, operation)


@router.post("/expense", response_model=OperationResponse, status_code=status.HTTP_201_CREATED)
def add_expense(operation: OperationsRequest, session: CurrentSession) -> RecordedOperation:
    return operations_service.add_expense(session, operation)
