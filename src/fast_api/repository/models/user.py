from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, String, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fast_api.repository.database import Base

if TYPE_CHECKING:
    from fast_api.repository.models.wallet import Wallet


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    login: Mapped[str] = mapped_column(unique=True)
    hashed_password: Mapped[str] = mapped_column(String(128))
    email: Mapped[str | None] = mapped_column(String(254), default=None)
    verification: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    avatar_key: Mapped[str | None] = mapped_column(String(512), default=None)

    wallets: Mapped[list[Wallet]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
