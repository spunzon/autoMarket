"""Tests for the /api/v1/trading/status endpoint."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app


@pytest.fixture()
def client():
    return TestClient(app)


def _mock_scalar(value):
    """Create a mock execute result that returns value via scalar_one / scalar_one_or_none."""
    result = MagicMock()
    result.scalar_one.return_value = value
    result.scalar_one_or_none.return_value = value
    result.scalars.return_value.all.return_value = []
    return result


class TestTradingStatusEmpty:
    def test_returns_defaults_with_no_trades(self, client):
        mock_db = MagicMock()
        # All sum queries return 0, count returns 0, last_trade returns None
        mock_db.execute.return_value = _mock_scalar(0)

        # Override scalar_one_or_none for last_trade queries
        call_count = {"n": 0}
        original_execute = mock_db.execute

        def smart_execute(stmt):
            call_count["n"] += 1
            r = MagicMock()
            r.scalar_one.return_value = 0
            r.scalar_one_or_none.return_value = None
            r.scalars.return_value.all.return_value = []
            return r

        mock_db.execute = smart_execute

        from src.api.deps import get_db

        def _override():
            yield mock_db

        app.dependency_overrides[get_db] = _override
        try:
            with patch.dict("os.environ", {"LIVE_TRADING_ENABLED": "false"}):
                resp = client.get("/api/v1/trading/status")
            assert resp.status_code == 200
            data = resp.json()
            assert data["live_trading_enabled"] is False
            assert data["paper_bankroll"] == 1000.0
            assert data["live_bankroll"] == 500.0
            assert data["paper_pnl_today"] == 0.0
            assert data["live_pnl_today"] == 0.0
            assert data["open_live_trades"] == 0
            assert data["paper_win_rate_7d"] is None
            assert data["live_win_rate_7d"] is None
            assert data["last_trade_at"] is None
        finally:
            app.dependency_overrides.clear()


class TestTradingStatusWithData:
    def test_reflects_paper_pnl(self, client):
        """When paper trades have P&L, bankroll and daily P&L reflect it."""
        mock_db = MagicMock()
        now = datetime.now(UTC)

        # We need to track which query is being made.
        # The endpoint makes these queries in order:
        # 1. paper total pnl (sum) → 50.0
        # 2. live total pnl (sum) → 0.0
        # 3. open live count → 0
        # 4. last paper created_at → now
        # 5. last live created_at → None
        # 6. paper pnl today (sum) → 15.0
        # 7. live pnl today (sum) → 0.0
        # 8. paper win_rate 7d trades → [mock settled trades]
        # 9. live win_rate 7d trades → []

        calls = iter([
            50.0,    # paper total pnl
            0.0,     # live total pnl
            0,       # open live count
            now,     # last paper trade
            None,    # last live trade
            15.0,    # paper pnl today
            0.0,     # live pnl today
        ])

        settled_paper = [MagicMock(pnl=5.0), MagicMock(pnl=-2.0), MagicMock(pnl=3.0)]

        def smart_execute(stmt):
            r = MagicMock()
            try:
                val = next(calls)
                r.scalar_one.return_value = val
                r.scalar_one_or_none.return_value = val
                r.scalars.return_value.all.return_value = []
            except StopIteration:
                r.scalar_one.return_value = 0
                r.scalar_one_or_none.return_value = None
                r.scalars.return_value.all.return_value = settled_paper
            return r

        mock_db.execute = smart_execute

        from src.api.deps import get_db

        app.dependency_overrides[get_db] = lambda: iter([mock_db])

        def _override():
            yield mock_db

        app.dependency_overrides[get_db] = _override
        try:
            with patch.dict("os.environ", {"LIVE_TRADING_ENABLED": "false"}):
                resp = client.get("/api/v1/trading/status")
            assert resp.status_code == 200
            data = resp.json()
            assert data["paper_bankroll"] == 1050.0
            assert data["paper_pnl_today"] == 15.0
            assert data["last_trade_at"] is not None
        finally:
            app.dependency_overrides.clear()


class TestLiveEnabled:
    def test_reflects_env_var(self, client):
        mock_db = MagicMock()

        def smart_execute(stmt):
            r = MagicMock()
            r.scalar_one.return_value = 0
            r.scalar_one_or_none.return_value = None
            r.scalars.return_value.all.return_value = []
            return r

        mock_db.execute = smart_execute

        from src.api.deps import get_db

        def _override():
            yield mock_db

        app.dependency_overrides[get_db] = _override
        try:
            with patch.dict("os.environ", {"LIVE_TRADING_ENABLED": "true"}):
                resp = client.get("/api/v1/trading/status")
            assert resp.status_code == 200
            assert resp.json()["live_trading_enabled"] is True
        finally:
            app.dependency_overrides.clear()
