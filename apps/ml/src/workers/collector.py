"""
Data collection worker — runs every 5 minutes.

Flow per tick:
1. Fetch latest 5m klines from Binance
2. Fetch latest 1h klines from Binance
3. Fetch current funding rate from Binance
4. Fetch active BTC hourly contracts from Polymarket
5. Upsert all into PostgreSQL
6. Compute and upsert features for current hour
7. Log result

Error handling:
- Network errors: retried inside collectors (tenacity, 3 attempts)
- If still failing: log error, continue
- NEVER stop the collector on a transient error
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta

import pandas as pd
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.data.collectors.binance import BinanceCollector
from src.data.collectors.polymarket import PolymarketCollector
from src.data.db.queries import (
    get_funding_rates,
    get_klines,
    get_polymarket_snapshots,
    upsert_feature,
    upsert_funding_rates,
    upsert_klines,
    upsert_polymarket,
)
from src.data.db.session import SessionLocal
from src.features.pipeline import FeaturePipeline

logger = logging.getLogger(__name__)

COLLECTION_INTERVAL_MINUTES = 5
# Fetch a bit more than 5 min to cover any gap from previous run
KLINE_LOOKBACK_MINUTES = 10
# 7-day lookback for feature computation
FEATURE_LOOKBACK_DAYS = 7


def _rows_to_df(rows: list, columns: list[str]) -> pd.DataFrame:
    """Convert SQLAlchemy model instances to a DataFrame."""
    if not rows:
        return pd.DataFrame(columns=columns)
    data = [{col: getattr(row, col) for col in columns} for row in rows]
    return pd.DataFrame(data)


_KLINE_COLS = [
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "taker_buy_volume",
    "taker_sell_volume",
    "num_trades",
]
_FUNDING_COLS = ["timestamp", "funding_rate"]
_POLY_COLS = ["timestamp", "yes_price", "no_price", "volume", "spread"]


async def _compute_and_upsert_features(now: datetime) -> None:
    """Query lookback data, compute features, upsert to DB."""
    since = now - timedelta(days=FEATURE_LOOKBACK_DAYS)
    session = SessionLocal()
    try:
        klines_1h = _rows_to_df(get_klines(session, interval="1h", since=since), _KLINE_COLS)
        klines_5m = _rows_to_df(get_klines(session, interval="5m", since=since), _KLINE_COLS)
        funding = _rows_to_df(get_funding_rates(session, since=since), _FUNDING_COLS)
        poly_rows = get_polymarket_snapshots(session, since=since)
        poly_df = _rows_to_df(poly_rows, _POLY_COLS) if poly_rows else None

        pipe = FeaturePipeline()
        features = pipe.compute_features_for_hour(
            timestamp=now,
            klines_1h=klines_1h,
            klines_5m=klines_5m,
            funding_rates=funding,
            polymarket_data=poly_df,
        )

        upsert_feature(session, timestamp=now, features_json=features, target=None)
        logger.info("Features computed and upserted for %s", now.isoformat())
    finally:
        session.close()


async def collect_tick() -> None:
    """Single collection cycle: fetch from Binance + write to DB."""
    collector = BinanceCollector()
    now = datetime.now(UTC)
    start = now - timedelta(minutes=KLINE_LOOKBACK_MINUTES)

    # -- 5m Klines -----------------------------------------------------
    kline_count = 0
    try:
        klines = await collector.fetch_klines(
            interval="5m",
            start_time=start,
            end_time=now,
        )
        if klines:
            session = SessionLocal()
            try:
                kline_count = upsert_klines(session, klines)
            finally:
                session.close()
        logger.info("Klines 5m: fetched %d, upserted %d", len(klines), kline_count)
    except Exception:
        logger.exception("Failed to collect 5m klines")

    # -- 1h Klines -----------------------------------------------------
    kline_1h_count = 0
    try:
        klines_1h = await collector.fetch_klines(
            interval="1h",
            start_time=now - timedelta(hours=2),
            end_time=now,
        )
        if klines_1h:
            session = SessionLocal()
            try:
                kline_1h_count = upsert_klines(session, klines_1h)
            finally:
                session.close()
        logger.info("Klines 1h: fetched %d, upserted %d", len(klines_1h), kline_1h_count)
    except Exception:
        logger.exception("Failed to collect 1h klines")

    # -- Funding rate --------------------------------------------------
    funding_count = 0
    try:
        funding = await collector.fetch_funding_rate()
        if funding:
            session = SessionLocal()
            try:
                funding_count = upsert_funding_rates(session, [funding])
            finally:
                session.close()
        logger.info("Funding: upserted %d", funding_count)
    except Exception:
        logger.exception("Failed to collect funding rate")

    # -- Polymarket -----------------------------------------------------
    polymarket_count = 0
    try:
        poly_collector = PolymarketCollector()
        poly_data = await poly_collector.fetch_active_btc_markets()
        if poly_data:
            session = SessionLocal()
            try:
                polymarket_count = upsert_polymarket(session, poly_data)
            finally:
                session.close()
        logger.info("Polymarket: upserted %d snapshots", polymarket_count)
    except Exception:
        logger.exception("Failed to collect Polymarket data")

    # -- Feature computation -------------------------------------------
    try:
        await _compute_and_upsert_features(now)
    except Exception:
        logger.exception("Failed to compute features (non-fatal)")

    logger.info(
        "Collection tick done — 5m=%d 1h=%d funding=%d polymarket=%d ts=%s",
        kline_count,
        kline_1h_count,
        funding_count,
        polymarket_count,
        now.isoformat(),
    )


def run_worker() -> None:
    """Entry point: schedule collect_tick every 5 minutes and block."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Starting collector worker (interval=%dm)", COLLECTION_INTERVAL_MINUTES)

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        collect_tick,
        trigger="interval",
        minutes=COLLECTION_INTERVAL_MINUTES,
        id="collect_tick",
        next_run_time=datetime.now(UTC),  # run immediately on start
    )

    loop = asyncio.new_event_loop()

    def _shutdown(signum, frame):
        logger.info("Received signal %s, shutting down", signum)
        scheduler.shutdown(wait=False)
        loop.stop()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    scheduler.start()

    try:
        loop.run_forever()
    finally:
        loop.close()
        logger.info("Collector worker stopped")


if __name__ == "__main__":
    run_worker()
