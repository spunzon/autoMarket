"""add live_trades table

Revision ID: live_trading_001
Revises: paper_trading_001
Create Date: 2026-03-14

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "live_trading_001"
down_revision: Union[str, None] = "paper_trading_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "live_trades",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("condition_id", sa.String(), nullable=False, index=True),
        sa.Column("series_id", sa.String(), nullable=False),
        sa.Column("order_id", sa.String(), nullable=False, unique=True),
        sa.Column("direction", sa.String(4), nullable=False),
        sa.Column("model_name", sa.String(), nullable=False),
        sa.Column("model_version", sa.Integer(), nullable=False),
        sa.Column("model_prob", sa.Float(), nullable=False),
        sa.Column("edge", sa.Float(), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("requested_size", sa.Float(), nullable=False),
        sa.Column("filled_size", sa.Float(), nullable=True),
        sa.Column("avg_fill_price", sa.Float(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("market_end_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.Integer(), nullable=True),
        sa.Column("pnl", sa.Float(), nullable=True),
        sa.Column("fee_paid", sa.Float(), nullable=True),
        sa.Column("is_dry_run", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("live_trades")
