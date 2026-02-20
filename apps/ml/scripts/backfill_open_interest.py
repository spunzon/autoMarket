#!/usr/bin/env python
"""Backfill historical Binance BTCUSDT open interest into PostgreSQL.

Usage (inside ml-api container):
    python scripts/backfill_open_interest.py
    python scripts/backfill_open_interest.py --days 180
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from src.data.collectors.binance import BinanceCollector
from src.data.db.queries import upsert_open_interest
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

REQUEST_DELAY_S = 0.5
RECORDS_PER_REQUEST = 500


async def run_backfill(days: int) -> None:
    end = datetime.now(UTC)
    start = end - timedelta(days=days)

    print(f"Backfill open interest: BTCUSDT | last {days} days")
    print(f"Range: {start.strftime('%Y-%m-%d %H:%M UTC')} → {end.strftime('%Y-%m-%d %H:%M UTC')}")
    print()

    collector = BinanceCollector(symbol="BTCUSDT")
    session = SessionLocal()
    grand_total = 0
    current = start

    try:
        while current < end:
            chunk_end = min(current + timedelta(days=21), end)  # ~500 1h records per chunk

            data = await collector.fetch_open_interest_history(
                start_time=current,
                end_time=chunk_end,
                period="1h",
                limit=RECORDS_PER_REQUEST,
            )

            if data:
                count = upsert_open_interest(session, data)
                grand_total += count
                print(
                    f"  {current.strftime('%Y-%m-%d')} → {chunk_end.strftime('%Y-%m-%d')}: "
                    f"{count} records"
                )
            else:
                print(f"  {current.strftime('%Y-%m-%d')}: no data")

            current = chunk_end + timedelta(hours=1)
            await asyncio.sleep(REQUEST_DELAY_S)

    finally:
        session.close()

    print(f"\nBackfill complete: {grand_total} open interest records")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Binance open interest history")
    parser.add_argument("--days", type=int, default=180, help="Number of days (default: 180)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    asyncio.run(run_backfill(args.days))


if __name__ == "__main__":
    main()
