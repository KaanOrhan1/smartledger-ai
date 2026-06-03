"""add user processing disabled

Revision ID: 20260602_0004
Revises: 20260602_0003
Create Date: 2026-06-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260602_0004"
down_revision: str | None = "20260602_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("processing_disabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("users", "processing_disabled", server_default=None)


def downgrade() -> None:
    op.drop_column("users", "processing_disabled")
