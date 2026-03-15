"""Periodic sync of BTC touch markets (series 10016) to btc_touch_markets.

Called from collector.py every ~6 hours. Fetches active markets from
Gamma API and upserts them into the database for ongoing tracking.
"""

from __future__ import annotations

import contextlib
import logging
from datetime import datetime

from src.data.collectors.touch_markets import TouchMarketCollector
from src.data.db.models_touch import BtcTouchMarket
from src.data.db.session import SessionLocal

logger = logging.getLogger(__name__)


async def collect_touch_markets(now: datetime, report_tick=None) -> int:
    """Fetch active BTC touch markets and upsert to DB. Returns count."""
    touch_collector = TouchMarketCollector()
    active = await touch_collector.fetch_active_markets()
    if not active:
        logger.info("Touch markets: 0 active")
        return 0

    session = SessionLocal()
    try:
        from sqlalchemy import select as sa_select

        count = 0
        for mkt in active:
            cid = mkt["condition_id"]
            existing = session.execute(
                sa_select(BtcTouchMarket).where(BtcTouchMarket.condition_id == cid)
            ).scalar_one_or_none()

            if existing:
                if mkt.get("market_price") is not None:
                    existing.market_price_at_snapshot = mkt["market_price"]
            else:
                end_date_str = mkt["end_date"]
                try:
                    end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
                except (ValueError, AttributeError):
                    continue

                creation_str = mkt.get("creation_date", "")
                creation_date = None
                if creation_str:
                    with contextlib.suppress(ValueError, AttributeError):
                        creation_date = datetime.fromisoformat(creation_str.replace("Z", "+00:00"))

                session.add(
                    BtcTouchMarket(
                        condition_id=cid,
                        market_title=mkt["title"],
                        end_date=end_date,
                        target_price=mkt["target_price"],
                        creation_date=creation_date,
                        resolved=False,
                        market_price_at_snapshot=mkt.get("market_price"),
                    )
                )
            count += 1

        session.commit()
        if report_tick and count > 0:
            report_tick("touch_markets", count, now)
        logger.info("Touch markets: %d active markets synced", count)
        return count
    finally:
        session.close()
