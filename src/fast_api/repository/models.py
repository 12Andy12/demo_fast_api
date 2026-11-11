from decimal import Decimal

from sqlalchemy.orm import mapped_column, Mapped

from fast_api.repository.database import Base


class Wallet(Base):
    __tablename__ = "wallet"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    balance: Mapped[Decimal]