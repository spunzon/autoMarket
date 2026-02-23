"""Data collection worker — fetches raw data every 5 min, upserts to DB.

Feature computation is handled by the data-worker service (daily batch).
Each data source is independent: one failure never stops others.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.data.collectors.binance import BinanceCollector
from src.data.collectors.google_trends import GoogleTrendsCollector
from src.data.collectors.long_short import LongShortCollector
from src.data.collectors.polymarket import PolymarketCollector
from src.workers.smart_money_tick import smart_money_tick
from src.data.collectors.yahoo import YahooCollector
from src.data.db.health_queries import upsert_data_health
from src.data.db.queries import (
    upsert_funding_rates,
    upsert_google_trends,
    upsert_klines,
    upsert_long_short,
    upsert_open_interest,
    upsert_polymarket,
)
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

COLLECTION_INTERVAL_MINUTES = 5
KLINE_LOOKBACK_MINUTES = 10

# Rate-limit guards: track last fetch time for slow-polling sources
_last_macro_fetch: datetime | None = None
_last_trends_fetch: datetime | None = None
_last_ls_fetch: datetime | None = None

MACRO_FETCH_INTERVAL_MINUTES = 55   # ~1 hour
TRENDS_FETCH_INTERVAL_MINUTES = 330  # ~6 hours
LS_FETCH_INTERVAL_MINUTES = 55       # ~1 hour (L/S data updates hourly)

MACRO_SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]
_MACRO_SOURCE_MAP = {"ES=F": "macro_es", "GC=F": "macro_gc", "DX-Y.NYB": "macro_dxy"}


def _should_fetch_macro(now: datetime) -> bool:
    global _last_macro_fetch
    if _last_macro_fetch is None:
        return True
    return (now - _last_macro_fetch).total_seconds() >= MACRO_FETCH_INTERVAL_MINUTES * 60


def _should_fetch_trends(now: datetime) -> bool:
    global _last_trends_fetch
    if _last_trends_fetch is None:
        return True
    return (now - _last_trends_fetch).total_seconds() >= TRENDS_FETCH_INTERVAL_MINUTES * 60


def _should_fetch_ls(now: datetime) -> bool:
    global _last_ls_fetch
    if _last_ls_fetch is None:
        return True
    return (now - _last_ls_fetch).total_seconds() >= LS_FETCH_INTERVAL_MINUTES * 60


def _report_tick(source_name: str, count: int, now: datetime) -> None:
    """Best-effort health tick: update last_success_at if count > 0."""
    if count <= 0:
        return
    try:
        session = SessionLocal()
        try:
            upsert_data_health(
                session,
                source=source_name,
                status="healthy",
                last_success_at=now,
                last_check_at=now,
                total_records=0,
                gap_count=0,
                gap_hours=[],
                details={"last_tick_records": count},
            )
        finally:
            session.close()
    except Exception:
        logger.debug("Health tick failed for %s (non-fatal)", source_name)


async def collect_tick() -> None:
    """Single collection cycle: fetch from all sources and write to DB."""
    global _last_macro_fetch, _last_trends_fetch

    btc_collector = BinanceCollector(symbol="BTCUSDT")
    eth_collector = BinanceCollector(symbol="ETHUSDT")
    now = datetime.now(UTC)
    start = now - timedelta(minutes=KLINE_LOOKBACK_MINUTES)

    # -- BTC 5m Klines -------------------------------------------------
    try:
        klines = await btc_collector.fetch_klines(
            interval="5m", start_time=start, end_time=now
        )
        if klines:
            session = SessionLocal()
            try:
                upsert_klines(session, klines)
            finally:
                session.close()
        logger.info("BTC klines 5m: %d candles", len(klines))
        _report_tick("btc_klines_5m", len(klines), now)
    except Exception:
        logger.exception("Failed to collect BTC 5m klines")

    # -- BTC 1h Klines -------------------------------------------------
    try:
        klines_1h = await btc_collector.fetch_klines(
            interval="1h", start_time=now - timedelta(hours=2), end_time=now
        )
        if klines_1h:
            session = SessionLocal()
            try:
                upsert_klines(session, klines_1h)
            finally:
                session.close()
        logger.info("BTC klines 1h: %d candles", len(klines_1h))
        _report_tick("btc_klines_1h", len(klines_1h), now)
    except Exception:
        logger.exception("Failed to collect BTC 1h klines")

    # -- ETH 5m Klines -------------------------------------------------
    try:
        eth_5m = await eth_collector.fetch_klines(
            interval="5m", start_time=start, end_time=now
        )
        if eth_5m:
            session = SessionLocal()
            try:
                upsert_klines(session, eth_5m)
            finally:
                session.close()
        logger.info("ETH klines 5m: %d candles", len(eth_5m))
    except Exception:
        logger.exception("Failed to collect ETH 5m klines")

    # -- ETH 1h Klines -------------------------------------------------
    try:
        eth_1h = await eth_collector.fetch_klines(
            interval="1h", start_time=now - timedelta(hours=2), end_time=now
        )
        if eth_1h:
            session = SessionLocal()
            try:
                upsert_klines(session, eth_1h)
            finally:
                session.close()
        logger.info("ETH klines 1h: %d candles", len(eth_1h))
        _report_tick("eth_klines_1h", len(eth_1h), now)
    except Exception:
        logger.exception("Failed to collect ETH 1h klines")

    # -- Funding rate --------------------------------------------------
    try:
        funding = await btc_collector.fetch_funding_rate()
        if funding:
            session = SessionLocal()
            try:
                upsert_funding_rates(session, [funding])
            finally:
                session.close()
            _report_tick("funding", 1, now)
        logger.info("Funding rate: upserted")
    except Exception:
        logger.exception("Failed to collect funding rate")

    # -- Open Interest -------------------------------------------------
    try:
        oi = await btc_collector.fetch_open_interest()
        if oi:
            session = SessionLocal()
            try:
                upsert_open_interest(session, [oi])
            finally:
                session.close()
            _report_tick("open_interest", 1, now)
        logger.info("Open interest: upserted")
    except Exception:
        logger.exception("Failed to collect open interest")

    # -- Liquidations --------------------------------------------------
    # NOTE: /fapi/v1/allForceOrders was retired by Binance ("endpoint out of
    # maintenance"). Liquidations are not collected via REST; a WebSocket
    # stream would be required for real-time data. Skipping for now.

    # -- Polymarket ----------------------------------------------------
    try:
        poly_collector = PolymarketCollector()
        poly_data = await poly_collector.fetch_active_btc_markets()
        if poly_data:
            session = SessionLocal()
            try:
                upsert_polymarket(session, poly_data)
            finally:
                session.close()
            _report_tick("polymarket", len(poly_data), now)
        logger.info("Polymarket: %d snapshots", len(poly_data))
    except Exception:
        logger.exception("Failed to collect Polymarket data")

    # -- Macro klines (Yahoo Finance, every ~1h) -----------------------
    if _should_fetch_macro(now):
        try:
            yahoo = YahooCollector(symbols=MACRO_SYMBOLS)
            bulk = await yahoo.fetch_hourly_klines_bulk(period="2d")
            session = SessionLocal()
            try:
                for sym, macro_klines in bulk.items():
                    if macro_klines:
                        upsert_klines(session, macro_klines)
                        _report_tick(_MACRO_SOURCE_MAP.get(sym, sym), len(macro_klines), now)
                    logger.info("Macro %s: %d candles", sym, len(macro_klines))
            finally:
                session.close()
            _last_macro_fetch = now
        except Exception:
            logger.exception("Failed to collect macro klines")

    # -- Google Trends (every ~6h) -------------------------------------
    if _should_fetch_trends(now):
        try:
            trends_collector = GoogleTrendsCollector()
            trends = await trends_collector.fetch_interest(days=7)
            if trends:
                session = SessionLocal()
                try:
                    upsert_google_trends(session, trends)
                finally:
                    session.close()
                _report_tick("google_trends", len(trends), now)
            logger.info("Google Trends: %d daily records", len(trends))
            _last_trends_fetch = now
        except Exception:
            logger.exception("Failed to collect Google Trends")

    # -- Long/Short Ratio (every ~1h) ----------------------------------
    if _should_fetch_ls(now):
        try:
            ls_collector = LongShortCollector()
            ls_data = await ls_collector.fetch_all(limit=2)
            if ls_data:
                session = SessionLocal()
                try:
                    upserted = upsert_long_short(session, ls_data)
                finally:
                    session.close()
                _report_tick("long_short", upserted, now)
            logger.info(
                "Long/Short ratio: %d records fetched (%d sources)",
                len(ls_data),
                len({d.source for d in ls_data}),
            )
            _last_ls_fetch = now
        except Exception:
            logger.exception("Failed to collect Long/Short ratio")

    logger.info("Collection tick done — ts=%s", now.isoformat())


def run_worker() -> None:
    """Entry point: schedule collect_tick every 5 minutes and block."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Starting collector worker (interval=%dm)", COLLECTION_INTERVAL_MINUTES)

    async def _main() -> None:
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            collect_tick,
            trigger="interval",
            minutes=COLLECTION_INTERVAL_MINUTES,
            id="collect_tick",
            next_run_time=datetime.now(UTC),
        )
        scheduler.add_job(
            smart_money_tick,
            trigger="interval",
            minutes=1,
            id="smart_money_tick",
            next_run_time=datetime.now(UTC),
        )

        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()

        def _shutdown() -> None:
            logger.info("Shutdown signal received")
            stop_event.set()

        loop.add_signal_handler(signal.SIGINT, _shutdown)
        loop.add_signal_handler(signal.SIGTERM, _shutdown)

        scheduler.start()
        try:
            await stop_event.wait()
        finally:
            try:
                if scheduler.running:
                    scheduler.shutdown(wait=False)
            except Exception:
                pass
            logger.info("Collector worker stopped")

    asyncio.run(_main())


if __name__ == "__main__":
    run_worker()
