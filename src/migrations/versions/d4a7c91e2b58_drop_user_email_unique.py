"""Drop unique constraint on user email

Revision ID: d4a7c91e2b58
Revises: b6d1e04a7c83
Create Date: 2026-12-01 19:40:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "d4a7c91e2b58"
down_revision: str | Sequence[str] | None = "b6d1e04a7c83"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("uq_users_email", "users", type_="unique")


def downgrade() -> None:
    op.create_unique_constraint("uq_users_email", "users", ["email"])
