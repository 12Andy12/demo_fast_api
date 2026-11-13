from sqlalchemy.orm import Session

from fast_api.enums.operation_type import OperationType
from fast_api.repository import operations as repository_operations
from fast_api.repository import wallets as repository_wallets
from fast_api.repository.models import Wallet
from fast_api.repository.models.user import User
from fast_api.schemas.operation_response import OperationResponse
from fast_api.schemas.operations_request import OperationsRequest
from fast_api.service.errors import InsufficientFunds, WalletNotFound
from fast_api.service.wallets import get_wallet
from fast_api.utils.log_manager import logger


def list_operations(session: Session, user: User, wallet_name: str | None = None) -> list[OperationResponse]:
    if wallet_name is not None:
        get_wallet(session, user, wallet_name)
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
        for operation, name in repository_operations.list_operations(session, user.id, wallet_name)
    ]


def add_income(session: Session, user: User, operation: OperationsRequest) -> OperationResponse:
    return _apply(session, user, operation, OperationType.INCOME)


def add_expense(session: Session, user: User, operation: OperationsRequest) -> OperationResponse:
    return _apply(session, user, operation, OperationType.EXPENSE)


def _apply(
    session: Session, user: User, operation: OperationsRequest, operation_type: OperationType
) -> OperationResponse:
    delta = operation.amount if operation_type is OperationType.INCOME else -operation.amount
    wallet: Wallet | None = repository_wallets.adjust_balance(session, user.id, operation.wallet_name, delta)
    if wallet is None:
        if repository_wallets.get_wallet(session, user.id, operation.wallet_name) is None:
            raise WalletNotFound(operation.wallet_name)
        raise InsufficientFunds(operation.wallet_name)

    new_operation = repository_operations.add_operation(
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
        id=new_operation.id,
        wallet_name=wallet.name,
        amount=new_operation.amount,
        type=new_operation.type,
        description=new_operation.description,
        balance_after=new_operation.balance_after,
        created_at=new_operation.created_at,
    )
