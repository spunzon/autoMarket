"""Tests for regime feature computation (H-001)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.features.config import FeatureConfig
from src.features.regime import _HMM_AVAILABLE, compute_regime_features

REGIME_KEYS = {
    "regime_low_vol_prob",
    "regime_high_vol_prob",
    "regime_max_prob",
    "regime_transition_prob",
}


@pytest.fixture()
def config():
    return FeatureConfig()


def _make_klines(n: int = 200, trend: str = "mixed") -> pd.DataFrame:
    """Generate synthetic 1h klines with different regime patterns."""
    rng = np.random.default_rng(42)
    base_price = 50000.0
    prices = [base_price]

    for i in range(1, n):
        if trend == "volatile" and i > n // 2:
            ret = rng.normal(0, 0.02)  # 2% hourly vol
        elif trend == "calm":
            ret = rng.normal(0, 0.001)  # 0.1% hourly vol
        else:
            # Mixed: low vol first half, high vol second half
            ret = rng.normal(0, 0.002) if i < n // 2 else rng.normal(0, 0.015)
        prices.append(prices[-1] * (1 + ret))

    prices = np.array(prices)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
            "open": prices * (1 - rng.uniform(0, 0.001, n)),
            "high": prices * (1 + rng.uniform(0, 0.002, n)),
            "low": prices * (1 - rng.uniform(0, 0.002, n)),
            "close": prices,
            "volume": rng.uniform(100, 1000, n),
            "taker_buy_volume": rng.uniform(50, 500, n),
            "taker_sell_volume": rng.uniform(50, 500, n),
            "num_trades": rng.integers(500, 5000, n),
        }
    )


@pytest.mark.skipif(not _HMM_AVAILABLE, reason="hmmlearn not installed")
class TestRegimeFeatures:
    def test_all_4_features_present(self, config):
        result = compute_regime_features(_make_klines(200), config)
        assert set(result.keys()) == REGIME_KEYS

    def test_probabilities_are_valid(self, config):
        result = compute_regime_features(_make_klines(200), config)
        for key in REGIME_KEYS:
            val = result[key]
            assert val is not None, f"{key} is None"
            assert 0.0 <= val <= 1.0, f"{key}={val} not in [0, 1]"

    def test_max_prob_is_max_of_state_probs(self, config):
        result = compute_regime_features(_make_klines(200), config)
        max_prob = result["regime_max_prob"]
        assert max_prob >= result["regime_low_vol_prob"]
        assert max_prob >= result["regime_high_vol_prob"]

    def test_calm_market_has_high_low_vol_prob(self, config):
        """In a calm market, low vol regime should have decent probability."""
        result = compute_regime_features(_make_klines(200, trend="calm"), config)
        # In a very calm market, low_vol_prob should be substantial
        assert result["regime_low_vol_prob"] is not None
        assert result["regime_low_vol_prob"] > 0.1

    def test_volatile_market_produces_valid_probs(self, config):
        """In a volatile market, all regime probs should be valid."""
        result = compute_regime_features(_make_klines(200, trend="volatile"), config)
        for key in REGIME_KEYS:
            val = result[key]
            assert val is not None, f"{key} is None"
            assert 0.0 <= val <= 1.0, f"{key}={val} not in [0, 1]"


class TestRegimeEdgeCases:
    def test_insufficient_data_returns_none(self, config):
        result = compute_regime_features(_make_klines(20), config)
        for key in REGIME_KEYS:
            assert result[key] is None

    def test_empty_dataframe(self, config):
        empty = pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
        result = compute_regime_features(empty, config)
        for key in REGIME_KEYS:
            assert result[key] is None

    def test_constant_prices(self, config):
        """Constant prices → zero returns → HMM may fail gracefully."""
        n = 200
        klines = _make_klines(n)
        klines["close"] = 50000.0  # constant price
        result = compute_regime_features(klines, config)
        # Should return None (degenerate data) or valid probs
        for key in REGIME_KEYS:
            val = result[key]
            assert val is None or 0.0 <= val <= 1.0

    @pytest.mark.skipif(_HMM_AVAILABLE, reason="Test for missing hmmlearn")
    def test_hmm_not_installed_returns_none(self, config):
        result = compute_regime_features(_make_klines(200), config)
        for key in REGIME_KEYS:
            assert result[key] is None
