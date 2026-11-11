from decimal import Decimal

from sqlalchemy import Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from fast_api.repository.database import Base


class Wallet(Base):
    __tablename__ = "wallet"
    __table_args__ = (Index("uq_wallet_name", "name", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(127))
    balance: Mapped[Decimal] = mapped_column(Numeric(18, 2))
