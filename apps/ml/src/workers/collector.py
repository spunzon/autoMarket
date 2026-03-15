"""Data collection worker — fetches raw data every 5 min, upserts to DB.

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
from src.workers.collector_new_data import collect_new_data
from src.workers.live_trading_tick import run_tick as _live_trading_tick_sync
from src.workers.paper_trading_tick import paper_trading_tick
from src.workers.premarket_1h_paper_trading_tick import premarket_1h_paper_trading_tick
from src.workers.premarket_paper_trading_tick import premarket_paper_trading_tick
from src.workers.realistic_paper_trading_tick import run_tick as _realistic_pt_sync
from src.workers.smart_money_5m_tick import smart_money_5m_tick
from src.workers.smart_money_tick import smart_money_tick


async def live_trading_tick() -> None:
    """Async wrapper for sync live trading tick."""
    await asyncio.get_event_loop().run_in_executor(None, _live_trading_tick_sync)


async def realistic_paper_trading_tick() -> None:
    """Async wrapper for sync realistic paper trading tick."""
    await asyncio.get_event_loop().run_in_executor(None, _realistic_pt_sync)


logger = logging.getLogger(__name__)

COLLECTION_INTERVAL_MINUTES = 5
KLINE_LOOKBACK_MINUTES = 10

# Rate-limit guards: track last fetch time for slow-polling sources
_last_fetch: dict[str, datetime | None] = {
    "macro": None,
    "trends": None,
    "ls": None,
    "touch": None,
}
_FETCH_INTERVALS_MIN = {"macro": 55, "trends": 330, "ls": 55, "touch": 360}
MACRO_SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]
_MACRO_SOURCE_MAP = {"ES=F": "macro_es", "GC=F": "macro_gc", "DX-Y.NYB": "macro_dxy"}


def _should_fetch(source: str, now: datetime) -> bool:
    last = _last_fetch[source]
    if last is None:
        return True
    return (now - last).total_seconds() >= _FETCH_INTERVALS_MIN[source] * 60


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
    btc_collector = BinanceCollector(symbol="BTCUSDT")
    eth_collector = BinanceCollector(symbol="ETHUSDT")
    now = datetime.now(UTC)
    start = now - timedelta(minutes=KLINE_LOOKBACK_MINUTES)

    # -- Klines (BTC + ETH, 5m + 1h + 4h) --------------------------------
    kline_jobs = [
        (btc_collector, "5m", start, "BTC klines 5m", "btc_klines_5m"),
        (btc_collector, "1h", now - timedelta(hours=2), "BTC klines 1h", "btc_klines_1h"),
        (btc_collector, "4h", now - timedelta(hours=8), "BTC klines 4h", "btc_klines_4h"),
        (eth_collector, "5m", start, "ETH klines 5m", None),
        (eth_collector, "1h", now - timedelta(hours=2), "ETH klines 1h", "eth_klines_1h"),
        (eth_collector, "4h", now - timedelta(hours=8), "ETH klines 4h", "eth_klines_4h"),
    ]
    for coll, interval, start_ts, label, health_src in kline_jobs:
        try:
            klines = await coll.fetch_klines(interval=interval, start_time=start_ts, end_time=now)
            if klines:
                session = SessionLocal()
                try:
                    upsert_klines(session, klines)
                finally:
                    session.close()
            logger.info("%s: %d candles", label, len(klines))
            if health_src:
                _report_tick(health_src, len(klines), now)
        except Exception:
            logger.exception("Failed to collect %s", label)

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

    # -- EXP-018: perp klines, orderbook, liquidations, deribit --------
    await collect_new_data(btc_collector, now, start, _report_tick)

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
    if _should_fetch("macro", now):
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
            _last_fetch["macro"] = now
        except Exception:
            logger.exception("Failed to collect macro klines")

    # -- Google Trends (every ~6h) -------------------------------------
    if _should_fetch("trends", now):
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
            _last_fetch["trends"] = now
        except Exception:
            logger.exception("Failed to collect Google Trends")

    # -- Long/Short Ratio (every ~1h) ----------------------------------
    if _should_fetch("ls", now):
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
            _last_fetch["ls"] = now
        except Exception:
            logger.exception("Failed to collect Long/Short ratio")

    # -- Touch Markets series 10016 (every ~6h) -----------------------
    if _should_fetch("touch", now):
        try:
            from src.workers.touch_market_tick import collect_touch_markets

            await collect_touch_markets(now, report_tick=_report_tick)
            _last_fetch["touch"] = now
        except Exception:
            logger.exception("Failed to collect touch markets")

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
        now = datetime.now(UTC)
        jobs = [
            (collect_tick, COLLECTION_INTERVAL_MINUTES, "collect_tick", now),
            (smart_money_tick, 1, "smart_money_tick", now),
            (smart_money_5m_tick, 1, "smart_money_5m_tick", now),
            (paper_trading_tick, 1, "paper_trading_tick", now + timedelta(seconds=30)),
            (premarket_paper_trading_tick, 1, "premarket_5m_tick", now + timedelta(seconds=15)),
            (premarket_1h_paper_trading_tick, 1, "pre_1h_tick", now + timedelta(seconds=20)),
            (realistic_paper_trading_tick, 1, "realistic_pt_tick", now + timedelta(seconds=45)),
            (live_trading_tick, 1, "live_trading_tick", now + timedelta(seconds=55)),
        ]
        for func, mins, jid, nrt in jobs:
            scheduler.add_job(func, trigger="interval", minutes=mins, id=jid, next_run_time=nrt)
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
