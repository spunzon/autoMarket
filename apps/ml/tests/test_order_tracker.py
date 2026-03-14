"""Unit tests for order_tracker — uses SQLite in-memory DB."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from src.data.db.models import LiveTrade
from src.trading.order_tracker import (
    get_daily_pnl,
    get_open_trades,
    get_total_pnl,
    get_unsettled_trades,
    insert_live_trade,
    settle_live_trade,
    update_fill_status,
)


@pytest.fixture()
def db_session():
    """Create an in-memory SQLite DB with only the LiveTrade table."""
    engine = create_engine("sqlite:///:memory:")
    LiveTrade.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    yield session
    session.close()


def _sample_order(order_id: str = "clob-order-1", **overrides) -> dict:
    defaults = {
        "condition_id": "cond-abc",
        "series_id": "10114",
        "order_id": order_id,
        "direction": "up",
        "model_name": "sm5_logreg_clean",
        "model_version": 1,
        "model_prob": 0.65,
        "edge": 0.10,
        "entry_price": 0.55,
        "requested_size": 20.0,
        "status": "pending",
        "market_end_date": datetime.now(UTC) + timedelta(hours=1),
        "is_dry_run": True,
    }
    defaults.update(overrides)
    return defaults


class TestInsertLiveTrade:
    def test_insert_returns_uuid(self, db_session: Session):
        tid = insert_live_trade(db_session, _sample_order())
        assert len(tid) == 36  # UUID format

    def test_insert_persists(self, db_session: Session):
        insert_live_trade(db_session, _sample_order())
        trades = db_session.query(LiveTrade).all()
        assert len(trades) == 1
        assert trades[0].order_id == "clob-order-1"
        assert trades[0].status == "pending"

    def test_insert_multiple(self, db_session: Session):
        insert_live_trade(db_session, _sample_order("o1"))
        insert_live_trade(db_session, _sample_order("o2"))
        assert db_session.query(LiveTrade).count() == 2


class TestUpdateFillStatus:
    def test_update_changes_status(self, db_session: Session):
        insert_live_trade(db_session, _sample_order())
        update_fill_status(db_session, "clob-order-1", 15.0, 0.56, "filled")
        trade = db_session.query(LiveTrade).one()
        assert trade.status == "filled"
        assert trade.filled_size == 15.0
        assert trade.avg_fill_price == 0.56


class TestSettleLiveTrade:
    def test_settle_sets_outcome_and_pnl(self, db_session: Session):
        tid = insert_live_trade(db_session, _sample_order())
        update_fill_status(db_session, "clob-order-1", 20.0, 0.55, "filled")
        settle_live_trade(db_session, tid, outcome=1, pnl=9.0)
        trade = db_session.query(LiveTrade).one()
        assert trade.outcome == 1
        assert trade.pnl == 9.0
        assert trade.settled_at is not None


class TestGetOpenTrades:
    def test_returns_pending_and_open(self, db_session: Session):
        insert_live_trade(db_session, _sample_order("o1", status="pending"))
        insert_live_trade(db_session, _sample_order("o2", status="open"))
        insert_live_trade(db_session, _sample_order("o3", status="filled"))
        result = get_open_trades(db_session)
        assert len(result) == 2

    def test_filter_by_model(self, db_session: Session):
        insert_live_trade(
            db_session, _sample_order("o1", model_name="model_a", status="open")
        )
        insert_live_trade(
            db_session, _sample_order("o2", model_name="model_b", status="open")
        )
        result = get_open_trades(db_session, model_name="model_a")
        assert len(result) == 1

    def test_empty_when_none(self, db_session: Session):
        assert get_open_trades(db_session) == []


class TestGetUnsettledTrades:
    def test_returns_filled_without_outcome(self, db_session: Session):
        insert_live_trade(db_session, _sample_order("o1", status="filled"))
        insert_live_trade(db_session, _sample_order("o2", status="pending"))
        result = get_unsettled_trades(db_session)
        assert len(result) == 1
        assert result[0].order_id == "o1"

    def test_excludes_settled(self, db_session: Session):
        tid = insert_live_trade(db_session, _sample_order("o1", status="filled"))
        settle_live_trade(db_session, tid, outcome=0, pnl=-5.0)
        result = get_unsettled_trades(db_session)
        assert len(result) == 0


class TestGetDailyPnl:
    def test_returns_zero_when_no_trades(self, db_session: Session):
        assert get_daily_pnl(db_session) == 0.0

    def test_sums_only_real_trades(self, db_session: Session):
        # Dry run trade — should be excluded
        tid1 = insert_live_trade(
            db_session, _sample_order("o1", is_dry_run=True, status="filled")
        )
        settle_live_trade(db_session, tid1, outcome=1, pnl=10.0)

        # Real trade — should be included
        tid2 = insert_live_trade(
            db_session, _sample_order("o2", is_dry_run=False, status="filled")
        )
        settle_live_trade(db_session, tid2, outcome=1, pnl=5.0)

        assert get_daily_pnl(db_session) == 5.0


class TestGetTotalPnl:
    def test_returns_zero_when_empty(self, db_session: Session):
        assert get_total_pnl(db_session) == 0.0

    def test_sums_all_real_settled(self, db_session: Session):
        tid1 = insert_live_trade(
            db_session, _sample_order("o1", is_dry_run=False, status="filled")
        )
        settle_live_trade(db_session, tid1, outcome=1, pnl=10.0)

        tid2 = insert_live_trade(
            db_session, _sample_order("o2", is_dry_run=False, status="filled")
        )
        settle_live_trade(db_session, tid2, outcome=0, pnl=-3.0)

        assert get_total_pnl(db_session) == 7.0

    def test_excludes_dry_run(self, db_session: Session):
        tid = insert_live_trade(
            db_session, _sample_order("o1", is_dry_run=True, status="filled")
        )
        settle_live_trade(db_session, tid, outcome=1, pnl=99.0)
        assert get_total_pnl(db_session) == 0.0
