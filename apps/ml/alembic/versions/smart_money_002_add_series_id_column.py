"""add series_id column to polymarket_market_snapshots

Revision ID: smart_money_002
Revises: smart_money_001
Create Date: 2026-02-25

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "smart_money_002"
down_revision: Union[str, None] = "smart_money_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "polymarket_market_snapshots",
        sa.Column(
            "series_id",
            sa.String(),
            nullable=False,
            server_default="10114",
        ),
    )
    op.create_index(
        "ix_market_snapshots_series_id",
        "polymarket_market_snapshots",
        ["series_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_market_snapshots_series_id", "polymarket_market_snapshots")
    op.drop_column("polymarket_market_snapshots", "series_id")
