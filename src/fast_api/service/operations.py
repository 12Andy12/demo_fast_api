from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from fast_api.repository import operations as repository_operations
from fast_api.repository import wallets as repository_wallets
from fast_api.repository.models.operation import Operation
from fast_api.enums.operation_type import OperationType
from fast_api.schemas.operations_request import OperationsRequest
from fast_api.service.errors import InsufficientFunds, WalletNotFound
from fast_api.service.wallets import get_wallet
from fast_api.utils.log_manager import logger


@dataclass(frozen=True)
class RecordedOperation:
    id: int
    wallet_name: str
    amount: Decimal
    type: str
    description: str
    balance_after: Decimal
    created_at: datetime


def list_operations(session: Session, wallet_name: str | None = None) -> list[RecordedOperation]:
    if wallet_name is not None:
        get_wallet(session, wallet_name)
        wallet_name = wallet_name.strip()
    return [
        _recorded(operation, name)
        for operation, name in repository_operations.list_operations(session, wallet_name)
    ]


def add_income(session: Session, operation: OperationsRequest) -> RecordedOperation:
    return _apply(session, operation, OperationType.INCOME)


def add_expense(session: Session, operation: OperationsRequest) -> RecordedOperation:
    return _apply(session, operation, OperationType.EXPENSE)


def _apply(session: Session, operation: OperationsRequest, operation_type: OperationType) -> RecordedOperation:
    delta = operation.amount if operation_type is OperationType.INCOME else -operation.amount
    wallet = repository_wallets.adjust_balance(session, operation.wallet_name, delta)
    if wallet is None:
        if repository_wallets.get_wallet(session, operation.wallet_name) is None:
            raise WalletNotFound(operation.wallet_name)
        raise InsufficientFunds(operation.wallet_name)

    stored = repository_operations.add_operation(
        session,
        wallet_id=wallet.id,
        amount=operation.amount,
        operation_type=operation_type,
        description=operation.description,
        balance_after=wallet.balance,
    )
    recorded = _recorded(stored, wallet.name)
    session.commit()
    logger.info(
        "%s %s on wallet '%s': %s",
        operation_type.value.capitalize(),
        operation.amount,
        operation.wallet_name,
        operation.description,
    )
    return recorded


def _recorded(operation: Operation, wallet_name: str) -> RecordedOperation:
    return RecordedOperation(
        id=operation.id,
        wallet_name=wallet_name,
        amount=operation.amount,
        type=str(operation.type),
        description=operation.description,
        balance_after=operation.balance_after,
        created_at=operation.created_at,
    )
