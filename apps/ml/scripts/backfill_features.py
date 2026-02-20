#!/usr/bin/env python
"""Backfill feature vectors from historical raw data.

Reads all 1h klines, computes features + target for each timestamp,
and upserts to the features table. Raw (unnormalized) features only —
normalization happens during training.

Usage (inside ml-api container):
    python scripts/backfill_features.py
    python scripts/backfill_features.py --skip-first 168
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import timedelta

import pandas as pd
from sqlalchemy import distinct, select

from src.data.db.models import RawKline
from src.data.db.queries import (
    get_funding_rates,
    get_google_trends,
    get_klines,
    get_liquidations,
    get_open_interest,
    get_polymarket_snapshots,
    upsert_feature,
)
from src.data.db.session import SessionLocal
from src.features.pipeline import FeaturePipeline
from src.features.target import compute_target

logger = logging.getLogger(__name__)

BATCH_COMMIT_SIZE = 100
LOOKBACK_DAYS = 7

MACRO_SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]

KLINE_COLS = [
    "timestamp", "open", "high", "low", "close", "volume",
    "taker_buy_volume", "taker_sell_volume", "num_trades",
]
FUNDING_COLS = ["timestamp", "funding_rate"]
POLY_COLS = ["timestamp", "yes_price", "no_price", "volume", "spread"]
OI_COLS = ["timestamp", "open_interest", "sum_open_interest_value"]
LIQ_COLS = ["timestamp", "side", "qty", "price", "notional"]
TRENDS_COLS = ["timestamp", "interest"]


def _rows_to_df(rows: list, columns: list[str]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=columns)
    data = [{col: getattr(row, col) for col in columns} for row in rows]
    return pd.DataFrame(data)


def _progress_bar(current: int, total: int, width: int = 40) -> str:
    pct = min(1.0, current / max(total, 1))
    filled = int(width * pct)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct:6.1%}"


def run_backfill(skip_first: int = 168) -> None:
    """Backfill features from all historical 1h kline timestamps."""
    session = SessionLocal()
    pipe = FeaturePipeline()

    try:
        # Get all distinct 1h kline timestamps, ordered ASC
        stmt = (
            select(distinct(RawKline.timestamp))
            .where(RawKline.interval == "1h", RawKline.symbol == "BTCUSDT")
            .order_by(RawKline.timestamp.asc())
        )
        all_timestamps = [row[0] for row in session.execute(stmt).all()]

        total = len(all_timestamps)
        print(
            f"Found {total} hourly timestamps. Skipping first {skip_first} (insufficient history)."
        )

        if total <= skip_first:
            print("Not enough data to backfill. Need more historical klines.")
            return

        timestamps_to_process = all_timestamps[skip_first:]
        process_count = len(timestamps_to_process)
        print(f"Processing {process_count} timestamps...")

        # Load all 1h klines once for target computation
        all_klines_1h_rows = get_klines(session, symbol="BTCUSDT", interval="1h")
        all_klines_1h_df = _rows_to_df(all_klines_1h_rows, KLINE_COLS)

        t0 = time.monotonic()
        computed = 0
        batch_count = 0

        for i, ts in enumerate(timestamps_to_process):
            since = ts - timedelta(days=LOOKBACK_DAYS)

            # IMPORTANT: use data strictly BEFORE ts to prevent look-ahead bias.
            # Features for hour T must only use data available before T starts.
            feature_cutoff = ts - timedelta(hours=1)

            klines_1h = _rows_to_df(
                get_klines(session, "BTCUSDT", "1h", since=since, until=feature_cutoff),
                KLINE_COLS,
            )
            klines_5m = _rows_to_df(
                get_klines(session, "BTCUSDT", "5m", since=since, until=feature_cutoff),
                KLINE_COLS,
            )
            funding = _rows_to_df(get_funding_rates(session, since=since), FUNDING_COLS)

            poly_rows = get_polymarket_snapshots(session, since=since)
            poly_df = _rows_to_df(poly_rows, POLY_COLS) if poly_rows else None

            # ETH klines
            eth_rows = get_klines(session, "ETHUSDT", "1h", since=since, until=feature_cutoff)
            eth_klines_1h = _rows_to_df(eth_rows, KLINE_COLS) if eth_rows else None

            # Macro klines (ES=F, GC=F, DX-Y.NYB)
            macro_klines: dict[str, pd.DataFrame] = {}
            for sym in MACRO_SYMBOLS:
                rows = get_klines(session, sym, "1h", since=since, until=feature_cutoff)
                df = _rows_to_df(rows, KLINE_COLS)
                if not df.empty:
                    macro_klines[sym] = df

            # Google Trends (daily, forward-fill to hourly handled in feature fn)
            trends_rows = get_google_trends(session, since=since)
            google_trends = _rows_to_df(trends_rows, TRENDS_COLS) if trends_rows else None

            # Open Interest
            oi_rows = get_open_interest(session, since=since)
            open_interest = _rows_to_df(oi_rows, OI_COLS) if oi_rows else None

            # Liquidations
            liq_rows = get_liquidations(session, since=since)
            liquidations = _rows_to_df(liq_rows, LIQ_COLS) if liq_rows else None

            features = pipe.compute_features_for_hour(
                timestamp=ts,
                klines_1h=klines_1h,
                klines_5m=klines_5m,
                funding_rates=funding,
                polymarket_data=poly_df,
                eth_klines_1h=eth_klines_1h,
                macro_klines=macro_klines if macro_klines else None,
                google_trends=google_trends,
                open_interest=open_interest,
                liquidations=liquidations,
            )

            # Compute target: find index in all_klines_1h_df
            ts_match = all_klines_1h_df["timestamp"] == ts
            if ts_match.any():
                idx = ts_match.values.argmax()
                target = compute_target(all_klines_1h_df, idx)
            else:
                target = None

            upsert_feature(session, timestamp=ts, features_json=features, target=target)
            computed += 1
            batch_count += 1

            if batch_count >= BATCH_COMMIT_SIZE:
                batch_count = 0

            if (i + 1) % 50 == 0 or i == process_count - 1:
                bar = _progress_bar(i + 1, process_count)
                elapsed = time.monotonic() - t0
                rate = (i + 1) / max(elapsed, 0.01)
                print(
                    f"\r  {bar}  {computed}/{process_count}  "
                    f"{rate:.1f} rows/s  elapsed={elapsed:.0f}s",
                    end="",
                    flush=True,
                )

        elapsed = time.monotonic() - t0
        print(f"\n\nBackfill complete: {computed} feature rows in {elapsed:.1f}s")

    finally:
        session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill feature vectors from historical data")
    parser.add_argument(
        "--skip-first",
        type=int,
        default=168,
        help="Skip first N timestamps (insufficient lookback history, default: 168 = 7 days)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    run_backfill(skip_first=args.skip_first)


if __name__ == "__main__":
    main()
