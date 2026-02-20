#!/usr/bin/env python
"""Backfill historical macro hourly klines (S&P 500, Gold, DXY) via Yahoo Finance.

Usage (inside ml-api container):
    python scripts/backfill_macro.py
    python scripts/backfill_macro.py --days 180

Symbols:
  ES=F      → S&P 500 E-mini futures
  GC=F      → Gold futures
  DX-Y.NYB  → US Dollar Index

Note: Yahoo Finance 1h data supports up to 730 days back.
Markets are closed weekends/holidays — gaps are expected.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from src.data.collectors.yahoo import YahooCollector
from src.data.db.queries import upsert_klines
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]


async def run_backfill(days: int) -> None:
    end = datetime.now(UTC)
    start = end - timedelta(days=days)

    print(f"Backfill macro klines: {', '.join(SYMBOLS)}")
    print(f"Range: {start.strftime('%Y-%m-%d')} → {end.strftime('%Y-%m-%d')}")
    print()

    collector = YahooCollector(symbols=SYMBOLS)
    session = SessionLocal()
    grand_total = 0

    try:
        bulk = await collector.fetch_hourly_klines_bulk_range(start=start, end=end)
        for sym, klines in bulk.items():
            if not klines:
                print(f"  {sym}: 0 candles (no data returned)")
                continue
            count = upsert_klines(session, klines)
            grand_total += count
            print(f"  {sym}: {count} candles upserted")
    finally:
        session.close()

    print(f"\nBackfill complete: {grand_total} total macro candles")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill macro hourly klines via Yahoo Finance")
    parser.add_argument("--days", type=int, default=180, help="Number of days (default: 180)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    asyncio.run(run_backfill(args.days))


if __name__ == "__main__":
    main()
