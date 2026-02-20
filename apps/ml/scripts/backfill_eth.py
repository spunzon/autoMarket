#!/usr/bin/env python
"""Backfill historical Binance ETHUSDT klines into PostgreSQL.

Usage (inside ml-api container):
    python scripts/backfill_eth.py
    python scripts/backfill_eth.py --days 180
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from backfill_history import run_backfill

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill ETHUSDT historical klines")
    parser.add_argument("--days", type=int, default=180, help="Number of days (default: 180)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    asyncio.run(run_backfill(args.days, ["5m", "1h"], "ETHUSDT"))


if __name__ == "__main__":
    main()
