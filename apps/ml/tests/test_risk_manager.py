"""Unit tests for RiskManager — mocked env + SQLite in-memory DB."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from src.data.db.models import LiveTrade
from src.trading.order_tracker import insert_live_trade, settle_live_trade
from src.trading.risk_manager import RiskManager


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    LiveTrade.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    yield session
    session.close()


def _sample_order(order_id: str = "o1", **overrides) -> dict:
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
        "is_dry_run": False,
    }
    defaults.update(overrides)
    return defaults


_ENABLED_ENV = {
    "LIVE_TRADING_ENABLED": "true",
    "LIVE_TRADING_DAILY_LIMIT_USD": "50",
    "LIVE_TRADING_MAX_OPEN_TRADES": "3",
    "LIVE_TRADING_MAX_BET_USD": "25",
}

_DISABLED_ENV = {**_ENABLED_ENV, "LIVE_TRADING_ENABLED": "false"}


class TestCanPlaceTrade:
    def test_disabled_returns_false(self, db_session: Session):
        with patch.dict(os.environ, _DISABLED_ENV, clear=False):
            rm = RiskManager()
        ok, reason = rm.can_place_trade(db_session, 10.0)
        assert ok is False
        assert "LIVE_TRADING_ENABLED" in reason

    def test_enabled_allows_trade(self, db_session: Session):
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        ok, reason = rm.can_place_trade(db_session, 10.0)
        assert ok is True
        assert reason == "ok"

    def test_bet_exceeds_max(self, db_session: Session):
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        ok, reason = rm.can_place_trade(db_session, 30.0)
        assert ok is False
        assert "exceeds max" in reason

    def test_daily_loss_limit(self, db_session: Session):
        # Create a settled losing trade
        tid = insert_live_trade(
            db_session, _sample_order("loss1", is_dry_run=False, status="filled")
        )
        settle_live_trade(db_session, tid, outcome=0, pnl=-50.0)

        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        ok, reason = rm.can_place_trade(db_session, 10.0)
        assert ok is False
        assert "daily loss" in reason

    def test_max_open_trades_reached(self, db_session: Session):
        for i in range(3):
            insert_live_trade(
                db_session, _sample_order(f"open-{i}", status="pending")
            )
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        ok, reason = rm.can_place_trade(db_session, 10.0)
        assert ok is False
        assert "open trades" in reason

    def test_circuit_breaker_blocks(self, db_session: Session):
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        rm.trigger_circuit_breaker("test reason")
        ok, reason = rm.can_place_trade(db_session, 10.0)
        assert ok is False
        assert "circuit breaker" in reason


class TestGetExposureSummary:
    def test_empty_db(self, db_session: Session):
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        summary = rm.get_exposure_summary(db_session)
        assert summary["enabled"] is True
        assert summary["open_trades"] == 0
        assert summary["daily_pnl"] == 0.0
        assert summary["total_exposure_usd"] == 0.0

    def test_with_open_trades(self, db_session: Session):
        insert_live_trade(
            db_session,
            _sample_order("o1", status="open", requested_size=15.0),
        )
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        summary = rm.get_exposure_summary(db_session)
        assert summary["open_trades"] == 1
        assert summary["total_exposure_usd"] == 15.0


class TestCircuitBreaker:
    def test_trigger_sets_flag(self):
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        assert rm._circuit_breaker_active is False
        rm.trigger_circuit_breaker("3 consecutive losses")
        assert rm._circuit_breaker_active is True
        assert rm._circuit_breaker_reason == "3 consecutive losses"


class TestGetDailyPnl:
    def test_proxies_to_order_tracker(self, db_session: Session):
        with patch.dict(os.environ, _ENABLED_ENV, clear=False):
            rm = RiskManager()
        assert rm.get_daily_pnl(db_session) == 0.0
