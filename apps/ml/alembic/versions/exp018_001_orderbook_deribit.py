"""add raw_orderbook and raw_deribit_options tables

Revision ID: exp018_001
Revises: live_trading_001
Create Date: 2026-03-15

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# revision identifiers, used by Alembic.
revision: str = "exp018_001"
down_revision: Union[str, None] = "live_trading_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "raw_orderbook",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False, server_default="BTCUSDT"),
        sa.Column("mid_price", sa.Float(), nullable=False),
        sa.Column("bid_vol_05pct", sa.Float()),
        sa.Column("ask_vol_05pct", sa.Float()),
        sa.Column("imbalance_05pct", sa.Float()),
        sa.Column("bid_vol_1pct", sa.Float()),
        sa.Column("ask_vol_1pct", sa.Float()),
        sa.Column("imbalance_1pct", sa.Float()),
        sa.Column("bid_vol_2pct", sa.Float()),
        sa.Column("ask_vol_2pct", sa.Float()),
        sa.Column("imbalance_2pct", sa.Float()),
        sa.Column("bid_levels_05pct", sa.Integer()),
        sa.Column("ask_levels_05pct", sa.Integer()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )
    op.create_index("idx_raw_orderbook_ts", "raw_orderbook", ["timestamp"], postgresql_using="btree")

    op.create_table(
        "raw_deribit_options",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False, server_default="BTC"),
        sa.Column("put_call_ratio", sa.Float()),
        sa.Column("iv_skew_25d", sa.Float()),
        sa.Column("atm_iv", sa.Float()),
        sa.Column("total_open_interest", sa.Float()),
        sa.Column("put_volume", sa.Float()),
        sa.Column("call_volume", sa.Float()),
        sa.Column("raw_json", JSONB()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "idx_raw_deribit_ts", "raw_deribit_options", ["timestamp"], postgresql_using="btree"
    )


def downgrade() -> None:
    op.drop_table("raw_deribit_options")
    op.drop_table("raw_orderbook")
