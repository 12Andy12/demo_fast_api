from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fast_api.repository.database import Base

if TYPE_CHECKING:
    from fast_api.repository.models.operation import Operation
    from fast_api.repository.models.user import User


class Wallet(Base):
    __tablename__ = "wallets"
    __table_args__ = (Index("uq_wallet_user_name", "user_id", "name", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(127))
    balance: Mapped[Decimal] = mapped_column(Numeric(18, 2))

    user: Mapped[User] = relationship(back_populates="wallets")
    operations: Mapped[list[Operation]] = relationship(
        back_populates="wallet",
        cascade="all, delete-orphan",
    )
