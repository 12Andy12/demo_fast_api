from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Numeric, String, TypeDecorator, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fast_api.repository.database import Base
from fast_api.enums.operation_type import OperationType

if TYPE_CHECKING:
    from fast_api.repository.models.wallet import Wallet


class UtcDateTime(TypeDecorator[datetime]):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: object) -> datetime | None:
        if value is not None and value.tzinfo is not None:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: object) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class Operation(Base):
    __tablename__ = "operations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    wallet_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wallets.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    type: Mapped[OperationType] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(String(1000))
    balance_after: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    # Имена счетов перевода. У дохода и расхода пусто.
    transfer_from_name: Mapped[str | None] = mapped_column(String(127), nullable=True)
    transfer_to_name: Mapped[str | None] = mapped_column(String(127), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=lambda: datetime.now(UTC))

    wallet: Mapped[Wallet] = relationship(back_populates="operations")
