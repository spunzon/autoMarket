"""
Data collection worker — runs every 5 minutes.

Flow per tick:
1. Fetch latest 5m klines from Binance (BTC + ETH)
2. Fetch latest 1h klines from Binance (BTC + ETH)
3. Fetch current funding rate from Binance
4. Fetch current open interest from Binance
5. Fetch recent liquidations from Binance
6. Fetch active BTC hourly contracts from Polymarket
7. Fetch macro hourly klines from Yahoo Finance (ES=F, GC=F, DX-Y.NYB) — every ~1h
8. Fetch Google Trends interest — every ~6h
9. Upsert all into PostgreSQL
10. Compute and upsert features for current hour
11. Log result

Error handling:
- Network errors: retried inside collectors (tenacity, 3 attempts)
- If still failing: log error, continue
- NEVER stop the collector on a transient error
- Each data source is independent: one failure never stops others
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta

import pandas as pd
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.data.collectors.binance import BinanceCollector
from src.data.collectors.google_trends import GoogleTrendsCollector
from src.data.collectors.polymarket import PolymarketCollector
from src.data.collectors.yahoo import YahooCollector
from src.data.db.queries import (
    get_funding_rates,
    get_google_trends,
    get_klines,
    get_liquidations,
    get_open_interest,
    get_polymarket_snapshots,
    insert_liquidations,
    upsert_feature,
    upsert_funding_rates,
    upsert_google_trends,
    upsert_klines,
    upsert_open_interest,
    upsert_polymarket,
)
from src.data.db.session import SessionLocal
from src.features.pipeline import FeaturePipeline

logger = logging.getLogger(__name__)

COLLECTION_INTERVAL_MINUTES = 5
KLINE_LOOKBACK_MINUTES = 10
FEATURE_LOOKBACK_DAYS = 7

# Rate-limit guards: track last fetch time for slow-polling sources
_last_macro_fetch: datetime | None = None
_last_trends_fetch: datetime | None = None

MACRO_FETCH_INTERVAL_MINUTES = 55   # ~1 hour
TRENDS_FETCH_INTERVAL_MINUTES = 330  # ~6 hours

MACRO_SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]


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


def _rows_to_df(rows: list, columns: list[str]) -> pd.DataFrame:
    """Convert SQLAlchemy model instances to a DataFrame."""
    if not rows:
        return pd.DataFrame(columns=columns)
    data = [{col: getattr(row, col) for col in columns} for row in rows]
    return pd.DataFrame(data)


_KLINE_COLS = [
    "timestamp", "open", "high", "low", "close", "volume",
    "taker_buy_volume", "taker_sell_volume", "num_trades",
]
_FUNDING_COLS = ["timestamp", "funding_rate"]
_POLY_COLS = ["timestamp", "yes_price", "no_price", "volume", "spread"]
_OI_COLS = ["timestamp", "open_interest", "sum_open_interest_value"]
_LIQ_COLS = ["timestamp", "side", "qty", "price", "notional"]
_TRENDS_COLS = ["timestamp", "interest"]


async def _compute_and_upsert_features(now: datetime) -> None:
    """Query lookback data from all sources, compute features, upsert to DB."""
    since = now - timedelta(days=FEATURE_LOOKBACK_DAYS)
    session = SessionLocal()
    try:
        klines_1h = _rows_to_df(
            get_klines(session, symbol="BTCUSDT", interval="1h", since=since), _KLINE_COLS
        )
        klines_5m = _rows_to_df(
            get_klines(session, symbol="BTCUSDT", interval="5m", since=since), _KLINE_COLS
        )
        funding = _rows_to_df(get_funding_rates(session, since=since), _FUNDING_COLS)

        poly_rows = get_polymarket_snapshots(session, since=since)
        poly_df = _rows_to_df(poly_rows, _POLY_COLS) if poly_rows else None

        eth_klines_1h = _rows_to_df(
            get_klines(session, symbol="ETHUSDT", interval="1h", since=since), _KLINE_COLS
        )

        macro_klines: dict[str, pd.DataFrame] = {}
        for sym in MACRO_SYMBOLS:
            rows = get_klines(session, symbol=sym, interval="1h", since=since)
            macro_klines[sym] = _rows_to_df(rows, _KLINE_COLS)

        trends_rows = get_google_trends(session, since=since)
        google_trends = _rows_to_df(trends_rows, _TRENDS_COLS) if trends_rows else None

        oi_rows = get_open_interest(session, since=since)
        open_interest = _rows_to_df(oi_rows, _OI_COLS) if oi_rows else None

        liq_rows = get_liquidations(session, since=since)
        liquidations = _rows_to_df(liq_rows, _LIQ_COLS) if liq_rows else None

        pipe = FeaturePipeline()
        features = pipe.compute_features_for_hour(
            timestamp=now,
            klines_1h=klines_1h,
            klines_5m=klines_5m,
            funding_rates=funding,
            polymarket_data=poly_df,
            eth_klines_1h=eth_klines_1h if not eth_klines_1h.empty else None,
            macro_klines={k: v for k, v in macro_klines.items() if not v.empty},
            google_trends=google_trends,
            open_interest=open_interest,
            liquidations=liquidations,
        )

        upsert_feature(session, timestamp=now, features_json=features, target=None)
        logger.info("Features computed and upserted for %s", now.isoformat())
    finally:
        session.close()


async def collect_tick() -> None:
    """Single collection cycle: fetch from all sources and write to DB."""
    global _last_macro_fetch, _last_trends_fetch

    btc_collector = BinanceCollector(symbol="BTCUSDT")
    eth_collector = BinanceCollector(symbol="ETHUSDT")
    now = datetime.now(UTC)
    start = now - timedelta(minutes=KLINE_LOOKBACK_MINUTES)

    # -- BTC 5m Klines -------------------------------------------------
    try:
        klines = await btc_collector.fetch_klines(interval="5m", start_time=start, end_time=now)
        if klines:
            session = SessionLocal()
            try:
                upsert_klines(session, klines)
            finally:
                session.close()
        logger.info("BTC klines 5m: %d candles", len(klines))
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
    except Exception:
        logger.exception("Failed to collect BTC 1h klines")

    # -- ETH 5m Klines -------------------------------------------------
    try:
        eth_5m = await eth_collector.fetch_klines(interval="5m", start_time=start, end_time=now)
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
        logger.info("Open interest: upserted")
    except Exception:
        logger.exception("Failed to collect open interest")

    # -- Liquidations --------------------------------------------------
    try:
        liqs = await btc_collector.fetch_recent_liquidations(limit=100)
        if liqs:
            session = SessionLocal()
            try:
                insert_liquidations(session, liqs)
            finally:
                session.close()
        logger.info("Liquidations: %d events", len(liqs))
    except Exception:
        logger.exception("Failed to collect liquidations")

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
                for sym, klines in bulk.items():
                    if klines:
                        upsert_klines(session, klines)
                        logger.info("Macro %s: %d candles", sym, len(klines))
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
            logger.info("Google Trends: %d daily records", len(trends))
            _last_trends_fetch = now
        except Exception:
            logger.exception("Failed to collect Google Trends")

    # -- Feature computation -------------------------------------------
    try:
        await _compute_and_upsert_features(now)
    except Exception:
        logger.exception("Failed to compute features (non-fatal)")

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
            next_run_time=datetime.now(UTC),  # run immediately on start
        )

        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()

        def _shutdown() -> None:
            logger.info("Shutdown signal received")
            stop_event.set()

        # asyncio-native signal handling (safe inside event loop)
        loop.add_signal_handler(signal.SIGINT, _shutdown)
        loop.add_signal_handler(signal.SIGTERM, _shutdown)

        scheduler.start()
        try:
            # Block until shutdown signal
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
