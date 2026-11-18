import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.repository.models.operation import Operation
from fast_api.enums.operation_type import OperationType
from fast_api.repository.models.wallet import Wallet


async def add_operation(
    session: AsyncSession,
    *,
    wallet_id: uuid.UUID,
    amount: Decimal,
    operation_type: OperationType,
    description: str,
    balance_after: Decimal,
    transfer_from_name: str | None = None,
    transfer_to_name: str | None = None,
) -> Operation:
    operation = Operation(
        wallet_id=wallet_id,
        amount=amount,
        type=operation_type,
        description=description,
        balance_after=balance_after,
        transfer_from_name=transfer_from_name,
        transfer_to_name=transfer_to_name,
    )
    session.add(operation)
    await session.flush()
    return operation


async def list_operations(
    session: AsyncSession, user_id: uuid.UUID, wallet_name: str | None = None
) -> list[tuple[Operation, str]]:
    statement = (
        select(Operation, Wallet.name)
        .join(Wallet, Operation.wallet_id == Wallet.id)
        .where(Wallet.user_id == user_id)
        .order_by(Operation.created_at, Operation.id)
    )
    if wallet_name is not None:
        statement = statement.where(Wallet.name == wallet_name)
    result = await session.execute(statement)
    return [(operation, name) for operation, name in result.all()]
