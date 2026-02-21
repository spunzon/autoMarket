"""Gap detection, source config registry, and health status queries."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import distinct, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.data.db.models import (
    DataHealth,
    Feature,
    RawFunding,
    RawGoogleTrends,
    RawKline,
    RawOpenInterest,
    RawPolymarket,
)

logger = logging.getLogger(__name__)

MAX_GAP_RESULTS = 500
MAX_GAP_HOURS_STORED = 100


# ---------------------------------------------------------------------------
# Source configuration registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceConfig:
    name: str
    expected_interval: timedelta
    fillable: bool
    max_backfill_days: int | None = None
    market_hours_only: bool = False
    freshness_hours: int = 24


ALL_SOURCES: list[SourceConfig] = [
    SourceConfig("btc_klines_1h", timedelta(hours=1), fillable=True),
    SourceConfig("btc_klines_5m", timedelta(minutes=5), fillable=True),
    SourceConfig("eth_klines_1h", timedelta(hours=1), fillable=True),
    SourceConfig("funding", timedelta(hours=8), fillable=True),
    SourceConfig(
        "open_interest", timedelta(hours=1), fillable=True, max_backfill_days=30
    ),
    SourceConfig("polymarket", timedelta(hours=1), fillable=False),
    SourceConfig(
        "macro_es",
        timedelta(hours=1),
        fillable=True,
        max_backfill_days=730,
        market_hours_only=True,
    ),
    SourceConfig(
        "macro_gc",
        timedelta(hours=1),
        fillable=True,
        max_backfill_days=730,
        market_hours_only=True,
    ),
    SourceConfig(
        "macro_dxy",
        timedelta(hours=1),
        fillable=True,
        max_backfill_days=730,
        market_hours_only=True,
    ),
    SourceConfig(
        "google_trends", timedelta(days=1), fillable=True, freshness_hours=48
    ),
]

# Mapping from source name → (model class, column for timestamp, filters)
_SOURCE_QUERY_MAP: dict[str, tuple[type, dict[str, str]]] = {
    "btc_klines_1h": (RawKline, {"symbol": "BTCUSDT", "interval": "1h"}),
    "btc_klines_5m": (RawKline, {"symbol": "BTCUSDT", "interval": "5m"}),
    "eth_klines_1h": (RawKline, {"symbol": "ETHUSDT", "interval": "1h"}),
    "funding": (RawFunding, {"symbol": "BTCUSDT"}),
    "open_interest": (RawOpenInterest, {"symbol": "BTCUSDT"}),
    "polymarket": (RawPolymarket, {}),
    "macro_es": (RawKline, {"symbol": "ES=F", "interval": "1h"}),
    "macro_gc": (RawKline, {"symbol": "GC=F", "interval": "1h"}),
    "macro_dxy": (RawKline, {"symbol": "DX-Y.NYB", "interval": "1h"}),
    "google_trends": (RawGoogleTrends, {"keyword": "Bitcoin"}),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _align_to_grid(dt: datetime, interval_secs: int) -> datetime:
    """Round *down* ``dt`` to the nearest interval boundary relative to midnight UTC."""
    dt = dt.replace(microsecond=0)
    midnight = dt.replace(hour=0, minute=0, second=0)
    elapsed = int((dt - midnight).total_seconds())
    aligned_elapsed = (elapsed // interval_secs) * interval_secs
    return midnight + timedelta(seconds=aligned_elapsed)


def _generate_expected_timestamps(
    since: datetime, until: datetime, interval: timedelta, market_hours_only: bool
) -> set[datetime]:
    """Generate the set of expected timestamps between since and until."""
    # Align to the interval grid so generated timestamps match actual data
    # timestamps (on the hour for 1h data, on 5-min marks for 5m data, etc.)
    interval_secs = int(interval.total_seconds())
    since = _align_to_grid(since, interval_secs)
    until = _align_to_grid(until, interval_secs)

    expected: set[datetime] = set()
    current = since
    while current <= until:
        is_excluded = market_hours_only and (
            current.weekday() >= 5 or current.hour < 14 or current.hour >= 21
        )
        if not is_excluded:
            expected.add(current)
        current += interval
    return expected


def _query_existing_timestamps(
    session: Session,
    model: type,
    filters: dict[str, str],
    since: datetime,
    until: datetime,
) -> set[datetime]:
    """Query existing timestamps from a table with filters."""
    stmt = select(distinct(model.timestamp)).where(
        model.timestamp >= since, model.timestamp <= until
    )
    for col_name, val in filters.items():
        stmt = stmt.where(getattr(model, col_name) == val)
    rows = session.execute(stmt).all()
    return {row[0] for row in rows}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def detect_gaps(
    session: Session, source: SourceConfig, since: datetime, until: datetime
) -> list[datetime]:
    """Detect missing timestamps for a data source.

    Returns sorted list of missing timestamps, capped at MAX_GAP_RESULTS.
    """
    if source.name not in _SOURCE_QUERY_MAP:
        logger.warning("Unknown source: %s", source.name)
        return []

    model, filters = _SOURCE_QUERY_MAP[source.name]
    interval_secs = int(source.expected_interval.total_seconds())

    # Align query boundaries to the interval grid
    aligned_since = _align_to_grid(since, interval_secs)
    aligned_until = _align_to_grid(until, interval_secs)

    expected = _generate_expected_timestamps(
        aligned_since, aligned_until, source.expected_interval, source.market_hours_only
    )
    if not expected:
        return []

    # Extend the query window by one interval so timestamps that fall
    # slightly after aligned_until still get captured and snapped back
    # (e.g., Polymarket stores datetime.now(UTC) → 13:03:22 for the
    # 13:00:00 slot, but a tight upper bound of 13:00:00 excludes it).
    query_until = aligned_until + timedelta(seconds=interval_secs)
    existing = _query_existing_timestamps(
        session, model, filters, aligned_since, query_until
    )
    # Snap existing DB timestamps to the grid so non-aligned records
    # (e.g., 14:03:22 stored for a 1h source) match expected slots.
    existing_aligned = {_align_to_grid(ts, interval_secs) for ts in existing}

    missing = sorted(expected - existing_aligned)
    return missing[:MAX_GAP_RESULTS]


def get_source_stats(
    session: Session, source: SourceConfig
) -> dict[str, int | datetime | None]:
    """Return total_records, last_data_at, first_data_at for a source."""
    if source.name not in _SOURCE_QUERY_MAP:
        return {"total_records": 0, "last_data_at": None, "first_data_at": None}

    model, filters = _SOURCE_QUERY_MAP[source.name]

    stmt = select(
        func.count(model.timestamp),
        func.max(model.timestamp),
        func.min(model.timestamp),
    )
    for col_name, val in filters.items():
        stmt = stmt.where(getattr(model, col_name) == val)

    row = session.execute(stmt).one()
    return {
        "total_records": row[0] or 0,
        "last_data_at": row[1],
        "first_data_at": row[2],
    }


def upsert_data_health(
    session: Session,
    source: str,
    status: str,
    last_success_at: datetime | None,
    last_check_at: datetime,
    total_records: int,
    gap_count: int,
    gap_hours: list[str],
    details: dict,
) -> None:
    """Upsert a row in data_health. ON CONFLICT (source) DO UPDATE."""
    # Truncate gap_hours to avoid unbounded JSONB
    gap_hours_truncated = gap_hours[:MAX_GAP_HOURS_STORED]

    values = {
        "source": source,
        "status": status,
        "last_success_at": last_success_at,
        "last_check_at": last_check_at,
        "total_records": total_records,
        "gap_count": gap_count,
        "gap_hours": gap_hours_truncated,
        "details": details,
    }
    stmt = pg_insert(DataHealth).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["source"],
        set_={
            "status": stmt.excluded.status,
            "last_success_at": stmt.excluded.last_success_at,
            "last_check_at": stmt.excluded.last_check_at,
            "total_records": stmt.excluded.total_records,
            "gap_count": stmt.excluded.gap_count,
            "gap_hours": stmt.excluded.gap_hours,
            "details": stmt.excluded.details,
        },
    )
    session.execute(stmt)
    session.commit()


def get_all_health(session: Session) -> list[DataHealth]:
    """Return all data_health rows ordered by source name."""
    stmt = select(DataHealth).order_by(DataHealth.source)
    return list(session.execute(stmt).scalars().all())


def get_feature_stats(session: Session) -> dict[str, int | datetime | None]:
    """Return total feature count and latest feature timestamp."""
    stmt = select(func.count(Feature.timestamp), func.max(Feature.timestamp))
    row = session.execute(stmt).one()
    return {"total": row[0] or 0, "latest_at": row[1]}
