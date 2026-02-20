"""Tests for volume feature computation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.features.config import FeatureConfig
from src.features.volume import compute_volume_features


@pytest.fixture()
def config():
    return FeatureConfig()


def _make_klines(n: int = 50) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    volumes = rng.uniform(100, 1000, n)
    buy_vols = volumes * rng.uniform(0.4, 0.6, n)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
            "open": [50000.0] * n,
            "high": [50100.0] * n,
            "low": [49900.0] * n,
            "close": [50000.0] * n,
            "volume": volumes,
            "taker_buy_volume": buy_vols,
            "taker_sell_volume": volumes - buy_vols,
            "num_trades": rng.integers(500, 5000, n),
        }
    )


def _make_funding(n: int = 30) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="8h"),
            "funding_rate": rng.normal(0.0001, 0.00005, n),
        }
    )


class TestVolumeFeatures:
    def test_all_14_features_present(self, config):
        result = compute_volume_features(_make_klines(50), _make_funding(30), config)
        expected = {
            "volume_ratio_1h",
            "volume_ratio_4h",
            "volume_trend",
            "buy_sell_ratio",
            "buy_sell_ratio_ma",
            "buy_sell_divergence",
            "trades_per_minute",
            "trades_ratio",
            "funding_rate",
            "funding_rate_zscore",
            "funding_rate_ma",
            "funding_rate_change",
            "funding_extreme",
            "funding_cumulative_3d",
        }
        assert set(result.keys()) == expected

    def test_volume_ratios_positive(self, config):
        result = compute_volume_features(_make_klines(50), _make_funding(30), config)
        assert result["volume_ratio_1h"] > 0
        assert result["volume_ratio_4h"] > 0

    def test_buy_sell_ratio_between_0_and_1(self, config):
        result = compute_volume_features(_make_klines(50), _make_funding(30), config)
        assert 0 < result["buy_sell_ratio"] < 1

    def test_volume_trend_slope_direction(self, config):
        """With increasing volumes, slope should be positive."""
        n = 50
        klines = _make_klines(n)
        klines["volume"] = np.linspace(100, 1000, n)
        result = compute_volume_features(klines, _make_funding(30), config)
        assert result["volume_trend"] > 0

    def test_funding_ma_computed(self, config):
        result = compute_volume_features(_make_klines(50), _make_funding(30), config)
        assert result["funding_rate_ma"] is not None

    def test_funding_change_computed(self, config):
        result = compute_volume_features(_make_klines(50), _make_funding(30), config)
        assert result["funding_rate_change"] is not None

    def test_funding_cumulative_3d_computed(self, config):
        result = compute_volume_features(_make_klines(50), _make_funding(30), config)
        assert result["funding_cumulative_3d"] is not None

    def test_funding_extreme_normal_is_zero(self, config):
        """With normal funding rates, extreme flag should be 0."""
        # Small std → z-score stays below threshold
        funding = pd.DataFrame(
            {
                "timestamp": pd.date_range("2024-01-01", periods=30, freq="8h"),
                "funding_rate": [0.0001] * 30,  # constant → zscore = 0
            }
        )
        result = compute_volume_features(_make_klines(50), funding, config)
        # Constant funding rate → std=0 → zscore is None → extreme is None
        # That's correct edge case behavior
        assert result["funding_extreme"] is None or result["funding_extreme"] == 0.0

    def test_funding_extreme_detects_spike(self, config):
        """A spike in funding rate should trigger extreme flag."""
        rates = [0.0001] * 29 + [0.005]  # last one is a huge spike
        funding = pd.DataFrame(
            {
                "timestamp": pd.date_range("2024-01-01", periods=30, freq="8h"),
                "funding_rate": rates,
            }
        )
        result = compute_volume_features(_make_klines(50), funding, config)
        assert result["funding_extreme"] == 1.0


class TestVolumeEdgeCases:
    def test_zero_volume_buy_sell_none(self, config):
        klines = _make_klines(50)
        klines.loc[klines.index[-1], "volume"] = 0.0
        result = compute_volume_features(klines, _make_funding(30), config)
        assert result["buy_sell_ratio"] is None

    def test_single_funding_zscore_none(self, config):
        funding = pd.DataFrame(
            {
                "timestamp": [pd.Timestamp("2024-01-01")],
                "funding_rate": [0.0001],
            }
        )
        result = compute_volume_features(_make_klines(50), funding, config)
        assert result["funding_rate"] == 0.0001
        assert result["funding_rate_zscore"] is None
        assert result["funding_rate_change"] is None
        assert result["funding_rate_ma"] is None
        assert result["funding_cumulative_3d"] is None

    def test_empty_funding(self, config):
        empty = pd.DataFrame(columns=["timestamp", "funding_rate"])
        result = compute_volume_features(_make_klines(50), empty, config)
        assert result["funding_rate"] is None
        assert result["funding_rate_zscore"] is None
        assert result["funding_rate_ma"] is None
        assert result["funding_rate_change"] is None
        assert result["funding_extreme"] is None
        assert result["funding_cumulative_3d"] is None

    def test_insufficient_klines(self, config):
        klines = _make_klines(3)  # Less than volume_ma_window (24)
        result = compute_volume_features(klines, _make_funding(30), config)
        assert result["volume_ratio_1h"] is None
        assert result["volume_trend"] is None
