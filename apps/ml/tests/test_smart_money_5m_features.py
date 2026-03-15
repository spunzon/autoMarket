"""Unit tests for smart money 5m feature computation (H-025).

All tests use synthetic data — no DB required.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from src.features.smart_money_5m import (
    FEATURE_NAMES,
    compute_basis_features,
    compute_btc_context_features,
    compute_evolution_features,
    compute_holder_features,
    compute_interaction_features,
    compute_market_features,
    compute_oi_change_features,
    compute_rolling_taker_imbalance,
    compute_taker_volume_features,
    compute_temporal_features_5m,
    compute_vwap_deviation,
)

# ---------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------


def _make_holder(wallet: str, outcome_index: int, amount: float = 100.0) -> dict:
    return {"wallet": wallet, "outcome_index": outcome_index, "amount": amount}


def _make_stats(pnl: float, verified: bool = False) -> dict:
    return {"pnl": pnl, "vol": 1000.0, "rank": 1, "verified_badge": verified}


# ---------------------------------------------------------------
# compute_holder_features
# ---------------------------------------------------------------


class TestHolderFeatures:
    def test_basic(self):
        holders = [
            _make_holder("a", 0, 200),  # Up
            _make_holder("b", 1, 100),  # Down
            _make_holder("c", 0, 50),  # Up
        ]
        stats = {
            "a": _make_stats(1000),
            "b": _make_stats(500),
            "c": _make_stats(200),
        }
        result = compute_holder_features(holders, stats)

        assert result["sm5_holder_count"] == 3.0
        assert result["sm5_up_concentration"] == pytest.approx(2 / 3)
        # All have PnL: (+1*1000 + -1*500 + +1*200) / (1000+500+200)
        expected_lean = (1000 - 500 + 200) / (1000 + 500 + 200)
        assert result["sm5_pnl_weighted_lean"] == pytest.approx(expected_lean)

    def test_empty_holders(self):
        result = compute_holder_features([], {})
        assert result["sm5_holder_count"] == 0.0
        assert result["sm5_up_concentration"] is None
        assert result["sm5_pnl_weighted_lean"] is None
        assert result["sm5_whale_lean"] is None
        assert result["sm5_verified_lean"] is None
        assert result["sm5_avg_pnl_up"] is None
        assert result["sm5_avg_pnl_down"] is None
        assert result["sm5_pnl_divergence"] is None

    def test_pnl_weighted_lean_positive(self):
        """High-PnL traders betting Up → positive lean."""
        holders = [
            _make_holder("big_up", 0, 100),
            _make_holder("small_down", 1, 100),
        ]
        stats = {
            "big_up": _make_stats(10000),
            "small_down": _make_stats(100),
        }
        result = compute_holder_features(holders, stats)
        assert result["sm5_pnl_weighted_lean"] is not None
        assert result["sm5_pnl_weighted_lean"] > 0.9  # heavily weighted to Up

    def test_pnl_weighted_lean_negative(self):
        """High-PnL traders betting Down → negative lean."""
        holders = [
            _make_holder("small_up", 0, 100),
            _make_holder("big_down", 1, 100),
        ]
        stats = {
            "small_up": _make_stats(100),
            "big_down": _make_stats(10000),
        }
        result = compute_holder_features(holders, stats)
        assert result["sm5_pnl_weighted_lean"] is not None
        assert result["sm5_pnl_weighted_lean"] < -0.9

    def test_pnl_weighted_lean_no_stats(self):
        """No trader stats available → None."""
        holders = [_make_holder("unknown", 0)]
        result = compute_holder_features(holders, {})
        assert result["sm5_pnl_weighted_lean"] is None

    def test_whale_lean_top3(self):
        """Top 3 by amount: 2 Up, 1 Down → lean = +1/3."""
        holders = [
            _make_holder("a", 0, 300),  # Up, biggest
            _make_holder("b", 1, 200),  # Down, 2nd
            _make_holder("c", 0, 100),  # Up, 3rd
            _make_holder("d", 1, 10),  # Down, excluded (not top 3)
        ]
        result = compute_holder_features(holders, {})
        # Top3: a(Up), b(Down), c(Up) → (+1 -1 +1)/3 = 1/3
        assert result["sm5_whale_lean"] == pytest.approx(1 / 3)

    def test_verified_lean(self):
        holders = [
            _make_holder("a", 0),  # Up, verified
            _make_holder("b", 1),  # Down, verified
            _make_holder("c", 0),  # Up, not verified
        ]
        stats = {
            "a": _make_stats(100, verified=True),
            "b": _make_stats(100, verified=True),
            "c": _make_stats(100, verified=False),
        }
        result = compute_holder_features(holders, stats)
        # Only a(+1) and b(-1) are verified → lean = 0
        assert result["sm5_verified_lean"] == pytest.approx(0.0)

    def test_pnl_divergence(self):
        holders = [
            _make_holder("a", 0),  # Up
            _make_holder("b", 1),  # Down
        ]
        stats = {
            "a": _make_stats(1000),
            "b": _make_stats(-500),
        }
        result = compute_holder_features(holders, stats)
        assert result["sm5_avg_pnl_up"] == pytest.approx(1000)
        assert result["sm5_avg_pnl_down"] == pytest.approx(-500)
        assert result["sm5_pnl_divergence"] == pytest.approx(1500)


# ---------------------------------------------------------------
# compute_market_features
# ---------------------------------------------------------------


class TestMarketFeatures:
    def test_basic(self):
        result = compute_market_features(0.55, 0.45, 100.0)
        assert result["sm5_up_price"] == 0.55
        assert result["sm5_volume"] == 100.0

    def test_spread_calculation(self):
        """spread = up_price - (1 - down_price). Fair market: spread ≈ 0."""
        result = compute_market_features(0.55, 0.45, 100.0)
        # 0.55 - (1 - 0.45) = 0.55 - 0.55 = 0.0
        assert result["sm5_spread"] == pytest.approx(0.0)

        # Biased market: spread != 0
        result2 = compute_market_features(0.60, 0.45, 100.0)
        assert result2["sm5_spread"] == pytest.approx(0.05)


# ---------------------------------------------------------------
# compute_evolution_features
# ---------------------------------------------------------------


class TestEvolutionFeatures:
    def test_single_snapshot(self):
        """Single snapshot → all None."""
        snaps = [{"up_price": 0.5, "holder_count": 5.0, "up_concentration": 0.6}]
        result = compute_evolution_features(snaps)
        assert result["sm5_price_momentum"] is None
        assert result["sm5_conviction_change"] is None
        assert result["sm5_holder_velocity"] is None

    def test_multiple_snapshots(self):
        snaps = [
            {"up_price": 0.50, "holder_count": 3.0, "up_concentration": 0.5},
            {"up_price": 0.52, "holder_count": 4.0, "up_concentration": 0.6},
            {"up_price": 0.55, "holder_count": 6.0, "up_concentration": 0.7},
        ]
        result = compute_evolution_features(snaps)
        assert result["sm5_price_momentum"] == pytest.approx(0.05)
        assert result["sm5_conviction_change"] == pytest.approx(0.2)
        assert result["sm5_holder_velocity"] == pytest.approx(3.0)


# ---------------------------------------------------------------
# compute_btc_context_features
# ---------------------------------------------------------------


class TestBtcContextFeatures:
    def _make_klines(self, n: int = 20, base_close: float = 50000.0) -> pd.DataFrame:
        """Generate n 5m klines."""
        timestamps = pd.date_range("2026-02-25 10:00", periods=n, freq="5min", tz="UTC")
        closes = base_close + np.arange(n) * 10  # slight uptrend
        volumes = np.ones(n) * 100.0
        return pd.DataFrame({"timestamp": timestamps, "close": closes, "volume": volumes})

    def test_basic(self):
        df = self._make_klines(20)
        end_time = df["timestamp"].iloc[-1]
        result = compute_btc_context_features(df, end_time)

        assert result["sm5_btc_return_5m"] is not None
        assert result["sm5_btc_return_15m"] is not None
        assert result["sm5_btc_return_1h"] is not None
        assert result["sm5_btc_volatility_5m"] is not None
        assert result["sm5_btc_volume_ratio"] is not None

    def test_empty_klines(self):
        empty = pd.DataFrame(columns=["timestamp", "close", "volume"])
        result = compute_btc_context_features(empty, datetime.now(UTC))
        assert all(v is None for v in result.values())

    def test_none_klines(self):
        result = compute_btc_context_features(None, datetime.now(UTC))
        assert all(v is None for v in result.values())

    def test_volume_ratio_uniform(self):
        """Uniform volume → ratio = 1.0."""
        df = self._make_klines(20)
        end_time = df["timestamp"].iloc[-1]
        result = compute_btc_context_features(df, end_time)
        assert result["sm5_btc_volume_ratio"] == pytest.approx(1.0)


# ---------------------------------------------------------------
# compute_temporal_features_5m
# ---------------------------------------------------------------


class TestTemporalFeatures:
    def test_cyclic_range(self):
        """sin/cos should be in [-1, 1]."""
        for hour in range(24):
            dt = datetime(2026, 2, 25, hour, 0, tzinfo=UTC)
            result = compute_temporal_features_5m(dt)
            assert -1.0 <= result["sm5_hour_sin"] <= 1.0
            assert -1.0 <= result["sm5_hour_cos"] <= 1.0

    def test_midnight_values(self):
        dt = datetime(2026, 2, 25, 0, 0, tzinfo=UTC)
        result = compute_temporal_features_5m(dt)
        assert result["sm5_hour_sin"] == pytest.approx(0.0, abs=1e-10)
        assert result["sm5_hour_cos"] == pytest.approx(1.0)

    def test_6am_values(self):
        dt = datetime(2026, 2, 25, 6, 0, tzinfo=UTC)
        result = compute_temporal_features_5m(dt)
        assert result["sm5_hour_sin"] == pytest.approx(1.0)
        assert result["sm5_hour_cos"] == pytest.approx(0.0, abs=1e-10)


# ---------------------------------------------------------------
# FEATURE_NAMES consistency
# ---------------------------------------------------------------


class TestFeatureNames:
    def test_count(self):
        assert len(FEATURE_NAMES) == 36

    def test_all_prefixed(self):
        for name in FEATURE_NAMES:
            assert name.startswith("sm5_"), f"{name} missing sm5_ prefix"

    def test_no_duplicates(self):
        assert len(FEATURE_NAMES) == len(set(FEATURE_NAMES))

    def test_all_features_covered(self):
        """All compute functions produce features in FEATURE_NAMES."""
        holders = [_make_holder("a", 0)]
        stats = {"a": _make_stats(100)}

        all_feats: dict[str, float | None] = {}
        all_feats.update(compute_holder_features(holders, stats))
        all_feats.update(compute_market_features(0.5, 0.5, 100))
        all_feats.update(
            compute_evolution_features(
                [
                    {"up_price": 0.5, "holder_count": 1, "up_concentration": 1.0},
                    {"up_price": 0.5, "holder_count": 1, "up_concentration": 1.0},
                ]
            )
        )

        klines = pd.DataFrame(
            {
                "timestamp": pd.date_range("2026-01-01", periods=20, freq="5min", tz="UTC"),
                "close": np.ones(20) * 50000,
                "volume": np.ones(20) * 100,
                "taker_buy_volume": np.ones(20) * 60,
                "taker_sell_volume": np.ones(20) * 40,
            }
        )
        dt = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
        all_feats.update(compute_btc_context_features(klines, dt))
        perp_klines = pd.DataFrame(
            {
                "timestamp": pd.date_range("2026-01-01", periods=20, freq="5min", tz="UTC"),
                "close": np.ones(20) * 50010,
                "volume": np.ones(20) * 80,
            }
        )
        all_feats.update(compute_basis_features(klines, perp_klines, dt))
        all_feats.update(compute_taker_volume_features(klines, dt))
        all_feats.update(compute_rolling_taker_imbalance(klines, dt))
        all_feats.update(compute_vwap_deviation(klines, dt))
        oi_df = pd.DataFrame(
            {
                "timestamp": pd.date_range("2025-12-31", periods=100, freq="5min", tz="UTC"),
                "open_interest": np.ones(100) * 1e9,
            }
        )
        all_feats.update(compute_oi_change_features(oi_df, dt))
        all_feats.update(compute_interaction_features(all_feats))
        all_feats.update(compute_temporal_features_5m(dt))

        for name in FEATURE_NAMES:
            assert name in all_feats, f"Feature {name} not produced by any compute function"
