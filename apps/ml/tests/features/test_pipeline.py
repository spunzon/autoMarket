"""Tests for the FeaturePipeline orchestration and scaler."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from src.features.config import FeatureConfig
from src.features.pipeline import FeaturePipeline


def _make_klines_1h(n: int = 200) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    prices = 50000.0 + np.cumsum(rng.normal(10, 50, n))
    volumes = rng.uniform(100, 1000, n)
    buy_vols = volumes * rng.uniform(0.4, 0.6, n)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
            "open": prices - 20,
            "high": prices + 50,
            "low": prices - 50,
            "close": prices,
            "volume": volumes,
            "taker_buy_volume": buy_vols,
            "taker_sell_volume": volumes - buy_vols,
            "num_trades": rng.integers(100, 10000, n),
        }
    )


def _make_klines_5m(n: int = 2500) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    prices = 50000.0 + np.cumsum(rng.normal(1, 10, n))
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


def _make_funding(n: int = 30) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="8h"),
            "funding_rate": rng.normal(0.0001, 0.00005, n),
        }
    )


def _make_polymarket(n: int = 10) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="h"),
            "yes_price": [0.55] * n,
            "no_price": [0.45] * n,
            "volume": [10000.0] * n,
            "spread": [0.02] * n,
        }
    )


class TestComputeFeatures:
    def test_correct_key_count_with_polymarket(self):
        pipe = FeaturePipeline(FeatureConfig(include_polymarket=True))
        ts = datetime(2024, 1, 10, 12, 0, tzinfo=UTC)
        result = pipe.compute_features_for_hour(
            ts, _make_klines_1h(), _make_klines_5m(), _make_funding(), _make_polymarket()
        )
        # 15 price + 14 volume + 10 temporal + 4 regime + 5 polymarket
        # + 5 cross_asset + 9 macro + 3 sentiment + 7 derivatives = 72
        assert len(result) == 72

    def test_no_pm_keys_when_disabled(self):
        pipe = FeaturePipeline(FeatureConfig(include_polymarket=False))
        ts = datetime(2024, 1, 10, 12, 0, tzinfo=UTC)
        result = pipe.compute_features_for_hour(
            ts, _make_klines_1h(), _make_klines_5m(), _make_funding()
        )
        assert not any(k.startswith("pm_") for k in result)
        # 15 price + 14 volume + 10 temporal + 4 regime
        # + 5 cross_asset + 9 macro + 3 sentiment + 7 derivatives = 67
        assert len(result) == 67


class TestFitTransform:
    def test_fit_and_transform_all_float(self):
        pipe = FeaturePipeline(FeatureConfig(include_polymarket=False))

        # Generate multiple feature vectors for fitting
        feature_dicts = []
        for i in range(5):
            ts_i = datetime(2024, 1, 10 + i, 12, 0, tzinfo=UTC)
            feats = pipe.compute_features_for_hour(
                ts_i, _make_klines_1h(), _make_klines_5m(), _make_funding()
            )
            feature_dicts.append(feats)

        pipe.fit(feature_dicts)
        normalized = pipe.transform(feature_dicts[0])

        for key, val in normalized.items():
            assert isinstance(val, float), f"{key} is not float after transform"
            assert not np.isnan(val), f"{key} is NaN after transform"

    def test_transform_without_fit_raises(self):
        pipe = FeaturePipeline()
        with pytest.raises(RuntimeError, match="not fitted"):
            pipe.transform({"return_1h": 0.01})


class TestSerialization:
    def test_serialize_roundtrip(self):
        pipe = FeaturePipeline(FeatureConfig(include_polymarket=False))

        feature_dicts = []
        for i in range(3):
            ts_i = datetime(2024, 1, 10 + i, 12, 0, tzinfo=UTC)
            feats = pipe.compute_features_for_hour(
                ts_i, _make_klines_1h(), _make_klines_5m(), _make_funding()
            )
            feature_dicts.append(feats)

        pipe.fit(feature_dicts)

        # Serialize and deserialize
        data = pipe.serialize()
        restored = FeaturePipeline.deserialize(data)

        # Transform with both should give same result
        orig_result = pipe.transform(feature_dicts[0])
        restored_result = restored.transform(feature_dicts[0])

        for key in orig_result:
            assert abs(orig_result[key] - restored_result[key]) < 1e-10, (
                f"{key} differs after roundtrip"
            )
