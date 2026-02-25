#!/usr/bin/env python
"""Backfill Bybit Long/Short Account Ratio — full history via cursor pagination.

Bybit's account-ratio endpoint supports cursor-based pagination going back
500+ days (vs Binance's 30-day limit). This script fetches ALL available data.

Endpoint: GET https://api.bybit.com/v5/market/account-ratio
Fields:
  - buyRatio  → long_ratio
  - sellRatio → short_ratio
  - buyRatio / sellRatio → ls_ratio
Source name in DB: 'bybit_account'

No API key required.

Usage: docker compose exec ml-api python scripts/backfill_bybit_long_short.py
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

import httpx
import psycopg

SYMBOL = "BTCUSDT"
PERIOD = "1h"
LIMIT = 500
MAX_PAGES = 60  # Safety cap (~30,000 hours = ~3.4 years)

BASE_URL = "https://api.bybit.com/v5/market/account-ratio"
DB_DSN = "postgresql://user:pass@db:5432/predictor"

INSERT_SQL = """
INSERT INTO raw_long_short (timestamp, symbol, source, long_ratio, short_ratio, ls_ratio)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (timestamp, symbol, source) DO NOTHING
"""


def fetch_page(cursor: str | None = None) -> tuple[list[dict], str]:
    """Fetch one page. Returns (records, next_cursor)."""
    params: dict = {
        "category": "linear",
        "symbol": SYMBOL,
        "period": PERIOD,
        "limit": LIMIT,
    }
    if cursor:
        params["cursor"] = cursor

    with httpx.Client(timeout=20) as client:
        resp = client.get(BASE_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

    if data.get("retCode") != 0:
        raise RuntimeError(f"Bybit error: {data}")

    result = data.get("result", {})
    records = result.get("list", [])
    next_cursor = result.get("nextPageCursor", "")
    return records, next_cursor


def main() -> None:
    print("=" * 60)
    print("Backfill Bybit Long/Short Ratio (full history)")
    print("=" * 60)

    conn = psycopg.connect(DB_DSN)
    total_inserted = 0
    total_fetched = 0
    cursor = None
    page = 0

    try:
        while page < MAX_PAGES:
            print(f"\n--- Page {page + 1} ---")
            try:
                records, next_cursor = fetch_page(cursor)
            except Exception as e:
                print(f"  ERROR: {e}")
                break

            if not records:
                print("  No records returned. Done.")
                break

            # Parse timestamps for display
            first_ts = datetime.fromtimestamp(int(records[-1]["timestamp"]) / 1000, tz=UTC)
            last_ts = datetime.fromtimestamp(int(records[0]["timestamp"]) / 1000, tz=UTC)
            print(f"  {len(records)} records | {first_ts.date()} → {last_ts.date()}")

            inserted = 0
            with conn.cursor() as cur:
                for rec in records:
                    ts_ms = int(rec["timestamp"])
                    ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
                    long_r = float(rec["buyRatio"])
                    short_r = float(rec["sellRatio"])
                    # Avoid division by zero
                    ls_r = long_r / short_r if short_r > 0 else 1.0

                    cur.execute(
                        INSERT_SQL,
                        (
                            ts,
                            SYMBOL,
                            "bybit_account",
                            long_r,
                            short_r,
                            ls_r,
                        ),
                    )
                    inserted += cur.rowcount

                conn.commit()

            print(f"  Inserted: {inserted} new rows")
            total_inserted += inserted
            total_fetched += len(records)
            page += 1

            if not next_cursor:
                print("\n  No more pages. Backfill complete.")
                break

            cursor = next_cursor
            time.sleep(0.3)  # Rate limiting

    finally:
        conn.close()

    print(f"\n{'=' * 60}")
    print(f"Pages fetched:    {page}")
    print(f"Total records:    {total_fetched}")
    print(f"Total inserted:   {total_inserted}")
    print(f"Skipped (dups):   {total_fetched - total_inserted}")
    print("Done.")


if __name__ == "__main__":
    main()
