"""Unit tests for paper trading pipeline — synthetic data, no DB required."""

from __future__ import annotations

import pytest

from src.decision.paper_trading import compute_pnl, compute_summary, decide_trade
from src.decision.risk import RiskParams


def _default_risk() -> RiskParams:
    return RiskParams(
        edge_threshold=0.03,
        kelly_fraction=0.25,
        max_position_pct=0.10,
        max_daily_loss=50.0,
        starting_bankroll=1000.0,
    )


# ---------------------------------------------------------------
# TestEdgeDecision
# ---------------------------------------------------------------


class TestEdgeDecision:
    def test_positive_edge_above_threshold(self):
        """Model says 0.60, market says 0.50 → edge=0.10 → trade UP."""
        trade = decide_trade(
            model_prob=0.60,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=_default_risk(),
            daily_pnl=0.0,
            bankroll=1000.0,
        )
        assert trade is not None
        assert trade["direction"] == "up"
        assert trade["edge"] > 0
        assert trade["bet_size"] > 0

    def test_edge_below_threshold(self):
        """Edge = 0.01 < 0.03 threshold → no trade."""
        trade = decide_trade(
            model_prob=0.51,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=_default_risk(),
            daily_pnl=0.0,
            bankroll=1000.0,
        )
        assert trade is None

    def test_negative_edge_bets_down(self):
        """Model says 0.40, market says 0.55 → edge=-0.15 → bet DOWN."""
        trade = decide_trade(
            model_prob=0.40,
            market_up_price=0.55,
            market_down_price=0.45,
            risk_params=_default_risk(),
            daily_pnl=0.0,
            bankroll=1000.0,
        )
        assert trade is not None
        assert trade["direction"] == "down"
        assert trade["edge"] < 0
        assert trade["entry_price"] == 0.45  # down price

    def test_kelly_sizing(self):
        """Bet size = kelly_fraction * |edge| * bankroll, capped."""
        risk = _default_risk()
        trade = decide_trade(
            model_prob=0.60,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=risk,
            daily_pnl=0.0,
            bankroll=1000.0,
        )
        assert trade is not None
        # edge = 0.10, kelly_raw = 0.10 * 0.25 = 0.025
        # bet = min(0.025 * 1000, 0.10 * 1000) = min(25, 100) = 25
        assert trade["bet_size"] == pytest.approx(25.0)

    def test_position_cap(self):
        """When kelly * bankroll > max_position_pct * bankroll, cap applies."""
        risk = RiskParams(
            edge_threshold=0.01,
            kelly_fraction=1.0,  # aggressive Kelly
            max_position_pct=0.05,
            max_daily_loss=50.0,
            starting_bankroll=1000.0,
        )
        trade = decide_trade(
            model_prob=0.80,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=risk,
            daily_pnl=0.0,
            bankroll=1000.0,
        )
        assert trade is not None
        # edge = 0.30, kelly_raw = 0.30 * 1.0 = 0.30
        # kelly * bankroll = 300, cap = 0.05 * 1000 = 50
        assert trade["bet_size"] == pytest.approx(50.0)

    def test_zero_bankroll_no_trade(self):
        """Bankroll <= 0 → no trade."""
        trade = decide_trade(
            model_prob=0.70,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=_default_risk(),
            daily_pnl=0.0,
            bankroll=0.0,
        )
        assert trade is None


# ---------------------------------------------------------------
# TestSettlement
# ---------------------------------------------------------------


class TestSettlement:
    def test_winning_up(self):
        """Bet UP at 0.60, outcome=1 (Up won) → profit."""
        pnl = compute_pnl("up", entry_price=0.60, bet_size=100.0, outcome=1)
        # pnl = 100 * (1/0.60 - 1) = 100 * 0.6667 = 66.67
        assert pnl == pytest.approx(66.6667, abs=0.01)

    def test_losing_up(self):
        """Bet UP at 0.60, outcome=0 (Down won) → lose bet."""
        pnl = compute_pnl("up", entry_price=0.60, bet_size=100.0, outcome=0)
        assert pnl == pytest.approx(-100.0)

    def test_winning_down(self):
        """Bet DOWN at 0.40, outcome=0 (Down won) → profit."""
        pnl = compute_pnl("down", entry_price=0.40, bet_size=100.0, outcome=0)
        # pnl = 100 * (1/0.40 - 1) = 100 * 1.5 = 150
        assert pnl == pytest.approx(150.0)

    def test_losing_down(self):
        """Bet DOWN at 0.40, outcome=1 (Up won) → lose bet."""
        pnl = compute_pnl("down", entry_price=0.40, bet_size=100.0, outcome=1)
        assert pnl == pytest.approx(-100.0)

    def test_pnl_symmetry(self):
        """At fair odds (0.50), winning doubles your stake."""
        pnl = compute_pnl("up", entry_price=0.50, bet_size=50.0, outcome=1)
        # pnl = 50 * (1/0.50 - 1) = 50 * 1.0 = 50
        assert pnl == pytest.approx(50.0)


