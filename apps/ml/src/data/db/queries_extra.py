"""Extended DB queries — open interest, liquidations, trends, L/S, features.

Split from queries.py to keep files under 300 lines.
All functions are re-exported from queries.py for backwards compatibility.
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.data.db.models import (
    Feature,
    RawGoogleTrends,
    RawLiquidation,
    RawLongShort,
    RawOpenInterest,
)
from src.data.schemas import (
    GoogleTrendsData,
    LiquidationData,
    LongShortData,
    OpenInterestData,
)

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# Open Interest
# ------------------------------------------------------------------


def upsert_open_interest(session: Session, data: list[OpenInterestData]) -> int:
    """Upsert open interest snapshots. Returns count of rows affected."""
    if not data:
        return 0

    rows = [
        {
            "timestamp": d.timestamp,
            "symbol": d.symbol,
            "open_interest": d.open_interest,
            "sum_open_interest_value": d.sum_open_interest_value,
        }
        for d in data
    ]

    stmt = pg_insert(RawOpenInterest).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["timestamp", "symbol"],
        set_={
            "open_interest": stmt.excluded.open_interest,
            "sum_open_interest_value": stmt.excluded.sum_open_interest_value,
        },
    )
    session.execute(stmt)
    session.commit()

    logger.info("Upserted %d open interest records", len(rows))
    return len(rows)


def get_open_interest(
    session: Session,
    symbol: str = "BTCUSDT",
    since: datetime | None = None,
) -> list[RawOpenInterest]:
    """Return open interest records ordered by timestamp ASC."""
    stmt = select(RawOpenInterest).where(RawOpenInterest.symbol == symbol)
    if since is not None:
        stmt = stmt.where(RawOpenInterest.timestamp >= since)
    stmt = stmt.order_by(RawOpenInterest.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


# ------------------------------------------------------------------
# Liquidations
# ------------------------------------------------------------------


def insert_liquidations(session: Session, data: list[LiquidationData]) -> int:
    """Insert liquidation events, silently ignoring duplicates.

    Uses ON CONFLICT DO NOTHING on (timestamp, symbol, side, price).
    Returns count of newly inserted rows.
    """
    if not data:
        return 0

    rows = [
        {
            "timestamp": d.timestamp,
            "symbol": d.symbol,
            "side": d.side,
            "qty": d.qty,
            "price": d.price,
            "notional": d.notional,
        }
        for d in data
    ]

    stmt = pg_insert(RawLiquidation).values(rows)
    stmt = stmt.on_conflict_do_nothing(constraint="uq_liquidation")
    result = session.execute(stmt)
    session.commit()

    rc = getattr(result, "rowcount", -1)
    inserted = rc if rc >= 0 else len(rows)
    logger.info("Inserted %d liquidation records (of %d attempted)", inserted, len(rows))
    return inserted


def get_liquidations(
    session: Session,
    symbol: str = "BTCUSDT",
    since: datetime | None = None,
) -> list[RawLiquidation]:
    """Return liquidation events ordered by timestamp ASC."""
    stmt = select(RawLiquidation).where(RawLiquidation.symbol == symbol)
    if since is not None:
        stmt = stmt.where(RawLiquidation.timestamp >= since)
    stmt = stmt.order_by(RawLiquidation.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


# ------------------------------------------------------------------
# Google Trends
# ------------------------------------------------------------------


def upsert_google_trends(session: Session, data: list[GoogleTrendsData]) -> int:
    """Upsert Google Trends interest records. Returns count of rows affected.

    Deduplicates by (timestamp, keyword) before inserting.
    """
    if not data:
        return 0

    seen: dict[tuple, GoogleTrendsData] = {}
    for d in data:
        seen[(d.timestamp, d.keyword)] = d
    data = list(seen.values())

    rows = [
        {
            "timestamp": d.timestamp,
            "keyword": d.keyword,
            "interest": d.interest,
        }
        for d in data
    ]

    stmt = pg_insert(RawGoogleTrends).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["timestamp", "keyword"],
        set_={"interest": stmt.excluded.interest},
    )
    session.execute(stmt)
    session.commit()

    logger.info("Upserted %d Google Trends records", len(rows))
    return len(rows)


def get_google_trends(
    session: Session,
    keyword: str = "Bitcoin",
    since: datetime | None = None,
) -> list[RawGoogleTrends]:
    """Return Google Trends records ordered by timestamp ASC."""
    stmt = select(RawGoogleTrends).where(RawGoogleTrends.keyword == keyword)
    if since is not None:
        stmt = stmt.where(RawGoogleTrends.timestamp >= since)
    stmt = stmt.order_by(RawGoogleTrends.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


# ------------------------------------------------------------------
# Long/Short Ratio
# ------------------------------------------------------------------


def upsert_long_short(session: Session, data: list[LongShortData]) -> int:
    """Upsert Long/Short ratio records. Returns count of rows upserted."""
    if not data:
        return 0

    rows = [
        {
            "timestamp": d.timestamp,
            "symbol": d.symbol,
            "source": d.source,
            "long_ratio": d.long_ratio,
            "short_ratio": d.short_ratio,
            "ls_ratio": d.ls_ratio,
        }
        for d in data
    ]

    stmt = pg_insert(RawLongShort).values(rows)
    stmt = stmt.on_conflict_do_nothing(
        index_elements=["timestamp", "symbol", "source"],
    )
    session.execute(stmt)
    session.commit()

    logger.info("Upserted %d long/short ratio records", len(rows))
    return len(rows)


# ------------------------------------------------------------------
# Features
# ------------------------------------------------------------------


def upsert_feature(
    session: Session,
    timestamp: datetime,
    features_json: dict,
    target: int | None = None,
) -> None:
    """Upsert a feature row. ON CONFLICT (timestamp) DO UPDATE."""
    values = {
        "timestamp": timestamp,
        "feature_data": features_json,
        "target": target,
    }
    stmt = pg_insert(Feature).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["timestamp"],
        set_={
            "feature_data": stmt.excluded.feature_data,
            "target": stmt.excluded.target,
        },
    )
    session.execute(stmt)
    session.commit()
