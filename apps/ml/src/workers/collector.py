"""
Data collection worker — runs every 5 minutes.

Flow per tick:
1. Fetch latest 5m klines from Binance
2. Fetch current funding rate
3. Upsert into PostgreSQL
4. Log result

Error handling:
- Network errors: retried inside BinanceCollector (tenacity, 3 attempts)
- If still failing: log error, insert SystemAlert, continue
- NEVER stop the collector on a transient error
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.data.collectors.binance import BinanceCollector
from src.data.db.queries import upsert_funding_rates, upsert_klines
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

COLLECTION_INTERVAL_MINUTES = 5
# Fetch a bit more than 5 min to cover any gap from previous run
KLINE_LOOKBACK_MINUTES = 10


async def collect_tick() -> None:
    """Single collection cycle: fetch from Binance + write to DB."""
    collector = BinanceCollector()
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=KLINE_LOOKBACK_MINUTES)

    # -- Klines --------------------------------------------------------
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
        logger.info(
            "Klines: fetched %d, upserted %d",
            len(klines),
            kline_count,
        )
    except Exception:
        logger.exception("Failed to collect klines")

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

    logger.info(
        "Collection tick done — klines=%d funding=%d ts=%s",
        kline_count,
        funding_count,
        now.isoformat(),
    )


def run_worker() -> None:
    """Entry point: schedule collect_tick every 5 minutes and block."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info(
        "Starting collector worker (interval=%dm)", COLLECTION_INTERVAL_MINUTES
    )

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        collect_tick,
        trigger="interval",
        minutes=COLLECTION_INTERVAL_MINUTES,
        id="collect_tick",
        next_run_time=datetime.now(timezone.utc),  # run immediately on start
    )

    loop = asyncio.new_event_loop()

    def _shutdown(signum, frame):  # noqa: ANN001, ANN202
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
