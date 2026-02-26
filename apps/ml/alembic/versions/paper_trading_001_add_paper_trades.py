"""add paper_trades table

Revision ID: paper_trading_001
Revises: smart_money_002
Create Date: 2026-02-26

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

# revision identifiers, used by Alembic.
revision: str = "paper_trading_001"
down_revision: Union[str, None] = "smart_money_002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "paper_trades",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("condition_id", sa.String(), nullable=False, index=True),
        sa.Column("market_end_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("series_id", sa.String(), nullable=False, server_default="10684"),
        sa.Column("model_name", sa.String(), nullable=False),
        sa.Column("model_version", sa.Integer(), nullable=False),
        sa.Column("model_prob", sa.Float(), nullable=False),
        sa.Column("market_prob", sa.Float(), nullable=False),
        sa.Column("edge", sa.Float(), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=False),
        sa.Column("bet_size", sa.Float(), nullable=False),
        sa.Column("kelly_fraction", sa.Float(), nullable=False),
        sa.Column("outcome", sa.Integer(), nullable=True),
        sa.Column("pnl", sa.Float(), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.Column("features_snapshot", JSONB(), nullable=True),
        sa.UniqueConstraint("condition_id", "model_name", name="uq_paper_trade_market_model"),
    )


def downgrade() -> None:
    op.drop_table("paper_trades")
