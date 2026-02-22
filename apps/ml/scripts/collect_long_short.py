#!/usr/bin/env python
"""Collect Long/Short Ratio — incremental update (run hourly via cron).

Fetches the latest L/S data from Binance (3 endpoints) and Bybit (1 endpoint),
inserting only records newer than what we already have in the DB.

Designed to be run every hour. Safe to re-run (ON CONFLICT DO NOTHING).

Usage: docker compose exec ml-api python scripts/collect_long_short.py
Cron:  0 * * * * docker compose -f /path/to/docker-compose.yml exec -T ml-api python scripts/collect_long_short.py
"""

from __future__ import annotations

import time
from datetime import UTC, datetime

import httpx
import psycopg

SYMBOL = "BTCUSDT"
PERIOD = "1h"
FETCH_LAST_N = 5  # Fetch last 5 records per source (catch any missed hours)

DB_DSN = "postgresql://user:pass@db:5432/predictor"

INSERT_SQL = """
INSERT INTO raw_long_short (timestamp, symbol, source, long_ratio, short_ratio, ls_ratio)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (timestamp, symbol, source) DO NOTHING
"""

BINANCE_ENDPOINTS = [
    ("global", "https://fapi.binance.com/futures/data/globalLongShortAccountRatio"),
    ("top_account", "https://fapi.binance.com/futures/data/topLongShortAccountRatio"),
    ("top_position", "https://fapi.binance.com/futures/data/topLongShortPositionRatio"),
]

BYBIT_URL = "https://api.bybit.com/v5/market/account-ratio"


def get_last_timestamp(conn: psycopg.Connection, source: str) -> datetime | None:
    """Get the most recent timestamp we have for this source."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT MAX(timestamp) FROM raw_long_short WHERE symbol = %s AND source = %s",
            (SYMBOL, source),
        )
        row = cur.fetchone()
        return row[0] if row and row[0] else None


def collect_binance(conn: psycopg.Connection) -> int:
    """Fetch latest Binance L/S data for all 3 endpoints."""
    total = 0
    with httpx.Client(timeout=15) as client:
        for source_name, url in BINANCE_ENDPOINTS:
            last_ts = get_last_timestamp(conn, source_name)
            if last_ts:
                print(f"  [{source_name}] last: {last_ts.strftime('%Y-%m-%d %H:%M')}")

            params = {"symbol": SYMBOL, "period": PERIOD, "limit": FETCH_LAST_N}
            try:
                resp = client.get(url, params=params)
                resp.raise_for_status()
                records = resp.json()
            except Exception as e:
                print(f"  [{source_name}] ERROR: {e}")
                continue

            inserted = 0
            with conn.cursor() as cur:
                for rec in records:
                    ts_ms = int(rec.get("timestamp", 0))
                    ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
                    long_r = float(rec.get("longAccount", rec.get("longPosition", 0)))
                    short_r = float(rec.get("shortAccount", rec.get("shortPosition", 0)))
                    ls_r = float(rec.get("longShortRatio", 0))
                    cur.execute(INSERT_SQL, (ts, SYMBOL, source_name, long_r, short_r, ls_r))
                    inserted += cur.rowcount
                conn.commit()

            print(f"  [{source_name}] +{inserted} new records")
            total += inserted
            time.sleep(0.2)

    return total


def collect_bybit(conn: psycopg.Connection) -> int:
    """Fetch latest Bybit L/S data."""
    last_ts = get_last_timestamp(conn, "bybit_account")
    if last_ts:
        print(f"  [bybit_account] last: {last_ts.strftime('%Y-%m-%d %H:%M')}")

    params = {
        "category": "linear",
        "symbol": SYMBOL,
        "period": PERIOD,
        "limit": FETCH_LAST_N,
    }
    with httpx.Client(timeout=15) as client:
        try:
            resp = client.get(BYBIT_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  [bybit_account] ERROR: {e}")
            return 0

    if data.get("retCode") != 0:
        print(f"  [bybit_account] API error: {data}")
        return 0

    records = data.get("result", {}).get("list", [])

    inserted = 0
    with conn.cursor() as cur:
        for rec in records:
            ts_ms = int(rec["timestamp"])
            ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
            long_r = float(rec["buyRatio"])
            short_r = float(rec["sellRatio"])
            ls_r = long_r / short_r if short_r > 0 else 1.0
            cur.execute(INSERT_SQL, (ts, SYMBOL, "bybit_account", long_r, short_r, ls_r))
            inserted += cur.rowcount
        conn.commit()

    print(f"  [bybit_account] +{inserted} new records")
    return inserted


def main() -> None:
    now = datetime.now(tz=UTC)
    print(f"[{now.strftime('%Y-%m-%d %H:%M UTC')}] Collecting L/S ratio data...")

    conn = psycopg.connect(DB_DSN)
    total = 0
    try:
        print("\nBinance:")
        total += collect_binance(conn)
        print("\nBybit:")
        total += collect_bybit(conn)
    finally:
        conn.close()

    print(f"\nTotal new records: {total}")
    print("Done.")


if __name__ == "__main__":
    main()
