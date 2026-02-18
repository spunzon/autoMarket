"""Tests for price feature computation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.features.config import FeatureConfig
from src.features.price import compute_price_features


@pytest.fixture()
def config():
    return FeatureConfig()


def _make_klines_1h(n: int = 200, base_price: float = 50000.0) -> pd.DataFrame:
    """Generate n hourly klines with slight upward drift."""
    rng = np.random.default_rng(42)
    prices = base_price + np.cumsum(rng.normal(10, 50, n))
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
            "open": prices - 20,
            "high": prices + 50,
            "low": prices - 50,
            "close": prices,
            "volume": rng.uniform(100, 1000, n),
            "taker_buy_volume": rng.uniform(50, 500, n),
            "taker_sell_volume": rng.uniform(50, 500, n),
            "num_trades": rng.integers(100, 10000, n),
        }
    )


def _make_klines_5m(n: int = 2500, base_price: float = 50000.0) -> pd.DataFrame:
    """Generate n 5-minute klines."""
    rng = np.random.default_rng(42)
    prices = base_price + np.cumsum(rng.normal(1, 10, n))
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="5min"),
            "open": prices - 5,
            "high": prices + 10,
            "low": prices - 10,
            "close": prices,
            "volume": rng.uniform(10, 100, n),
        }
    )


class TestPriceFeaturesValid:
    """With sufficient data, all 15 features should be present."""

    def test_all_15_features_present(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)

        expected_keys = {
            "return_1h",
            "return_4h",
            "return_12h",
            "return_24h",
            "return_7d",
            "volatility_1h",
            "volatility_4h",
            "volatility_24h",
            "volatility_ratio",
            "distance_to_high_24h",
            "distance_to_low_24h",
            "range_position_24h",
            "sma_ratio_20",
            "sma_ratio_50",
            "ema_crossover",
        }
        assert set(result.keys()) == expected_keys

    def test_all_features_are_numeric(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)

        for key, val in result.items():
            assert isinstance(val, float), f"{key} is not float: {type(val)}"

    def test_returns_are_log_returns(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)

        # Log returns should be small for typical price changes
        for name in ["return_1h", "return_4h", "return_12h"]:
            assert abs(result[name]) < 1.0, f"{name} unreasonably large: {result[name]}"

    def test_distance_to_high_nonpositive(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)
        assert result["distance_to_high_24h"] <= 0

    def test_distance_to_low_nonnegative(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)
        assert result["distance_to_low_24h"] >= 0

    def test_range_position_between_0_and_1(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)
        assert 0.0 <= result["range_position_24h"] <= 1.0


class TestPriceFeaturesInsufficientHistory:
    """With too little data, features should gracefully return None."""

    def test_short_1h_returns_none_for_long_windows(self, config):
        klines_1h = _make_klines_1h(2)  # Only 2 bars: enough for 1h but not 4h+
        klines_5m = _make_klines_5m(10)
        result = compute_price_features(klines_1h, klines_5m, config)

        # 2 bars is enough for return_1h (window=1) but not for longer windows
        assert result["return_1h"] is not None
        assert result["return_4h"] is None
        assert result["return_7d"] is None

    def test_short_5m_returns_none_for_volatility(self, config):
        klines_1h = _make_klines_1h(200)
        klines_5m = _make_klines_5m(5)  # Not enough for any vol window
        result = compute_price_features(klines_1h, klines_5m, config)

        assert result["volatility_1h"] is None
        assert result["volatility_4h"] is None


class TestPriceFeaturesEdgeCases:
    """Edge cases: zero range, constant prices."""

    def test_constant_prices_zero_returns(self, config):
        n = 200
        klines_1h = pd.DataFrame(
            {
                "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
                "open": [50000.0] * n,
                "high": [50000.0] * n,
                "low": [50000.0] * n,
                "close": [50000.0] * n,
                "volume": [100.0] * n,
            }
        )
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)

        assert result["return_1h"] == 0.0
        assert result["return_24h"] == 0.0

    def test_zero_range_returns_none_position(self, config):
        """When high == low over 24h, range_position should be None."""
        n = 200
        klines_1h = pd.DataFrame(
            {
                "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
                "open": [50000.0] * n,
                "high": [50000.0] * n,
                "low": [50000.0] * n,
                "close": [50000.0] * n,
                "volume": [100.0] * n,
            }
        )
        klines_5m = _make_klines_5m(2500)
        result = compute_price_features(klines_1h, klines_5m, config)

        assert result["range_position_24h"] is None
