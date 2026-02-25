"""DB helpers for smart money positioning tables (upsert + read)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.data.db.models import (
    PolymarketHolderSnapshot,
    PolymarketMarketSnapshot,
    PolymarketTraderStats,
)
from src.data.schemas import HolderSnapshotData, MarketSnapshotData, TraderStatsData

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------
# Upserts
# ------------------------------------------------------------------


def upsert_market_snapshot(session: Session, data: MarketSnapshotData) -> str:
    """Insert or update a market snapshot.

    ON CONFLICT (condition_id, snapshot_time) DO UPDATE prices/volume.
    Returns the snapshot_id (UUID str) for linking holders.
    """
    snapshot_id = str(uuid.uuid4())
    row = {
        "id": snapshot_id,
        "condition_id": data.condition_id,
        "market_title": data.market_title,
        "end_date": data.end_date,
        "snapshot_time": data.snapshot_time,
        "hours_before_close": data.hours_before_close,
        "up_price": data.up_price,
        "down_price": data.down_price,
        "volume": data.volume,
        "outcome": data.outcome,
        "series_id": data.series_id,
    }
    stmt = pg_insert(PolymarketMarketSnapshot).values(row)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_market_snapshot",
        set_={
            "up_price": stmt.excluded.up_price,
            "down_price": stmt.excluded.down_price,
            "volume": stmt.excluded.volume,
            "market_title": stmt.excluded.market_title,
        },
    )
    result = session.execute(stmt)
    session.commit()

    if getattr(result, "rowcount", 0) == 0:
        existing = session.execute(
            select(PolymarketMarketSnapshot.id).where(
                PolymarketMarketSnapshot.condition_id == data.condition_id,
                PolymarketMarketSnapshot.snapshot_time == data.snapshot_time,
            )
        ).scalar_one()
        return str(existing)

    logger.info(
        "Upserted market snapshot %s @ %s",
        data.condition_id,
        data.snapshot_time.isoformat(),
    )
    return snapshot_id


def insert_holder_snapshots(
    session: Session,
    snapshot_id: str,
    holders: list[HolderSnapshotData],
) -> int:
    """Insert holders linked to a snapshot_id. Returns count."""
    if not holders:
        return 0

    rows = [
        {
            "id": str(uuid.uuid4()),
            "snapshot_id": snapshot_id,
            "wallet": h.wallet,
            "outcome_index": h.outcome_index,
            "amount": h.amount,
            "name": h.name,
            "pseudonym": h.pseudonym,
        }
        for h in holders
    ]

    session.execute(pg_insert(PolymarketHolderSnapshot).values(rows))
    session.commit()

    logger.info("Inserted %d holder snapshots for %s", len(rows), snapshot_id)
    return len(rows)


def upsert_trader_stats(session: Session, stats: list[TraderStatsData]) -> int:
    """Upsert trader stats. ON CONFLICT (wallet) DO UPDATE. Returns count."""
    if not stats:
        return 0

    now = datetime.now(UTC)
    rows = [
        {
            "wallet": s.wallet,
            "pnl": s.pnl,
            "vol": s.vol,
            "rank": s.rank,
            "verified_badge": s.verified_badge,
            "last_updated": now,
        }
        for s in stats
    ]

    stmt = pg_insert(PolymarketTraderStats).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["wallet"],
        set_={
            "pnl": stmt.excluded.pnl,
            "vol": stmt.excluded.vol,
            "rank": stmt.excluded.rank,
            "verified_badge": stmt.excluded.verified_badge,
            "last_updated": stmt.excluded.last_updated,
        },
    )
    session.execute(stmt)
    session.commit()

    logger.info("Upserted %d trader stats", len(rows))
    return len(rows)


def update_market_outcome(session: Session, condition_id: str, outcome: int) -> None:
    """Set outcome on all snapshots for a condition_id."""
    session.execute(
        update(PolymarketMarketSnapshot)
        .where(PolymarketMarketSnapshot.condition_id == condition_id)
        .values(outcome=outcome)
    )
    session.commit()
    logger.info("Updated outcome=%d for condition_id=%s", outcome, condition_id)


# ------------------------------------------------------------------
# Reads
# ------------------------------------------------------------------


def get_stale_wallets(
    session: Session,
    wallets: list[str],
    max_age_hours: float = 1.0,
) -> list[str]:
    """Return wallets that don't exist or have last_updated older than max_age."""
    if not wallets:
        return []

    cutoff = datetime.now(UTC) - timedelta(hours=max_age_hours)
    existing = session.execute(
        select(PolymarketTraderStats.wallet, PolymarketTraderStats.last_updated).where(
            PolymarketTraderStats.wallet.in_(wallets)
        )
    ).all()

    fresh = {row.wallet for row in existing if row.last_updated and row.last_updated >= cutoff}
    return [w for w in wallets if w not in fresh]


def get_unresolved_markets(session: Session) -> list[str]:
    """Return condition_ids with outcome=NULL and end_date already past."""
    now = datetime.now(UTC)
    rows = (
        session.execute(
            select(PolymarketMarketSnapshot.condition_id)
            .where(
                PolymarketMarketSnapshot.outcome.is_(None),
                PolymarketMarketSnapshot.end_date < now,
            )
            .distinct()
        )
        .scalars()
        .all()
    )
    return list(rows)


def snapshot_exists(
    session: Session,
    condition_id: str,
    snapshot_time: datetime,
) -> bool:
    """Check if a snapshot already exists for dedup."""
    row = session.execute(
        select(PolymarketMarketSnapshot.id).where(
            PolymarketMarketSnapshot.condition_id == condition_id,
            PolymarketMarketSnapshot.snapshot_time == snapshot_time,
        )
    ).scalar_one_or_none()
    return row is not None
