#!/usr/bin/env python
"""Backfill historical Binance BTCUSDT perpetual futures klines.

Downloads up to 180 days of 5m and 1h candles from fapi.binance.com
and stores them with symbol='BTCUSDT_PERP' in the raw_klines table.

Usage (inside ml-api container):
    python scripts/backfill_btc_perp.py
    python scripts/backfill_btc_perp.py --days 180
    python scripts/backfill_btc_perp.py --days 90 --intervals 5m,1h
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import UTC, datetime, timedelta

from src.data.collectors.binance import MAX_KLINES_PER_REQUEST, BinanceCollector
from src.data.db.queries import upsert_klines
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

REQUEST_DELAY_S = 0.1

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
    minutes_per_candle = INTERVAL_MINUTES[interval]
    total_minutes = days * 24 * 60
    return total_minutes // minutes_per_candle


def _estimate_pages(total_candles: int) -> int:
    return (total_candles + MAX_KLINES_PER_REQUEST - 1) // MAX_KLINES_PER_REQUEST


def _progress_bar(current: int, total: int, width: int = 40) -> str:
    pct = min(1.0, current / max(total, 1))
    filled = int(width * pct)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct:6.1%}"


async def backfill_perp_interval(
    collector: BinanceCollector,
    interval: str,
    start: datetime,
    end: datetime,
) -> int:
    """Download and upsert all perp klines for a single interval."""
    est_candles = _estimate_candles(int((end - start).total_seconds() / 86400), interval)
    est_pages = _estimate_pages(est_candles)

    current_start = start
    page = 0
    total_upserted = 0

    session = SessionLocal()
    try:
        while current_start < end:
            page += 1

            batch = await collector.fetch_perp_klines(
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
                f"\r  PERP {interval} {bar}  "
                f"page {page}/{est_pages}  "
                f"{total_upserted:>7,} candles  "
                f"({ts_from} -> {ts_to})",
                end="",
                flush=True,
            )

            last_ts = batch[-1].timestamp
            current_start = datetime.fromtimestamp(last_ts.timestamp() + 0.001, tz=UTC)

            if len(batch) < MAX_KLINES_PER_REQUEST:
                break

            await asyncio.sleep(REQUEST_DELAY_S)

        bar = _progress_bar(page, page)
        print(
            f"\r  PERP {interval} {bar}  "
            f"page {page}/{page}  {total_upserted:>7,} candles  {'DONE':>30}",
        )
    finally:
        session.close()

    return total_upserted


async def run_backfill(days: int, intervals: list[str]) -> None:
    end = datetime.now(UTC)
    start = end - timedelta(days=days)

    print(f"Backfill: BTCUSDT_PERP | {days} days | intervals: {', '.join(intervals)}")
    print(f"Range: {start.strftime('%Y-%m-%d %H:%M UTC')} -> {end.strftime('%Y-%m-%d %H:%M UTC')}")
    print()

    collector = BinanceCollector(symbol="BTCUSDT")
    grand_total = 0
    t0 = time.monotonic()

    for interval in intervals:
        est = _estimate_candles(days, interval)
        pages = _estimate_pages(est)
        print(f"  {interval}: ~{est:,} candles expected ({pages} pages)")

        count = await backfill_perp_interval(collector, interval, start, end)
        grand_total += count

    elapsed = time.monotonic() - t0
    print()
    print(f"Backfill complete: {grand_total:,} total candles in {elapsed:.1f}s")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill historical Binance BTCUSDT perpetual futures klines",
    )
    parser.add_argument("--days", type=int, default=180, help="Days to backfill (default: 180)")
    parser.add_argument(
        "--intervals", type=str, default="5m,15m,1h", help="Candle intervals (default: 5m,15m,1h)"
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

    asyncio.run(run_backfill(args.days, intervals))


if __name__ == "__main__":
    main()
