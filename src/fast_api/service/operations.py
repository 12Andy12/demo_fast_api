from sqlalchemy.orm import Session

from fast_api.enums.operation_type import OperationType
from fast_api.repository import operations as repository_operations
from fast_api.repository import wallets as repository_wallets
from fast_api.repository.models.operation import Operation
from fast_api.schemas.operation_response import OperationResponse
from fast_api.schemas.operations_request import OperationsRequest
from fast_api.service.errors import InsufficientFunds, WalletNotFound
from fast_api.service.wallets import get_wallet
from fast_api.utils.log_manager import logger


def list_operations(session: Session, wallet_name: str | None = None) -> list[OperationResponse]:
    if wallet_name is not None:
        get_wallet(session, wallet_name)
        wallet_name = wallet_name.strip()
    return [
        OperationResponse(
            id=operation.id,
            wallet_name=name,
            amount=operation.amount,
            type=operation.type,
            description=operation.description,
            balance_after=operation.balance_after,
            created_at=operation.created_at,
        )
        for operation, name in repository_operations.list_operations(session, wallet_name)
    ]


def add_income(session: Session, operation: OperationsRequest) -> OperationResponse:
    return _apply(session, operation, OperationType.INCOME)


def add_expense(session: Session, operation: OperationsRequest) -> OperationResponse:
    return _apply(session, operation, OperationType.EXPENSE)


def _apply(session: Session, operation: OperationsRequest, operation_type: OperationType) -> OperationResponse:
    delta = operation.amount if operation_type is OperationType.INCOME else -operation.amount
    wallet = repository_wallets.adjust_balance(session, operation.wallet_name, delta)
    if wallet is None:
        if repository_wallets.get_wallet(session, operation.wallet_name) is None:
            raise WalletNotFound(operation.wallet_name)
        raise InsufficientFunds(operation.wallet_name)

    repository_operations.add_operation(
        session,
        wallet_id=wallet.id,
        amount=operation.amount,
        operation_type=operation_type,
        description=operation.description,
        balance_after=wallet.balance,
    )
    session.commit()
    logger.info(
        "%s %s on wallet '%s': %s",
        operation_type.value.capitalize(),
        operation.amount,
        operation.wallet_name,
        operation.description,
    )
    return OperationResponse(
        id=operation.id,
        wallet_name=wallet.name,
        amount=operation.amount,
        type=operation.type,
        description=operation.description,
        balance_after=operation.balance_after,
        created_at=operation.created_at,
    )
