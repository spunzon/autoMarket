"""add smart money tables

Revision ID: 001
Revises:
Create Date: 2026-02-23

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "smart_money_001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "polymarket_market_snapshots",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("condition_id", sa.String(), nullable=False, index=True),
        sa.Column("market_title", sa.String(), nullable=True),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hours_before_close", sa.Float(), nullable=False),
        sa.Column("up_price", sa.Float(), nullable=True),
        sa.Column("down_price", sa.Float(), nullable=True),
        sa.Column("volume", sa.Float(), nullable=True),
        sa.Column("outcome", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "condition_id", "snapshot_time", name="uq_market_snapshot"
        ),
    )

    op.create_table(
        "polymarket_holder_snapshots",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("snapshot_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("wallet", sa.String(), nullable=False),
        sa.Column("outcome_index", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("name", sa.String(), nullable=True, server_default=""),
        sa.Column("pseudonym", sa.String(), nullable=True, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "polymarket_trader_stats",
        sa.Column("wallet", sa.String(), primary_key=True),
        sa.Column("pnl", sa.Float(), nullable=True),
        sa.Column("vol", sa.Float(), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("verified_badge", sa.Boolean(), server_default="false"),
        sa.Column(
            "last_updated",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("polymarket_trader_stats")
    op.drop_table("polymarket_holder_snapshots")
    op.drop_table("polymarket_market_snapshots")
