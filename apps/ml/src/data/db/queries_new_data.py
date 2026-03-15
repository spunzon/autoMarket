"""DB queries for EXP-018 new data tables: orderbook and Deribit options.

Split from queries_extra.py to keep files under 300 lines.
All functions are re-exported from queries.py for backwards compatibility.
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.data.db.models import RawDeribitOptions, RawOrderbook
from src.data.schemas import DeribitOptionsData, OrderbookData

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# Order Book
# ------------------------------------------------------------------


def insert_orderbook(session: Session, data: OrderbookData) -> int:
    """Insert a single orderbook snapshot. Returns 1 on success."""
    row = {
        "timestamp": data.timestamp,
        "symbol": data.symbol,
        "mid_price": data.mid_price,
        "bid_vol_05pct": data.bid_vol_05pct,
        "ask_vol_05pct": data.ask_vol_05pct,
        "imbalance_05pct": data.imbalance_05pct,
        "bid_vol_1pct": data.bid_vol_1pct,
        "ask_vol_1pct": data.ask_vol_1pct,
        "imbalance_1pct": data.imbalance_1pct,
        "bid_vol_2pct": data.bid_vol_2pct,
        "ask_vol_2pct": data.ask_vol_2pct,
        "imbalance_2pct": data.imbalance_2pct,
        "bid_levels_05pct": data.bid_levels_05pct,
        "ask_levels_05pct": data.ask_levels_05pct,
    }
    session.execute(pg_insert(RawOrderbook).values(row))
    session.commit()
    logger.info("Inserted 1 orderbook snapshot")
    return 1


def get_orderbook(
    session: Session,
    symbol: str = "BTCUSDT",
    since: datetime | None = None,
) -> list[RawOrderbook]:
    """Return orderbook snapshots ordered by timestamp ASC."""
    stmt = select(RawOrderbook).where(RawOrderbook.symbol == symbol)
    if since is not None:
        stmt = stmt.where(RawOrderbook.timestamp >= since)
    stmt = stmt.order_by(RawOrderbook.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


# ------------------------------------------------------------------
# Deribit Options
# ------------------------------------------------------------------


def insert_deribit_options(session: Session, data: DeribitOptionsData) -> int:
    """Insert a single Deribit options snapshot. Returns 1 on success."""
    row = {
        "timestamp": data.timestamp,
        "currency": data.currency,
        "put_call_ratio": data.put_call_ratio,
        "iv_skew_25d": data.iv_skew_25d,
        "atm_iv": data.atm_iv,
        "total_open_interest": data.total_open_interest,
        "put_volume": data.put_volume,
        "call_volume": data.call_volume,
        "raw_json": data.raw_json,
    }
    session.execute(pg_insert(RawDeribitOptions).values(row))
    session.commit()
    logger.info("Inserted 1 Deribit options snapshot")
    return 1


def get_deribit_options(
    session: Session,
    currency: str = "BTC",
    since: datetime | None = None,
) -> list[RawDeribitOptions]:
    """Return Deribit options snapshots ordered by timestamp ASC."""
    stmt = select(RawDeribitOptions).where(RawDeribitOptions.currency == currency)
    if since is not None:
        stmt = stmt.where(RawDeribitOptions.timestamp >= since)
    stmt = stmt.order_by(RawDeribitOptions.timestamp.asc())
    return list(session.execute(stmt).scalars().all())
