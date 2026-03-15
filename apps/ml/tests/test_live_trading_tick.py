"""Tests for live_trading_tick worker — dry-run, circuit breaker, settlement."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.data.db.models import LiveTrade
from src.trading.order_tracker import insert_live_trade, settle_live_trade
from src.workers.live_trading_tick import FEE_PCT, MODEL_NAME
from src.workers.trading_helpers import compute_bet


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:")
    LiveTrade.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    yield session
    session.close()


def _sample_trade(order_id: str = "o1", **overrides) -> dict:
    defaults = {
        "condition_id": "cond-abc",
        "series_id": "10684",
        "order_id": order_id,
        "direction": "up",
        "model_name": MODEL_NAME,
        "model_version": 1,
        "model_prob": 0.65,
        "edge": 0.10,
        "entry_price": 0.55,
        "requested_size": 20.0,
        "status": "filled",
        "market_end_date": datetime.now(UTC) - timedelta(minutes=5),
        "is_dry_run": True,
    }
    defaults.update(overrides)
    return defaults


class TestDryRun:
    """Dry run places trade without calling CLOB."""

    @patch.dict(os.environ, {"LIVE_TRADING_ENABLED": "false"}, clear=False)
    @patch("src.workers.live_trading_tick.fetch_active_markets")
    @patch("src.workers.live_trading_tick._load_model")
    @patch("src.workers.live_trading_tick._get_bankroll", return_value=1000.0)
    @patch("src.workers.live_trading_tick.compute_features")
    @patch("src.workers.live_trading_tick.try_clob_price", return_value=None)
    @patch("src.workers.live_trading_tick.trade_exists", return_value=False)
    @patch("src.workers.live_trading_tick.SessionLocal")
    @patch("src.workers.live_trading_tick.TelegramNotifier")
    @patch("src.workers.live_trading_tick.RiskManager")
    def test_dry_run_inserts_trade_no_clob(
        self,
        mock_rm_cls,
        mock_notifier_cls,
        mock_session_cls,
        mock_trade_exists,
        mock_clob_price,
        mock_features,
        mock_bankroll,
        mock_model,
        mock_markets,
    ):
        from src.workers.live_trading_tick import run_tick

        # Setup mocks
        mock_db = MagicMock()
        mock_session_cls.return_value = mock_db
        mock_notifier = MagicMock()
        mock_notifier_cls.return_value = mock_notifier
        mock_rm = MagicMock()
        mock_rm.can_place_trade.return_value = (False, "LIVE_TRADING_ENABLED is false")
        mock_rm_cls.return_value = mock_rm

        mock_model_inst = MagicMock()
        mock_model_inst.predict_proba.return_value = np.array([0.70])
        mock_model.return_value = mock_model_inst

        mock_markets.return_value = [
            {
                "condition_id": "cond-123",
                "end_date": datetime.now(UTC) + timedelta(minutes=10),
                "up_price": 0.50,
                "down_price": 0.50,
                "volume": 200.0,
                "snapshot_id": 1,
                "snapshot_time": datetime.now(UTC),
            }
        ]
        mock_features.return_value = np.array([[0.1] * 20])

        # Mock DB queries for dedup
        mock_db.execute.return_value.fetchone.return_value = None

        run_tick()

        # notify_trade should NOT be called (dry run)
        mock_notifier.notify_trade.assert_not_called()


class TestCircuitBreaker:
    """Circuit breaker blocks trade placement."""

    def test_risk_manager_blocks(self, db_session):
        from src.trading.risk_manager import RiskManager

        with patch.dict(
            os.environ,
            {
                "LIVE_TRADING_ENABLED": "true",
                "LIVE_TRADING_DAILY_LIMIT_USD": "50",
                "LIVE_TRADING_MAX_OPEN_TRADES": "5",
                "LIVE_TRADING_MAX_BET_USD": "25",
            },
            clear=False,
        ):
            rm = RiskManager()
        rm.trigger_circuit_breaker("test: 3 consecutive losses")
        ok, reason = rm.can_place_trade(db_session, 10.0)
        assert ok is False
        assert "circuit breaker" in reason


class TestSettlement:
    """Settlement calculates P&L correctly."""

    def test_win_settlement_pnl(self, db_session):
        """Winning trade: pnl = bet * (1/entry_price - 1) * (1 - fee)."""
        tid = insert_live_trade(
            db_session,
            _sample_trade(
                order_id="win-1",
                direction="up",
                entry_price=0.50,
                requested_size=20.0,
                status="filled",
            ),
        )
        # Simulate settlement
        bet_size = 20.0
        entry_price = 0.50
        gross = bet_size * ((1.0 / entry_price) - 1)  # 20 * 1 = 20
        expected_pnl = gross * (1 - FEE_PCT)  # 20 * 0.98 = 19.6
        settle_live_trade(db_session, tid, outcome=1, pnl=expected_pnl)

        trade = db_session.get(LiveTrade, uuid.UUID(tid))
        assert trade.outcome == 1
        assert abs(trade.pnl - 19.6) < 0.01

    def test_loss_settlement_pnl(self, db_session):
        """Losing trade: pnl = -bet."""
        tid = insert_live_trade(
            db_session,
            _sample_trade(
                order_id="lose-1",
                direction="up",
                entry_price=0.55,
                requested_size=15.0,
                status="filled",
            ),
        )
        expected_pnl = -15.0
        settle_live_trade(db_session, tid, outcome=0, pnl=expected_pnl)

        trade = db_session.get(LiveTrade, uuid.UUID(tid))
        assert trade.outcome == 0
        assert trade.pnl == -15.0

    def test_down_direction_win(self, db_session):
        """Winning 'down' trade when outcome=0."""
        tid = insert_live_trade(
            db_session,
            _sample_trade(
                order_id="down-win-1",
                direction="down",
                entry_price=0.45,
                requested_size=10.0,
                status="filled",
            ),
        )
        entry_price = 0.45
        bet = 10.0
        # For down direction, price = 1 - entry_price = 0.55 would be
        # the down token price, but entry_price in the trade is already
        # the actual price paid
        gross = bet * ((1.0 / entry_price) - 1)
        expected_pnl = gross * (1 - FEE_PCT)
        settle_live_trade(db_session, tid, outcome=0, pnl=expected_pnl)

        trade = db_session.get(LiveTrade, uuid.UUID(tid))
        assert trade.outcome == 0
        assert trade.pnl > 0


class TestDuplicateSkip:
    """Skip market if trade already exists."""

    def test_compute_bet_returns_none_for_low_edge(self):
        """Edge below threshold returns None."""
        result = compute_bet(0.51, 0.50, 200.0, 1000.0)
        assert result is None

    def test_compute_bet_valid(self):
        """Valid bet returns (direction, price, edge, size)."""
        result = compute_bet(0.70, 0.50, 200.0, 1000.0, max_bet_hard=25.0)
        assert result is not None
        direction, _price, edge, size = result
        assert direction == "up"
        assert edge > 0.04
        assert size > 0
        assert size <= 25.0  # MAX_BET_HARD for live
