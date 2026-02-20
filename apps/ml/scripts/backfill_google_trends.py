#!/usr/bin/env python
"""Backfill historical Google Trends Bitcoin search interest.

Usage (inside ml-api container):
    python scripts/backfill_google_trends.py
    python scripts/backfill_google_trends.py --days 180

Note: fetches in 30-day chunks with 60s sleep between to respect rate limits.
Daily granularity only (pytrends limitation for >5 day ranges).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from src.data.collectors.google_trends import GoogleTrendsCollector
from src.data.db.queries import upsert_google_trends
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)


async def run_backfill(days: int, keyword: str = "Bitcoin") -> None:
    end = datetime.now(UTC)
    start = end - timedelta(days=days)

    print(f"Backfill Google Trends: '{keyword}' | last {days} days")
    print(f"Range: {start.strftime('%Y-%m-%d')} → {end.strftime('%Y-%m-%d')}")
    print("Note: fetching in 30-day chunks with delays (rate limiting)")
    print()

    collector = GoogleTrendsCollector(keyword=keyword)
    data = await collector.fetch_interest_range(start=start, end=end)

    if not data:
        print("No data returned (rate limited or unavailable)")
        return

    session = SessionLocal()
    try:
        count = upsert_google_trends(session, data)
        print(f"Upserted {count} daily records for '{keyword}'")
    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Google Trends Bitcoin interest")
    parser.add_argument("--days", type=int, default=180, help="Number of days (default: 180)")
    parser.add_argument(
        "--keyword", type=str, default="Bitcoin", help="Search keyword (default: Bitcoin)"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    asyncio.run(run_backfill(args.days, args.keyword))


if __name__ == "__main__":
    main()
