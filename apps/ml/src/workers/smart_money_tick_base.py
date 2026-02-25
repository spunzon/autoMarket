"""Shared logic for smart money ticks (hourly + 5-minute).

Both smart_money_tick.py and smart_money_5m_tick.py import from here
to avoid duplicating snapshot/resolve logic.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from src.data.collectors.smart_money import SmartMoneyCollector
from src.data.db.session import SessionLocal
from src.data.db.smart_money_queries import (
    get_stale_wallets,
    get_unresolved_markets,
    insert_holder_snapshots,
    snapshot_exists,
    update_market_outcome,
    upsert_market_snapshot,
    upsert_trader_stats,
)
from src.data.schemas import MarketSnapshotData

logger = logging.getLogger(__name__)

TRADER_STATS_MAX_AGE_HOURS = 1.0


def match_snapshot_offset(
    time_to_close_seconds: float,
    offsets: list[int],
    tolerance: int = 30,
) -> int | None:
    """Return the matching offset (seconds) if within tolerance, else None."""
    for offset in offsets:
        if abs(time_to_close_seconds - offset) <= tolerance:
            return offset
    return None


async def run_tick(
    collector: SmartMoneyCollector,
    offsets: list[int],
    tolerance: int = 30,
    label: str = "smart_money",
) -> None:
    """Generic tick: fetch active markets, take snapshots, resolve outcomes."""
    try:
        markets = await collector.fetch_active_markets()
    except Exception:
        logger.exception("Failed to fetch active markets for %s", label)
        return

    now = datetime.now(UTC)
    logger.info("%s tick: %d active markets", label, len(markets))

    for market in markets:
        try:
            await _process_market(
                collector,
                market,
                now,
                offsets,
                tolerance,
                label,
            )
        except Exception:
            logger.exception(
                "%s: error processing market %s",
                label,
                market.get("conditionId", "?"),
            )

    await _resolve_outcomes(collector)


async def _process_market(
    collector: SmartMoneyCollector,
    market: dict[str, Any],
    now: datetime,
    offsets: list[int],
    tolerance: int,
    label: str,
) -> None:
    """Check if a snapshot should be taken for this market."""
    end_date_str = market.get("endDate", "")
    if not end_date_str:
        return

    end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
    time_to_close = (end_date - now).total_seconds()

    if time_to_close < 0:
        return

    offset = match_snapshot_offset(time_to_close, offsets, tolerance)
    if offset is None:
        return

    condition_id = market["conditionId"]
    hours_before = offset / 3600.0
    snapshot_time = end_date - timedelta(seconds=offset)

    session = SessionLocal()
    try:
        if snapshot_exists(session, condition_id, snapshot_time):
            logger.debug(
                "%s: snapshot already exists: %s @ T-%.2fh",
                label,
                condition_id,
                hours_before,
            )
            return
    finally:
        session.close()

    logger.info(
        "%s: taking snapshot: %s @ T-%.2fh (close=%s)",
        label,
        condition_id,
        hours_before,
        end_date.isoformat(),
    )
    await _take_snapshot(collector, market, offset, now, end_date)


async def _take_snapshot(
    collector: SmartMoneyCollector,
    market: dict[str, Any],
    offset: int,
    now: datetime,
    end_date: datetime,
) -> None:
    """Take a snapshot: fetch holders, enrich traders, persist."""
    condition_id = market["conditionId"]
    snapshot_time = end_date - timedelta(seconds=offset)
    hours_before = offset / 3600.0

    snap_data = MarketSnapshotData(
        condition_id=condition_id,
        market_title=market.get("title", ""),
        end_date=end_date,
        snapshot_time=snapshot_time,
        hours_before_close=hours_before,
        up_price=market.get("up_price", 0.0),
        down_price=market.get("down_price", 0.0),
        volume=market.get("volume", 0.0),
        series_id=collector.series_id,
    )

    holders = await collector.fetch_holders(condition_id)
    wallets = list({h.wallet for h in holders})

    session = SessionLocal()
    try:
        stale = get_stale_wallets(session, wallets, TRADER_STATS_MAX_AGE_HOURS)
    finally:
        session.close()

    if stale:
        stats = await collector.fetch_multiple_trader_stats(stale)
    else:
        stats = []

    session = SessionLocal()
    try:
        snapshot_id = upsert_market_snapshot(session, snap_data)
        insert_holder_snapshots(session, snapshot_id, holders)
        if stats:
            upsert_trader_stats(session, stats)
    finally:
        session.close()

    logger.info(
        "Snapshot complete: %s @ T-%.2fh — %d holders, %d traders refreshed",
        condition_id,
        hours_before,
        len(holders),
        len(stats),
    )


async def _resolve_outcomes(collector: SmartMoneyCollector) -> None:
    """Resolve outcomes for closed markets that don't have one yet."""
    session = SessionLocal()
    try:
        unresolved = get_unresolved_markets(session)
    finally:
        session.close()

    if not unresolved:
        return

    logger.info("Resolving outcomes for %d markets", len(unresolved))
    for condition_id in unresolved:
        try:
            outcome = await collector.fetch_market_outcome(condition_id)
            if outcome is not None:
                session = SessionLocal()
                try:
                    update_market_outcome(session, condition_id, outcome)
                finally:
                    session.close()
                logger.info("Resolved %s → outcome=%d", condition_id, outcome)
        except Exception:
            logger.warning("Failed to resolve outcome for %s", condition_id)
