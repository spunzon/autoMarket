#!/usr/bin/env python
"""Backfill 4h klines for BTCUSDT, ETHUSDT (spot) and BTCUSDT_PERP (futures).

Also backfills BTCUSDT 15m if fewer than 1000 rows exist.

Usage (inside ml-api container):
    python scripts/backfill_4h_klines.py
    python scripts/backfill_4h_klines.py --days 180
    python scripts/backfill_4h_klines.py --skip-15m
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

from src.data.collectors.binance import MAX_KLINES_PER_REQUEST, BinanceCollector
from src.data.db.queries import upsert_klines
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

REQUEST_DELAY_S = 0.1

INTERVAL_MINUTES = {
    "5m": 5,
    "15m": 15,
    "1h": 60,
    "4h": 240,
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


async def backfill_spot_interval(
    collector: BinanceCollector,
    interval: str,
    start: datetime,
    end: datetime,
    label: str,
) -> int:
    """Download and upsert spot klines for a single interval."""
    est_candles = _estimate_candles(int((end - start).total_seconds() / 86400), interval)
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
                f"\r  {label} {interval} {bar}  "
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
            f"\r  {label} {interval} {bar}  "
            f"page {page}/{page}  {total_upserted:>7,} candles  {'DONE':>30}",
        )
    finally:
        session.close()

    return total_upserted


async def backfill_perp_interval(
    collector: BinanceCollector,
    interval: str,
    start: datetime,
    end: datetime,
) -> int:
    """Download and upsert perp klines for a single interval."""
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


def _count_klines(symbol: str, interval: str) -> int:
    """Count existing rows in raw_klines for a given symbol+interval."""
    from sqlalchemy import text

    session = SessionLocal()
    try:
        result = session.execute(
            text("SELECT COUNT(*) FROM raw_klines WHERE symbol = :s AND interval = :i"),
            {"s": symbol, "i": interval},
        )
        return result.scalar() or 0
    finally:
        session.close()


async def run_backfill(days: int, skip_15m: bool) -> None:
    """Main backfill orchestrator for 4h klines + optional 15m."""
    end = datetime.now(UTC)
    start = end - timedelta(days=days)

    print(f"Backfill 4h klines | {days} days")
    print(f"Range: {start.strftime('%Y-%m-%d %H:%M UTC')} -> {end.strftime('%Y-%m-%d %H:%M UTC')}")
    print()

    grand_total = 0
    t0 = time.monotonic()

    # --- BTCUSDT 4h (spot) ---
    btc_collector = BinanceCollector(symbol="BTCUSDT")
    est = _estimate_candles(days, "4h")
    pages = _estimate_pages(est)
    print(f"BTCUSDT 4h: ~{est:,} candles expected ({pages} pages)")
    grand_total += await backfill_spot_interval(btc_collector, "4h", start, end, "BTC")

    # --- ETHUSDT 4h (spot) ---
    eth_collector = BinanceCollector(symbol="ETHUSDT")
    print(f"ETHUSDT 4h: ~{est:,} candles expected ({pages} pages)")
    grand_total += await backfill_spot_interval(eth_collector, "4h", start, end, "ETH")

    # --- BTCUSDT_PERP 4h (futures) ---
    print(f"BTCUSDT_PERP 4h: ~{est:,} candles expected ({pages} pages)")
    grand_total += await backfill_perp_interval(btc_collector, "4h", start, end)

    # --- BTCUSDT 15m (if missing) ---
    if not skip_15m:
        existing_15m = _count_klines("BTCUSDT", "15m")
        print(f"\nBTCUSDT 15m existing rows: {existing_15m:,}")
        if existing_15m < 1000:
            days_15m = 180
            start_15m = end - timedelta(days=days_15m)
            est_15m = _estimate_candles(days_15m, "15m")
            pages_15m = _estimate_pages(est_15m)
            print(f"BTCUSDT 15m: ~{est_15m:,} candles expected ({pages_15m} pages)")
            grand_total += await backfill_spot_interval(btc_collector, "15m", start_15m, end, "BTC")
        else:
            print(f"BTCUSDT 15m: {existing_15m:,} rows — skipping (>= 1000)")

    elapsed = time.monotonic() - t0
    print()
    print(f"Backfill complete: {grand_total:,} total candles in {elapsed:.1f}s")

    # --- Verify row counts ---
    print("\n--- Verification ---")
    for symbol in ["BTCUSDT", "ETHUSDT", "BTCUSDT_PERP"]:
        count = _count_klines(symbol, "4h")
        print(f"  {symbol} 4h: {count:,} rows")
    if not skip_15m:
        count = _count_klines("BTCUSDT", "15m")
        print(f"  BTCUSDT 15m: {count:,} rows")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill 4h klines for BTCUSDT, ETHUSDT, and BTCUSDT_PERP",
    )
    parser.add_argument("--days", type=int, default=365, help="Days to backfill (default: 365)")
    parser.add_argument("--skip-15m", action="store_true", help="Skip 15m backfill check")

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    asyncio.run(run_backfill(args.days, args.skip_15m))


if __name__ == "__main__":
    main()
