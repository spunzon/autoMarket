#!/usr/bin/env python
"""Backfill historical Binance BTCUSDT klines into PostgreSQL.

Downloads 90 days (configurable) of 5m and 1h candlestick data,
paginating through Binance's 1000-candle-per-request limit.

Usage (inside ml-api container):
    python scripts/backfill_history.py
    python scripts/backfill_history.py --days 30
    python scripts/backfill_history.py --days 90 --intervals 5m,1h

Idempotent: uses upsert (ON CONFLICT DO UPDATE), safe to run multiple times.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime, timedelta, timezone

from src.data.collectors.binance import BinanceCollector, MAX_KLINES_PER_REQUEST
from src.data.db.queries import upsert_klines
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

# Binance rate limit: 1200 requests/min → 50ms minimum between requests.
# We use 100ms to stay well within limits.
REQUEST_DELAY_S = 0.1

# Upsert each page immediately (1000 rows) — keeps memory constant.
UPSERT_BATCH_SIZE = 1000

# Map interval strings to their duration in minutes.
INTERVAL_MINUTES = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "2h": 120,
    "4h": 240,
    "1d": 1440,
}


def _estimate_candles(days: int, interval: str) -> int:
    """Estimate total candles for a given number of days and interval."""
    minutes_per_candle = INTERVAL_MINUTES[interval]
    total_minutes = days * 24 * 60
    return total_minutes // minutes_per_candle


def _estimate_pages(total_candles: int) -> int:
    """Estimate number of API pages needed."""
    return (total_candles + MAX_KLINES_PER_REQUEST - 1) // MAX_KLINES_PER_REQUEST


def _progress_bar(current: int, total: int, width: int = 40) -> str:
    """Render a simple ASCII progress bar."""
    pct = min(1.0, current / max(total, 1))
    filled = int(width * pct)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct:6.1%}"


async def backfill_interval(
    collector: BinanceCollector,
    interval: str,
    start: datetime,
    end: datetime,
) -> int:
    """Download and upsert all klines for a single interval.

    Fetches one page at a time (1000 candles), upserts immediately,
    and shows progress after each page.

    Returns total number of candles upserted.
    """
    est_candles = _estimate_candles(
        int((end - start).total_seconds() / 86400), interval
    )
    est_pages = _estimate_pages(est_candles)

    current_start = start
    page = 0
    total_upserted = 0

    session = SessionLocal()
    try:
        while current_start < end:
            page += 1

            batch = await collector.fetch_klines(
                interval=interval,
                start_time=current_start,
                end_time=end,
                limit=MAX_KLINES_PER_REQUEST,
            )

            if not batch:
                break

            count = upsert_klines(session, batch)
            total_upserted += count

            bar = _progress_bar(page, est_pages)
            ts_from = batch[0].timestamp.strftime("%Y-%m-%d %H:%M")
            ts_to = batch[-1].timestamp.strftime("%Y-%m-%d %H:%M")
            print(
                f"\r  {interval} {bar}  "
                f"page {page}/{est_pages}  "
                f"{total_upserted:>7,} candles  "
                f"({ts_from} -> {ts_to})",
                end="",
                flush=True,
            )

            # Advance past the last candle to avoid duplicates
            last_ts = batch[-1].timestamp
            current_start = datetime.fromtimestamp(
                last_ts.timestamp() + 0.001, tz=timezone.utc
            )

            # Binance returned fewer than requested → we've reached the end
            if len(batch) < MAX_KLINES_PER_REQUEST:
                break

            # Rate limit courtesy
            await asyncio.sleep(REQUEST_DELAY_S)

        # Final progress line
        bar = _progress_bar(page, page)
        print(
            f"\r  {interval} {bar}  "
            f"page {page}/{page}  "
            f"{total_upserted:>7,} candles  "
            f"{'DONE':>30}",
        )
    finally:
        session.close()

    return total_upserted


async def run_backfill(days: int, intervals: list[str], symbol: str) -> None:
    """Main backfill orchestrator."""
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)

    print(f"Backfill: {symbol} | {days} days | intervals: {', '.join(intervals)}")
    print(
        f"Range: {start.strftime('%Y-%m-%d %H:%M UTC')} "
        f"-> {end.strftime('%Y-%m-%d %H:%M UTC')}"
    )
    print()

    collector = BinanceCollector(symbol=symbol)
    grand_total = 0
    t0 = time.monotonic()

    for interval in intervals:
        est = _estimate_candles(days, interval)
        pages = _estimate_pages(est)
        print(f"  {interval}: ~{est:,} candles expected ({pages} pages)")

        count = await backfill_interval(collector, interval, start, end)
        grand_total += count

    elapsed = time.monotonic() - t0
    print()
    print(f"Backfill complete: {grand_total:,} total candles in {elapsed:.1f}s")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill historical Binance klines into PostgreSQL",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days to backfill (default: 90)",
    )
    parser.add_argument(
        "--intervals",
        type=str,
        default="5m,1h",
        help="Comma-separated candle intervals (default: 5m,1h)",
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTCUSDT",
        help="Trading pair symbol (default: BTCUSDT)",
    )

    args = parser.parse_args()
    intervals = [i.strip() for i in args.intervals.split(",")]

    for iv in intervals:
        if iv not in INTERVAL_MINUTES:
            valid = ", ".join(INTERVAL_MINUTES)
            print(f"Error: unknown interval '{iv}'. Valid: {valid}")
            sys.exit(1)

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    asyncio.run(run_backfill(args.days, intervals, args.symbol))


if __name__ == "__main__":
    main()
