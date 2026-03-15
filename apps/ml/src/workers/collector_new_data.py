"""EXP-018 new data collection: perp klines, orderbook, liquidations, Deribit.

Split from collector.py to keep files under 300 lines.
Called by collect_tick() in the main collector module.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from src.data.collectors.binance import BinanceCollector
from src.data.collectors.deribit import DeribitCollector
from src.data.collectors.liquidations import LiquidationsCollector
from src.data.collectors.orderbook import OrderbookCollector
from src.data.db.queries import (
    insert_deribit_options,
    insert_liquidations,
    insert_orderbook,
    upsert_klines,
)
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)

_last_deribit_fetch: datetime | None = None
DERIBIT_FETCH_INTERVAL_MINUTES = 5


def _should_fetch_deribit(now: datetime) -> bool:
    global _last_deribit_fetch
    if _last_deribit_fetch is None:
        return True
    return (now - _last_deribit_fetch).total_seconds() >= DERIBIT_FETCH_INTERVAL_MINUTES * 60


async def collect_new_data(
    btc_collector: BinanceCollector,
    now: datetime,
    start: datetime,
    report_tick: Callable[[str, int, datetime], None],
) -> None:
    """Collect perp klines, orderbook, liquidations, and Deribit options.

    Args:
        btc_collector: Existing BinanceCollector(symbol='BTCUSDT').
        now: Current UTC timestamp.
        start: Kline lookback start time.
        report_tick: Callback(source_name, count, now) for health reporting.
    """
    global _last_deribit_fetch

    # -- Perp Klines (BTCUSDT_PERP, 5m + 1h) ----------------------------
    for interval, label, health_src in [
        ("5m", "BTC PERP klines 5m", "btc_perp_klines_5m"),
        ("15m", "BTC PERP klines 15m", "btc_perp_klines_15m"),
        ("1h", "BTC PERP klines 1h", "btc_perp_klines_1h"),
    ]:
        try:
            perp_start = (
                start
                if interval == "5m"
                else (
                    now - timedelta(minutes=30) if interval == "15m" else now - timedelta(hours=2)
                )
            )
            perp_klines = await btc_collector.fetch_perp_klines(
                interval=interval, start_time=perp_start, end_time=now
            )
            if perp_klines:
                session = SessionLocal()
                try:
                    upsert_klines(session, perp_klines)
                finally:
                    session.close()
            logger.info("%s: %d candles", label, len(perp_klines))
            report_tick(health_src, len(perp_klines), now)
        except Exception:
            logger.exception("Failed to collect %s", label)

    # -- Order Book Imbalance (every tick) -----------------------------
    try:
        ob_collector = OrderbookCollector(symbol="BTCUSDT")
        ob_data = await ob_collector.fetch_orderbook_snapshot()
        if ob_data:
            session = SessionLocal()
            try:
                insert_orderbook(session, ob_data)
            finally:
                session.close()
            report_tick("orderbook", 1, now)
        logger.info("Order book: snapshot collected")
    except Exception:
        logger.exception("Failed to collect order book")

    # -- Liquidations (every tick, authenticated endpoint) ---------------
    try:
        liq_collector = LiquidationsCollector(symbol="BTCUSDT")
        liqs = await liq_collector.fetch_recent_liquidations(limit=1000)
        if liqs:
            session = SessionLocal()
            try:
                inserted = insert_liquidations(session, liqs)
            finally:
                session.close()
            report_tick("liquidations", inserted, now)
        logger.info("Liquidations: %d events", len(liqs))
    except Exception:
        logger.exception("Failed to collect liquidations")

    # -- Deribit Options (every ~5 minutes) ----------------------------
    if _should_fetch_deribit(now):
        try:
            deribit_collector = DeribitCollector()
            deribit_data = await deribit_collector.fetch_deribit_options()
            if deribit_data:
                session = SessionLocal()
                try:
                    insert_deribit_options(session, deribit_data)
                finally:
                    session.close()
                report_tick("deribit_options", 1, now)
            logger.info("Deribit options: snapshot collected")
            _last_deribit_fetch = now
        except Exception:
            logger.exception("Failed to collect Deribit options")
