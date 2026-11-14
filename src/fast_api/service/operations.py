from sqlalchemy.orm import Session

from fast_api.enums.operation_type import OperationType
from fast_api.repository import operations as repository_operations
from fast_api.repository import wallets as repository_wallets
from fast_api.repository.models import Wallet
from fast_api.repository.models.operation import Operation
from fast_api.repository.models.user import User
from fast_api.schemas.operations_response import OperationResponse, TransferResponse
from fast_api.schemas.operations_request import OperationsRequest, TransferRequest
from fast_api.service.errors import InsufficientFunds, SameWalletTransfer, WalletNotFound
from fast_api.service.wallets import get_wallet
from fast_api.utils.log_manager import logger


def list_operations(session: Session, user: User, wallet_name: str | None = None) -> list[OperationResponse]:
    if wallet_name is not None:
        get_wallet(session, user, wallet_name)
        wallet_name = wallet_name.strip()
    return [
        _response(operation, name)
        for operation, name in repository_operations.list_operations(session, user.id, wallet_name)
    ]


def add_income(session: Session, user: User, operation: OperationsRequest) -> OperationResponse:
    return _apply(session, user, operation, OperationType.INCOME)


def add_expense(session: Session, user: User, operation: OperationsRequest) -> OperationResponse:
    return _apply(session, user, operation, OperationType.EXPENSE)


def add_transfer(session: Session, user: User, operation: TransferRequest) -> TransferResponse:
    if operation.from_wallet_name == operation.to_wallet_name:
        raise SameWalletTransfer()
    # Оба счёта ищем до списания, чтобы чужой или отсутствующий получатель не менял баланс.
    if repository_wallets.get_wallet(session, user.id, operation.from_wallet_name) is None:
        raise WalletNotFound(operation.from_wallet_name)
    if repository_wallets.get_wallet(session, user.id, operation.to_wallet_name) is None:
        raise WalletNotFound(operation.to_wallet_name)

    source = repository_wallets.adjust_balance(session, user.id, operation.from_wallet_name, -operation.amount)
    if source is None:
        raise InsufficientFunds(operation.from_wallet_name)
    destination = repository_wallets.adjust_balance(session, user.id, operation.to_wallet_name, operation.amount)
    if destination is None:
        raise WalletNotFound(operation.to_wallet_name)

    from_operation = _add_transfer_leg(session, source, operation)
    to_operation = _add_transfer_leg(session, destination, operation)
    session.commit()
    logger.info(
        "Transfer %s from wallet '%s' to '%s': %s",
        operation.amount,
        operation.from_wallet_name,
        operation.to_wallet_name,
        operation.description,
    )
    return TransferResponse(
        from_operation=_response(from_operation, source.name),
        to_operation=_response(to_operation, destination.name),
    )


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
    return _response(new_operation, wallet.name)


def _add_transfer_leg(session: Session, wallet: Wallet, operation: TransferRequest) -> Operation:
    return repository_operations.add_operation(
        session,
        wallet_id=wallet.id,
        amount=operation.amount,
        operation_type=OperationType.TRANSFER,
        description=operation.description,
        balance_after=wallet.balance,
        transfer_from_name=operation.from_wallet_name,
        transfer_to_name=operation.to_wallet_name,
    )


def _response(operation: Operation, wallet_name: str) -> OperationResponse:
    return OperationResponse(
        id=operation.id,
        wallet_name=wallet_name,
        amount=operation.amount,
        type=operation.type,
        description=operation.description,
        balance_after=operation.balance_after,
        created_at=operation.created_at,
        from_wallet_name=operation.transfer_from_name,
        to_wallet_name=operation.transfer_to_name,
    )