# ---------------------------------------------------------------
# TestRiskManagement
# ---------------------------------------------------------------


class TestRiskManagement:
    def test_daily_loss_limit_blocks_trade(self):
        """When daily loss exceeds limit, no trade."""
        trade = decide_trade(
            model_prob=0.70,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=_default_risk(),
            daily_pnl=-51.0,  # exceeded $50 daily loss
            bankroll=1000.0,
        )
        assert trade is None

    def test_daily_loss_at_limit(self):
        """Exactly at -$50 daily loss → blocked."""
        trade = decide_trade(
            model_prob=0.70,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=_default_risk(),
            daily_pnl=-50.0,  # exactly at limit
            bankroll=1000.0,
        )
        assert trade is None

    def test_daily_loss_under_limit(self):
        """Under limit → trade allowed."""
        trade = decide_trade(
            model_prob=0.70,
            market_up_price=0.50,
            market_down_price=0.50,
            risk_params=_default_risk(),
            daily_pnl=-49.0,
            bankroll=1000.0,
        )
        assert trade is not None


# ---------------------------------------------------------------
# TestSummary
# ---------------------------------------------------------------


class TestSummary:
    def test_empty_trades(self):
        summary = compute_summary([], _default_risk())
        assert summary["total_trades"] == 0
        assert summary["win_rate"] is None
        assert summary["bankroll"] == 1000.0

    def test_mixed_settled_open(self):
        trades = [
            {"pnl": 50.0},
            {"pnl": -30.0},
            {"pnl": None},  # open trade
        ]
        summary = compute_summary(trades, _default_risk())
        assert summary["total_trades"] == 3
        assert summary["settled"] == 2
        assert summary["open"] == 1
        assert summary["wins"] == 1
        assert summary["losses"] == 1
        assert summary["total_pnl"] == pytest.approx(20.0)
        assert summary["bankroll"] == pytest.approx(1020.0)

    def test_win_rate(self):
        trades = [
            {"pnl": 10.0},
            {"pnl": 20.0},
            {"pnl": -5.0},
        ]
        summary = compute_summary(trades, _default_risk())
        assert summary["win_rate"] == pytest.approx(2 / 3, abs=0.001)

    def test_all_losses(self):
        trades = [
            {"pnl": -10.0},
            {"pnl": -20.0},
        ]
        summary = compute_summary(trades, _default_risk())
        assert summary["win_rate"] == 0.0
        assert summary["total_pnl"] == pytest.approx(-30.0)
        assert summary["bankroll"] == pytest.approx(970.0)


# ---------------------------------------------------------------
# TestRiskParams
# ---------------------------------------------------------------


class TestRiskParams:
    def test_defaults(self):
        r = RiskParams()
        assert r.edge_threshold == 0.03
        assert r.kelly_fraction == 0.25
        assert r.max_position_pct == 0.05
        assert r.max_daily_loss == 50.0
        assert r.starting_bankroll == 1000.0

    def test_custom(self):
        r = RiskParams(edge_threshold=0.05, starting_bankroll=5000.0)
        assert r.edge_threshold == 0.05
        assert r.starting_bankroll == 5000.0


# ---------------------------------------------------------------
# TestModelNameOverride
# ---------------------------------------------------------------


class TestModelNameOverride:
    def test_default_name(self):
        from src.models.gradient_boost import GradientBoostPredictor

        m = GradientBoostPredictor()
        assert m.model_name == "lightgbm"

    def test_override_name(self):
        from src.models.gradient_boost import GradientBoostPredictor

        m = GradientBoostPredictor(model_name_override="sm5_lightgbm")
        assert m.model_name == "sm5_lightgbm"

    def test_save_load_preserves_override(self, tmp_path):
        import numpy as np

        from src.models.gradient_boost import GradientBoostPredictor

        m = GradientBoostPredictor(model_name_override="sm5_lightgbm")
        X = np.random.rand(20, 3)
        y = (X[:, 0] > 0.5).astype(int)
        m.fit(X, y, feature_names=["a", "b", "c"])

        path = tmp_path / "model.pkl"
        m.save(path)

        loaded = GradientBoostPredictor.load(path)
        assert loaded.model_name == "sm5_lightgbm"
