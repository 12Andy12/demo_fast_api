"""Add user verification flag

Revision ID: e1b8a45c3f90
Revises: d4a7c91e2b58
Create Date: 2026-12-01 20:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1b8a45c3f90"
down_revision: str | Sequence[str] | None = "d4a7c91e2b58"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("verification", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "verification")
