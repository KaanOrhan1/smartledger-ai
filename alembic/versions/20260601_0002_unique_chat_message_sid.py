"""unique chat message provider sid

Revision ID: 20260601_0002
Revises: 20260601_0001
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20260601_0002"
down_revision: str | None = "20260601_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint("uq_chat_messages_provider_message_sid", "chat_messages", ["provider_message_sid"])


def downgrade() -> None:
    op.drop_constraint("uq_chat_messages_provider_message_sid", "chat_messages", type_="unique")
