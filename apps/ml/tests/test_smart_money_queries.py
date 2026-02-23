"""Integration tests for smart money DB queries — real PostgreSQL with rollback."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.data.db.models import (
    Base,
    PolymarketHolderSnapshot,
    PolymarketMarketSnapshot,
    PolymarketTraderStats,
)
from src.data.db.smart_money_queries import (
    get_stale_wallets,
    get_unresolved_markets,
    insert_holder_snapshots,
    snapshot_exists,
    update_market_outcome,
    upsert_market_snapshot,
    upsert_trader_stats,
)
from src.data.schemas import HolderSnapshotData, MarketSnapshotData, TraderStatsData

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_DEFAULT_DB_URL = "postgresql+psycopg://user:pass@db:5432/predictor"
DB_URL = os.environ.get("DATABASE_URL", _DEFAULT_DB_URL)
if DB_URL.startswith("postgresql://"):
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg://", 1)


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(DB_URL)
    Base.metadata.create_all(eng)
    yield eng


@pytest.fixture()
def session(engine):
    connection = engine.connect()
    transaction = connection.begin()
    sess = Session(bind=connection)
    yield sess
    sess.close()
    transaction.rollback()
    connection.close()


# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------

NOW = datetime(2026, 2, 23, 15, 0, tzinfo=UTC)
END_DATE = datetime(2026, 2, 23, 20, 0, tzinfo=UTC)


def _snap_data(
    condition_id: str = "0xtest",
    snapshot_time: datetime = NOW,
    up_price: float = 0.55,
) -> MarketSnapshotData:
    return MarketSnapshotData(
        condition_id=condition_id,
        market_title="Bitcoin Up or Down - Test",
        end_date=END_DATE,
        snapshot_time=snapshot_time,
        hours_before_close=5.0,
        up_price=up_price,
        down_price=1.0 - up_price,
        volume=10000.0,
    )


def _holder(wallet: str = "0xwallet1", outcome_index: int = 0) -> HolderSnapshotData:
    return HolderSnapshotData(
        wallet=wallet, outcome_index=outcome_index, amount=5000.0, name="test"
    )


def _trader(wallet: str = "0xwallet1", pnl: float = 15000.0) -> TraderStatsData:
    return TraderStatsData(wallet=wallet, pnl=pnl, vol=120000.0, rank=42)


# ---------------------------------------------------------------------------
# Tests — upsert_market_snapshot
# ---------------------------------------------------------------------------


class TestUpsertMarketSnapshot:
    def test_insert_returns_uuid(self, session: Session):
        sid = upsert_market_snapshot(session, _snap_data())
        assert sid is not None
        assert len(sid) == 36  # UUID format

    def test_dedup_updates_prices(self, session: Session):
        upsert_market_snapshot(session, _snap_data(up_price=0.55))
        upsert_market_snapshot(session, _snap_data(up_price=0.60))

        row = session.execute(
            select(PolymarketMarketSnapshot).where(
                PolymarketMarketSnapshot.condition_id == "0xtest",
                PolymarketMarketSnapshot.snapshot_time == NOW,
            )
        ).scalar_one()
        assert row.up_price == 0.60


# ---------------------------------------------------------------------------
# Tests — insert_holder_snapshots
# ---------------------------------------------------------------------------


class TestInsertHolderSnapshots:
    def test_links_to_snapshot(self, session: Session):
        sid = upsert_market_snapshot(session, _snap_data())
        count = insert_holder_snapshots(session, sid, [_holder(), _holder("0xwallet2", 1)])
        assert count == 2

        rows = session.execute(
            select(PolymarketHolderSnapshot).where(
                PolymarketHolderSnapshot.snapshot_id == sid
            )
        ).scalars().all()
        assert len(rows) == 2

    def test_empty_list(self, session: Session):
        assert insert_holder_snapshots(session, "fake-uuid", []) == 0


# ---------------------------------------------------------------------------
# Tests — upsert_trader_stats
# ---------------------------------------------------------------------------


class TestUpsertTraderStats:
    def test_insert_new(self, session: Session):
        count = upsert_trader_stats(session, [_trader()])
        assert count == 1

        row = session.execute(
            select(PolymarketTraderStats).where(
                PolymarketTraderStats.wallet == "0xwallet1"
            )
        ).scalar_one()
        assert row.pnl == 15000.0

    def test_updates_existing(self, session: Session):
        upsert_trader_stats(session, [_trader(pnl=15000.0)])
        upsert_trader_stats(session, [_trader(pnl=20000.0)])

        row = session.execute(
            select(PolymarketTraderStats).where(
                PolymarketTraderStats.wallet == "0xwallet1"
            )
        ).scalar_one()
        assert row.pnl == 20000.0

    def test_updates_timestamp(self, session: Session):
        upsert_trader_stats(session, [_trader()])
        row1 = session.execute(
            select(PolymarketTraderStats).where(
                PolymarketTraderStats.wallet == "0xwallet1"
            )
        ).scalar_one()
        ts1 = row1.last_updated

        upsert_trader_stats(session, [_trader(pnl=99999.0)])
        # Need to expire cached attributes to see the DB update
        session.expire_all()
        row2 = session.execute(
            select(PolymarketTraderStats).where(
                PolymarketTraderStats.wallet == "0xwallet1"
            )
        ).scalar_one()
        assert row2.last_updated >= ts1

    def test_empty_list(self, session: Session):
        assert upsert_trader_stats(session, []) == 0


# ---------------------------------------------------------------------------
# Tests — get_stale_wallets
# ---------------------------------------------------------------------------


class TestGetStaleWallets:
    def test_new_wallets_are_stale(self, session: Session):
        result = get_stale_wallets(session, ["0xnew1", "0xnew2"])
        assert set(result) == {"0xnew1", "0xnew2"}

    def test_fresh_wallets_excluded(self, session: Session):
        upsert_trader_stats(session, [_trader("0xfresh")])
        result = get_stale_wallets(session, ["0xfresh"], max_age_hours=1.0)
        assert result == []

    def test_empty_input(self, session: Session):
        assert get_stale_wallets(session, []) == []


# ---------------------------------------------------------------------------
# Tests — get_unresolved_markets
# ---------------------------------------------------------------------------


class TestGetUnresolvedMarkets:
    def test_returns_past_unresolved(self, session: Session):
        past_end = datetime.now(UTC) - timedelta(hours=1)
        snap = _snap_data(condition_id="0xpast")
        snap.end_date = past_end
        upsert_market_snapshot(session, snap)

        result = get_unresolved_markets(session)
        assert "0xpast" in result

    def test_excludes_future_markets(self, session: Session):
        future_end = datetime.now(UTC) + timedelta(hours=5)
        snap = _snap_data(condition_id="0xfuture")
        snap.end_date = future_end
        upsert_market_snapshot(session, snap)

        result = get_unresolved_markets(session)
        assert "0xfuture" not in result


# ---------------------------------------------------------------------------
# Tests — update_market_outcome
# ---------------------------------------------------------------------------


class TestUpdateMarketOutcome:
    def test_updates_all_snapshots(self, session: Session):
        ts1 = NOW
        ts2 = NOW + timedelta(hours=1)
        upsert_market_snapshot(session, _snap_data(snapshot_time=ts1))
        upsert_market_snapshot(session, _snap_data(snapshot_time=ts2))

        update_market_outcome(session, "0xtest", 1)

        rows = session.execute(
            select(PolymarketMarketSnapshot).where(
                PolymarketMarketSnapshot.condition_id == "0xtest"
            )
        ).scalars().all()
        assert all(r.outcome == 1 for r in rows)


# ---------------------------------------------------------------------------
# Tests — snapshot_exists
# ---------------------------------------------------------------------------


class TestSnapshotExists:
    def test_true_when_exists(self, session: Session):
        upsert_market_snapshot(session, _snap_data())
        assert snapshot_exists(session, "0xtest", NOW) is True

    def test_false_when_missing(self, session: Session):
        assert snapshot_exists(session, "0xmissing", NOW) is False
