from sqlalchemy.ext.asyncio import AsyncSession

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


async def list_operations(session: AsyncSession, user: User, wallet_name: str | None = None) -> list[OperationResponse]:
    if wallet_name is not None:
        await get_wallet(session, user, wallet_name)
        wallet_name = wallet_name.strip()
    rows = await repository_operations.list_operations(session, user.id, wallet_name)
    return [_response(operation, name) for operation, name in rows]


async def add_income(session: AsyncSession, user: User, operation: OperationsRequest) -> OperationResponse:
    return await _apply(session, user, operation, OperationType.INCOME)


async def add_expense(session: AsyncSession, user: User, operation: OperationsRequest) -> OperationResponse:
    return await _apply(session, user, operation, OperationType.EXPENSE)


async def add_transfer(session: AsyncSession, user: User, operation: TransferRequest) -> TransferResponse:
    if operation.from_wallet_name == operation.to_wallet_name:
        raise SameWalletTransfer()
    # Оба счёта ищем до списания, чтобы чужой или отсутствующий получатель не менял баланс.
    if await repository_wallets.get_wallet(session, user.id, operation.from_wallet_name) is None:
        raise WalletNotFound(operation.from_wallet_name)
    if await repository_wallets.get_wallet(session, user.id, operation.to_wallet_name) is None:
        raise WalletNotFound(operation.to_wallet_name)

    source = await repository_wallets.adjust_balance(session, user.id, operation.from_wallet_name, -operation.amount)
    if source is None:
        raise InsufficientFunds(operation.from_wallet_name)
    destination = await repository_wallets.adjust_balance(session, user.id, operation.to_wallet_name, operation.amount)
    if destination is None:
        raise WalletNotFound(operation.to_wallet_name)

    from_operation = await _add_transfer_leg(session, source, operation)
    to_operation = await _add_transfer_leg(session, destination, operation)
    await session.commit()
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


async def _apply(
    session: AsyncSession, user: User, operation: OperationsRequest, operation_type: OperationType
) -> OperationResponse:
    delta = operation.amount if operation_type is OperationType.INCOME else -operation.amount
    wallet: Wallet | None = await repository_wallets.adjust_balance(session, user.id, operation.wallet_name, delta)
    if wallet is None:
        if await repository_wallets.get_wallet(session, user.id, operation.wallet_name) is None:
            raise WalletNotFound(operation.wallet_name)
        raise InsufficientFunds(operation.wallet_name)

    new_operation = await repository_operations.add_operation(
        session,
        wallet_id=wallet.id,
        amount=operation.amount,
        operation_type=operation_type,
        description=operation.description,
        balance_after=wallet.balance,
    )
    await session.commit()
    logger.info(
        "%s %s on wallet '%s': %s",
        operation_type.value.capitalize(),
        operation.amount,
        operation.wallet_name,
        operation.description,
    )
    return _response(new_operation, wallet.name)


async def _add_transfer_leg(session: AsyncSession, wallet: Wallet, operation: TransferRequest) -> Operation:
    return await repository_operations.add_operation(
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
