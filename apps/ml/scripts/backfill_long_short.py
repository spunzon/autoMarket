#!/usr/bin/env python
"""Backfill Binance Top Trader Long/Short Ratio data.

Downloads ~500 hours of data from 3 public Binance Futures endpoints:
1. globalLongShortAccountRatio — all accounts
2. topLongShortAccountRatio — top traders by account count
3. topLongShortPositionRatio — top traders by position size

No API key required. Inserts into raw_long_short table.

Usage: docker compose exec ml-api python scripts/backfill_long_short.py
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

import httpx
import psycopg

SYMBOL = "BTCUSDT"
PERIOD = "1h"
LIMIT = 500

ENDPOINTS = [
    ("global", "https://fapi.binance.com/futures/data/globalLongShortAccountRatio"),
    ("top_account", "https://fapi.binance.com/futures/data/topLongShortAccountRatio"),
    ("top_position", "https://fapi.binance.com/futures/data/topLongShortPositionRatio"),
]

DB_DSN = "postgresql://user:pass@db:5432/predictor"

INSERT_SQL = """
INSERT INTO raw_long_short (timestamp, symbol, source, long_ratio, short_ratio, ls_ratio)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (timestamp, symbol, source) DO NOTHING
"""


def fetch_endpoint(name: str, url: str) -> list[dict]:
    """Fetch data from a single Binance endpoint."""
    params = {"symbol": SYMBOL, "period": PERIOD, "limit": LIMIT}
    print(f"  Fetching {name} from {url}...")

    with httpx.Client(timeout=30) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()

    print(f"  -> Got {len(data)} records")
    return data


def main() -> None:
    print("=" * 60)
    print("Backfill Binance Long/Short Ratio Data")
    print("=" * 60)

    conn = psycopg.connect(DB_DSN)
    total_inserted = 0

    try:
        for source_name, url in ENDPOINTS:
            print(f"\n--- {source_name} ---")
            try:
                records = fetch_endpoint(source_name, url)
            except Exception as e:
                print(f"  ERROR fetching {source_name}: {e}")
                continue

            inserted = 0
            with conn.cursor() as cur:
                for rec in records:
                    ts_ms = int(rec.get("timestamp", 0))
                    ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
                    long_ratio = float(rec.get("longAccount", rec.get("longPosition", 0)))
                    short_ratio = float(rec.get("shortAccount", rec.get("shortPosition", 0)))
                    ls_ratio = float(rec.get("longShortRatio", 0))

                    cur.execute(
                        INSERT_SQL,
                        (
                            ts,
                            SYMBOL,
                            source_name,
                            long_ratio,
                            short_ratio,
                            ls_ratio,
                        ),
                    )
                    inserted += cur.rowcount

                conn.commit()

            print(f"  Inserted: {inserted} new rows (of {len(records)} fetched)")
            total_inserted += inserted
            time.sleep(0.5)  # Be polite to the API

    finally:
        conn.close()

    print(f"\n{'=' * 60}")
    print(f"Total inserted: {total_inserted} rows")
    print("Done.")


if __name__ == "__main__":
    main()
