"""Frequently used database queries — upsert helpers for raw data."""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.data.db.models import Feature, RawFunding, RawKline, RawPolymarket
from src.data.schemas import FundingRateData, OHLCVData, PolymarketData

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# Klines
# ------------------------------------------------------------------


_UPSERT_CHUNK_SIZE = 250  # Stay well under PostgreSQL's 65535 param limit


def upsert_klines(session: Session, klines: list[OHLCVData]) -> int:
    """Upsert OHLCV klines in chunks. Returns count of rows affected."""
    if not klines:
        return 0

    rows = [
        {
            "timestamp": k.timestamp,
            "symbol": k.symbol,
            "interval": k.interval,
            "open": k.open,
            "high": k.high,
            "low": k.low,
            "close": k.close,
            "volume": k.volume,
            "quote_volume": k.quote_volume,
            "taker_buy_volume": k.taker_buy_volume,
            "taker_sell_volume": k.taker_sell_volume,
            "num_trades": k.num_trades,
        }
        for k in klines
    ]

    for i in range(0, len(rows), _UPSERT_CHUNK_SIZE):
        chunk = rows[i : i + _UPSERT_CHUNK_SIZE]
        stmt = pg_insert(RawKline).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=["timestamp", "symbol", "interval"],
            set_={
                "open": stmt.excluded.open,
                "high": stmt.excluded.high,
                "low": stmt.excluded.low,
                "close": stmt.excluded.close,
                "volume": stmt.excluded.volume,
                "quote_volume": stmt.excluded.quote_volume,
                "taker_buy_volume": stmt.excluded.taker_buy_volume,
                "taker_sell_volume": stmt.excluded.taker_sell_volume,
                "num_trades": stmt.excluded.num_trades,
            },
        )
        session.execute(stmt)
    session.commit()

    logger.info("Upserted %d klines", len(rows))
    return len(rows)


# ------------------------------------------------------------------
# Funding rates
# ------------------------------------------------------------------


def upsert_funding_rates(session: Session, rates: list[FundingRateData]) -> int:
    """Upsert funding rate records. Returns count of rows affected."""
    if not rates:
        return 0

    rows = [
        {
            "timestamp": r.timestamp,
            "symbol": r.symbol,
            "funding_rate": r.funding_rate,
            "mark_price": r.mark_price,
            "index_price": r.index_price,
        }
        for r in rates
    ]

    stmt = pg_insert(RawFunding).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["timestamp", "symbol"],
        set_={
            "funding_rate": stmt.excluded.funding_rate,
            "mark_price": stmt.excluded.mark_price,
            "index_price": stmt.excluded.index_price,
        },
    )
    session.execute(stmt)
    session.commit()

    logger.info("Upserted %d funding rates", len(rows))
    return len(rows)


# ------------------------------------------------------------------
# Polymarket
# ------------------------------------------------------------------


def upsert_polymarket(session: Session, snapshots: list[PolymarketData]) -> int:
    """Upsert Polymarket contract snapshots. Returns count of rows affected."""
    if not snapshots:
        return 0

    rows = [
        {
            "timestamp": s.timestamp,
            "contract_id": s.contract_id,
            "yes_price": s.yes_price,
            "no_price": s.no_price,
            "volume": s.volume,
            "spread": s.spread,
            "liquidity": s.liquidity,
        }
        for s in snapshots
    ]

    stmt = pg_insert(RawPolymarket).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["timestamp", "contract_id"],
        set_={
            "yes_price": stmt.excluded.yes_price,
            "no_price": stmt.excluded.no_price,
            "volume": stmt.excluded.volume,
            "spread": stmt.excluded.spread,
            "liquidity": stmt.excluded.liquidity,
        },
    )
    session.execute(stmt)
    session.commit()

    logger.info("Upserted %d polymarket snapshots", len(rows))
    return len(rows)


# ------------------------------------------------------------------
# Read helpers
# ------------------------------------------------------------------


def get_latest_kline_timestamp(
    session: Session,
    symbol: str = "BTCUSDT",
    interval: str | None = None,
) -> datetime | None:
    """Return the most recent kline timestamp for a symbol (and optional interval), or None."""
    stmt = select(RawKline.timestamp).where(RawKline.symbol == symbol)
    if interval is not None:
        stmt = stmt.where(RawKline.interval == interval)
    stmt = stmt.order_by(RawKline.timestamp.desc()).limit(1)
    row = session.execute(stmt).scalar_one_or_none()
    return row


def get_klines(
    session: Session,
    symbol: str = "BTCUSDT",
    interval: str = "1h",
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[RawKline]:
    """Return klines ordered by timestamp ASC, optionally filtered by time range."""
    stmt = select(RawKline).where(RawKline.symbol == symbol, RawKline.interval == interval)
    if since is not None:
        stmt = stmt.where(RawKline.timestamp >= since)
    if until is not None:
        stmt = stmt.where(RawKline.timestamp <= until)
    stmt = stmt.order_by(RawKline.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


def get_funding_rates(
    session: Session,
    symbol: str = "BTCUSDT",
    since: datetime | None = None,
) -> list[RawFunding]:
    """Return funding rates ordered by timestamp ASC."""
    stmt = select(RawFunding).where(RawFunding.symbol == symbol)
    if since is not None:
        stmt = stmt.where(RawFunding.timestamp >= since)
    stmt = stmt.order_by(RawFunding.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


def get_polymarket_snapshots(
    session: Session,
    since: datetime | None = None,
) -> list[RawPolymarket]:
    """Return Polymarket snapshots ordered by timestamp ASC."""
    stmt = select(RawPolymarket)
    if since is not None:
        stmt = stmt.where(RawPolymarket.timestamp >= since)
    stmt = stmt.order_by(RawPolymarket.timestamp.asc())
    return list(session.execute(stmt).scalars().all())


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
        set_={"feature_data": stmt.excluded.feature_data, "target": stmt.excluded.target},
    )
    session.execute(stmt)
    session.commit()
