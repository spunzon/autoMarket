"""Tests for Polymarket feature computation."""

from __future__ import annotations

import pandas as pd
import pytest

from src.features.config import FeatureConfig
from src.features.polymarket_features import compute_polymarket_features


@pytest.fixture()
def config():
    return FeatureConfig()


def _make_poly_data(n: int = 10) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
            "yes_price": [0.50 + i * 0.01 for i in range(n)],
            "no_price": [0.50 - i * 0.01 for i in range(n)],
            "volume": [10000.0 + i * 100 for i in range(n)],
            "spread": [0.02] * n,
        }
    )


class TestPolymarketFeatures:
    def test_none_input_all_none(self, config):
        result = compute_polymarket_features(None, config)
        assert all(v is None for v in result.values())
        assert len(result) == 5

    def test_empty_df_all_none(self, config):
        empty = pd.DataFrame(columns=["timestamp", "yes_price", "no_price", "volume", "spread"])
        result = compute_polymarket_features(empty, config)
        assert all(v is None for v in result.values())

    def test_valid_data_computed(self, config):
        result = compute_polymarket_features(_make_poly_data(10), config)
        assert result["pm_market_price"] is not None
        assert result["pm_spread"] is not None
        assert result["pm_volume_24h"] is not None
        assert result["pm_market_vs_naive"] is not None
        assert result["pm_price_momentum"] is not None

    def test_market_price_matches_latest(self, config):
        data = _make_poly_data(10)
        result = compute_polymarket_features(data, config)
        assert result["pm_market_price"] == float(data["yes_price"].iloc[-1])

    def test_market_vs_naive(self, config):
        data = _make_poly_data(10)
        result = compute_polymarket_features(data, config)
        expected = float(data["yes_price"].iloc[-1]) - 0.5
        assert abs(result["pm_market_vs_naive"] - expected) < 1e-10

    def test_fewer_than_4_points_momentum_none(self, config):
        data = _make_poly_data(3)
        result = compute_polymarket_features(data, config)
        assert result["pm_price_momentum"] is None
        # Other features should still work
        assert result["pm_market_price"] is not None

    def test_momentum_direction(self, config):
        """With increasing prices, momentum should be positive."""
        data = _make_poly_data(10)
        result = compute_polymarket_features(data, config)
        assert result["pm_price_momentum"] > 0
