#!/usr/bin/env python
"""Backfill historical funding rates from Binance Futures API.

Downloads 90 days (configurable) of 8-hourly funding rate snapshots
and upserts into the raw_funding table.

Usage (inside ml-api container):
    python scripts/backfill_funding.py
    python scripts/backfill_funding.py --days 90

Idempotent: uses upsert (ON CONFLICT DO UPDATE), safe to run multiple times.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

from src.data.collectors.binance import BinanceCollector
from src.data.db.queries import upsert_funding_rates
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

# Binance returns max 1000 funding rates per request.
# BTC funding rate every 8h → 1000 entries = ~333 days.
MAX_PER_REQUEST = 1000
REQUEST_DELAY_S = 0.1


def _progress_bar(current: int, total: int, width: int = 40) -> str:
    pct = min(1.0, current / max(total, 1))
    filled = int(width * pct)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct:6.1%}"


async def run_backfill(days: int, symbol: str) -> None:
    """Fetch and upsert historical funding rates."""
    end = datetime.now(UTC)
    start = end - timedelta(days=days)

    # Estimate: 3 funding rates per day
    est_total = days * 3
    print(f"Backfill funding rates: {symbol} | {days} days | ~{est_total} rates expected")
    print(f"Range: {start.strftime('%Y-%m-%d %H:%M UTC')} -> {end.strftime('%Y-%m-%d %H:%M UTC')}")
    print()

    collector = BinanceCollector(symbol=symbol)
    session = SessionLocal()
    total_upserted = 0
    page = 0
    current_start = start
    t0 = time.monotonic()

    try:
        while current_start < end:
            page += 1
            batch = await collector.fetch_funding_rate_history(
                start_time=current_start,
                end_time=end,
                limit=MAX_PER_REQUEST,
            )

            if not batch:
                break

            count = upsert_funding_rates(session, batch)
            total_upserted += count

            ts_from = batch[0].timestamp.strftime("%Y-%m-%d %H:%M")
            ts_to = batch[-1].timestamp.strftime("%Y-%m-%d %H:%M")
            bar = _progress_bar(total_upserted, est_total)
            print(
                f"\r  {bar}  page {page}  {total_upserted:>5} rates  ({ts_from} -> {ts_to})",
                end="",
                flush=True,
            )

            # Advance past last entry
            last_ts = batch[-1].timestamp
            current_start = datetime.fromtimestamp(last_ts.timestamp() + 1, tz=UTC)

            if len(batch) < MAX_PER_REQUEST:
                break

            await asyncio.sleep(REQUEST_DELAY_S)

        elapsed = time.monotonic() - t0
        print(f"\n\nBackfill complete: {total_upserted} funding rates in {elapsed:.1f}s")

    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill historical Binance funding rates into PostgreSQL",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days to backfill (default: 90)",
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default="BTCUSDT",
        help="Trading pair symbol (default: BTCUSDT)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    asyncio.run(run_backfill(args.days, args.symbol))


if __name__ == "__main__":
    main()
