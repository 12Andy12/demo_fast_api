from fastapi import APIRouter, status
from fastapi_cache import FastAPICache

from fast_api.api.dependencies.authorization import CurrentUser
from fast_api.api.v1.endpoints.wallets import WALLETS_CACHE_NAMESPACE
from fast_api.repository.database import CurrentSession
from fast_api.schemas.operations_response import OperationResponse, TransferResponse
from fast_api.schemas.operations_request import OperationsRequest, TransferRequest
from fast_api.service import operations as operations_service

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("", response_model=list[OperationResponse], response_model_exclude_none=True)
async def list_operations(
    session: CurrentSession, user: CurrentUser, wallet_name: str | None = None
) -> list[OperationResponse]:
    return await operations_service.list_operations(session, user, wallet_name)


@router.post(
    "/income",
    response_model=OperationResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
)
async def add_income(operation: OperationsRequest, session: CurrentSession, user: CurrentUser) -> OperationResponse:
    result = await operations_service.add_income(session, user, operation)
    await FastAPICache.clear(namespace=WALLETS_CACHE_NAMESPACE)
    return result


@router.post(
    "/expense",
    response_model=OperationResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
)
async def add_expense(operation: OperationsRequest, session: CurrentSession, user: CurrentUser) -> OperationResponse:
    result = await operations_service.add_expense(session, user, operation)
    await FastAPICache.clear(namespace=WALLETS_CACHE_NAMESPACE)
    return result


@router.post("/transfer", response_model=TransferResponse, status_code=status.HTTP_201_CREATED)
async def add_transfer(operation: TransferRequest, session: CurrentSession, user: CurrentUser) -> TransferResponse:
    result = await operations_service.add_transfer(session, user, operation)
    await FastAPICache.clear(namespace=WALLETS_CACHE_NAMESPACE)
    return result
