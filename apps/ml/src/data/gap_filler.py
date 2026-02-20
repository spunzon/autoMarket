"""Gap filler — uses collectors to backfill missing data points.

Groups detected gaps into contiguous ranges and calls the appropriate
collector for each range. All upserts use existing idempotent queries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from src.data.db.health_queries import SourceConfig
from src.data.db.queries import (
    upsert_funding_rates,
    upsert_google_trends,
    upsert_klines,
    upsert_open_interest,
)
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)


@dataclass
class FillResult:
    source: str
    attempted: int = 0
    filled: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def _group_contiguous(
    timestamps: list[datetime], interval: timedelta
) -> list[tuple[datetime, datetime]]:
    """Group sorted timestamps into contiguous ranges.

    E.g., [10:00, 11:00, 12:00, 15:00, 16:00] with interval=1h
    -> [(10:00, 12:00), (15:00, 16:00)]
    """
    if not timestamps:
        return []

    ranges: list[tuple[datetime, datetime]] = []
    range_start = timestamps[0]
    prev = timestamps[0]

    for ts in timestamps[1:]:
        # Allow up to 1.5x interval gap to be considered contiguous
        if (ts - prev) <= interval * 1.5:
            prev = ts
        else:
            ranges.append((range_start, prev))
            range_start = ts
            prev = ts

    ranges.append((range_start, prev))
    return ranges


# Source name -> symbol mapping for Binance klines
_KLINE_SOURCE_MAP = {
    "btc_klines_1h": ("BTCUSDT", "1h"),
    "btc_klines_5m": ("BTCUSDT", "5m"),
    "eth_klines_1h": ("ETHUSDT", "1h"),
}

_MACRO_SOURCE_MAP = {
    "macro_es": "ES=F",
    "macro_gc": "GC=F",
    "macro_dxy": "DX-Y.NYB",
}


async def _fill_klines(
    source: SourceConfig, ranges: list[tuple[datetime, datetime]]
) -> FillResult:
    """Fill gaps for Binance kline sources."""
    from src.data.collectors.binance import BinanceCollector

    result = FillResult(source=source.name)
    symbol, interval = _KLINE_SOURCE_MAP[source.name]
    collector = BinanceCollector(symbol=symbol)

    for start, end in ranges:
        result.attempted += 1
        try:
            klines = await collector.fetch_klines_paginated(
                interval=interval, start_time=start, end_time=end
            )
            if klines:
                session = SessionLocal()
                try:
                    upsert_klines(session, klines)
                finally:
                    session.close()
                result.filled += len(klines)
            else:
                result.failed += 1
                result.errors.append(f"Empty response for {start}→{end}")
        except Exception as exc:
            result.failed += 1
            result.errors.append(f"{start}→{end}: {exc!s:.200}")
            logger.warning("Fill klines %s failed: %s", source.name, exc)
    return result


async def _fill_funding(
    ranges: list[tuple[datetime, datetime]],
) -> FillResult:
    """Fill gaps for funding rate data."""
    from src.data.collectors.binance import BinanceCollector

    result = FillResult(source="funding")
    collector = BinanceCollector(symbol="BTCUSDT")

    for start, end in ranges:
        result.attempted += 1
        try:
            rates = await collector.fetch_funding_rate_history(
                start_time=start, end_time=end, limit=1000
            )
            if rates:
                session = SessionLocal()
                try:
                    upsert_funding_rates(session, rates)
                finally:
                    session.close()
                result.filled += len(rates)
        except Exception as exc:
            result.failed += 1
            result.errors.append(f"{start}→{end}: {exc!s:.200}")
            logger.warning("Fill funding failed: %s", exc)
    return result


async def _fill_open_interest(
    source: SourceConfig, ranges: list[tuple[datetime, datetime]]
) -> FillResult:
    """Fill gaps for open interest data (max 30 days)."""
    from src.data.collectors.binance import BinanceCollector

    result = FillResult(source="open_interest")
    collector = BinanceCollector(symbol="BTCUSDT")
    cutoff = datetime.now(UTC) - timedelta(days=source.max_backfill_days or 30)

    for start, end in ranges:
        if start < cutoff:
            continue
        result.attempted += 1
        try:
            data = await collector.fetch_open_interest_history(
                start_time=start, end_time=end, period="1h", limit=500
            )
            if data:
                session = SessionLocal()
                try:
                    upsert_open_interest(session, data)
                finally:
                    session.close()
                result.filled += len(data)
        except Exception as exc:
            result.failed += 1
            result.errors.append(f"{start}→{end}: {exc!s:.200}")
            logger.warning("Fill OI failed: %s", exc)
    return result


async def _fill_macro(
    source: SourceConfig, ranges: list[tuple[datetime, datetime]]
) -> FillResult:
    """Fill gaps for macro kline sources (Yahoo Finance)."""
    from src.data.collectors.yahoo import YahooCollector

    symbol = _MACRO_SOURCE_MAP[source.name]
    result = FillResult(source=source.name)

    for start, end in ranges:
        result.attempted += 1
        try:
            yahoo = YahooCollector(symbols=[symbol])
            bulk = await yahoo.fetch_hourly_klines_bulk_range(start, end)
            klines = bulk.get(symbol, [])
            if klines:
                session = SessionLocal()
                try:
                    upsert_klines(session, klines)
                finally:
                    session.close()
                result.filled += len(klines)
        except Exception as exc:
            result.failed += 1
            result.errors.append(f"{start}→{end}: {exc!s:.200}")
            logger.warning("Fill macro %s failed: %s", source.name, exc)
    return result


async def _fill_google_trends(
    ranges: list[tuple[datetime, datetime]],
) -> FillResult:
    """Fill gaps for Google Trends data."""
    from src.data.collectors.google_trends import GoogleTrendsCollector

    result = FillResult(source="google_trends")
    collector = GoogleTrendsCollector()

    for start, end in ranges:
        result.attempted += 1
        try:
            data = await collector.fetch_interest_range(start, end)
            if data:
                session = SessionLocal()
                try:
                    upsert_google_trends(session, data)
                finally:
                    session.close()
                result.filled += len(data)
        except Exception as exc:
            result.failed += 1
            result.errors.append(f"{start}→{end}: {exc!s:.200}")
            logger.warning("Fill Google Trends failed: %s", exc)
    return result


async def fill_gaps(source: SourceConfig, gaps: list[datetime]) -> FillResult:
    """Attempt to backfill missing data points for a source.

    Groups gaps into contiguous ranges and dispatches to the appropriate filler.
    Returns FillResult with counts and error details.
    """
    if not gaps:
        return FillResult(source=source.name)

    if not source.fillable:
        return FillResult(source=source.name)

    # Filter out gaps older than max_backfill_days
    if source.max_backfill_days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=source.max_backfill_days)
        gaps = [g for g in gaps if g >= cutoff]
        if not gaps:
            return FillResult(source=source.name)

    ranges = _group_contiguous(gaps, source.expected_interval)
    logger.info(
        "Filling %d gaps (%d ranges) for %s", len(gaps), len(ranges), source.name
    )

    if source.name in _KLINE_SOURCE_MAP:
        return await _fill_klines(source, ranges)
    if source.name == "funding":
        return await _fill_funding(ranges)
    if source.name == "open_interest":
        return await _fill_open_interest(source, ranges)
    if source.name in _MACRO_SOURCE_MAP:
        return await _fill_macro(source, ranges)
    if source.name == "google_trends":
        return await _fill_google_trends(ranges)

    return FillResult(source=source.name)
