"""add btc_touch_markets table for series 10016

Revision ID: touch_001
Revises: exp018_001
Create Date: 2026-03-15

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

# revision identifiers, used by Alembic.
revision: str = "touch_001"
down_revision: Union[str, None] = "exp018_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "btc_touch_markets",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("condition_id", sa.String(), nullable=False, unique=True),
        sa.Column("market_title", sa.String()),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("target_price", sa.Float(), nullable=False),
        sa.Column("creation_date", sa.DateTime(timezone=True)),
        sa.Column("resolved", sa.Boolean(), server_default="false"),
        sa.Column("outcome", sa.Integer()),
        sa.Column("market_price_at_snapshot", sa.Float()),
        sa.Column("btc_price_at_snapshot", sa.Float()),
        sa.Column("btc_vol_24h", sa.Float()),
        sa.Column("btc_vol_7d", sa.Float()),
        sa.Column("btc_vol_30d", sa.Float()),
        sa.Column("distance_pct", sa.Float()),
        sa.Column("abs_distance_pct", sa.Float()),
        sa.Column("days_remaining", sa.Float()),
        sa.Column("bs_prob_nodrift", sa.Float()),
        sa.Column("bs_prob_withdrift", sa.Float()),
        sa.Column("bs_edge", sa.Float()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "idx_btc_touch_end_date",
        "btc_touch_markets",
        ["end_date"],
    )
    op.create_index(
        "idx_btc_touch_resolved",
        "btc_touch_markets",
        ["resolved"],
    )


def downgrade() -> None:
    op.drop_table("btc_touch_markets")
