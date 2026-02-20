"""Tests for new feature modules: cross_asset, macro, sentiment, derivatives."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from src.features.config import FeatureConfig
from src.features.cross_asset import compute_cross_asset_features
from src.features.derivatives import compute_derivatives_features
from src.features.macro import compute_macro_features
from src.features.sentiment import compute_sentiment_features

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_klines(n: int, start_price: float = 2000.0, symbol: str = "ETHUSDT") -> pd.DataFrame:
    """Create a synthetic hourly klines DataFrame."""
    prices = [start_price + i * 5 for i in range(n + 1)]
    return pd.DataFrame(
        {
            "timestamp": [datetime(2024, 1, 1, tzinfo=UTC) + timedelta(hours=i) for i in range(n)],
            "open": prices[:n],
            "high": [p + 10 for p in prices[:n]],
            "low": [p - 10 for p in prices[:n]],
            "close": prices[1 : n + 1],
            "volume": [1000.0] * n,
            "taker_buy_volume": [500.0] * n,
            "taker_sell_volume": [500.0] * n,
            "num_trades": [100] * n,
        }
    )


CONFIG = FeatureConfig()


# ---------------------------------------------------------------------------
# cross_asset.py
# ---------------------------------------------------------------------------


class TestCrossAssetFeatures:
    def test_returns_none_on_empty_data(self):
        result = compute_cross_asset_features(None, None, CONFIG)
        assert result["eth_return_1h"] is None
        assert result["eth_return_4h"] is None
        assert result["eth_return_24h"] is None
        assert result["eth_volatility_1h"] is None
        assert result["eth_btc_return_diff_1h"] is None

    def test_returns_none_on_single_row(self):
        df = _make_klines(1)
        result = compute_cross_asset_features(df, None, CONFIG)
        assert result["eth_return_1h"] is None

    def test_computes_return_1h(self):
        df = _make_klines(5)
        result = compute_cross_asset_features(df, None, CONFIG)
        assert result["eth_return_1h"] is not None
        assert isinstance(result["eth_return_1h"], float)

    def test_computes_btc_divergence(self):
        df = _make_klines(5)
        btc_ret = 0.01
        result = compute_cross_asset_features(df, btc_ret, CONFIG)
        eth_ret = result["eth_return_1h"]
        diff = result["eth_btc_return_diff_1h"]
        assert diff is not None
        assert abs(diff - (eth_ret - btc_ret)) < 1e-10

    def test_divergence_none_when_no_btc_return(self):
        df = _make_klines(5)
        result = compute_cross_asset_features(df, None, CONFIG)
        assert result["eth_btc_return_diff_1h"] is None

    def test_volatility_requires_13_bars(self):
        df_short = _make_klines(10)
        result_short = compute_cross_asset_features(df_short, None, CONFIG)
        assert result_short["eth_volatility_1h"] is None

        df_long = _make_klines(15)
        result_long = compute_cross_asset_features(df_long, None, CONFIG)
        assert result_long["eth_volatility_1h"] is not None


# ---------------------------------------------------------------------------
# macro.py
# ---------------------------------------------------------------------------


class TestMacroFeatures:
    def test_returns_all_none_on_empty(self):
        result = compute_macro_features(None, CONFIG)
        for key in ["sp500_return_1h", "gold_return_24h", "dxy_volatility_24h"]:
            assert result[key] is None

    def test_computes_sp500_features(self):
        macro_klines = {"ES=F": _make_klines(30, start_price=4800.0)}
        result = compute_macro_features(macro_klines, CONFIG)
        assert result["sp500_return_1h"] is not None
        assert result["sp500_return_24h"] is not None
        assert result["sp500_volatility_24h"] is not None

    def test_missing_symbol_returns_none(self):
        macro_klines = {"ES=F": _make_klines(30, start_price=4800.0)}
        result = compute_macro_features(macro_klines, CONFIG)
        # GC=F and DX-Y.NYB not provided
        assert result["gold_return_1h"] is None
        assert result["dxy_return_1h"] is None

    def test_all_three_symbols(self):
        macro_klines = {
            "ES=F": _make_klines(30, start_price=4800.0),
            "GC=F": _make_klines(30, start_price=1900.0),
            "DX-Y.NYB": _make_klines(30, start_price=103.0),
        }
        result = compute_macro_features(macro_klines, CONFIG)
        for prefix in ["sp500", "gold", "dxy"]:
            assert result[f"{prefix}_return_1h"] is not None
            assert result[f"{prefix}_return_24h"] is not None


# ---------------------------------------------------------------------------
# sentiment.py
# ---------------------------------------------------------------------------


class TestSentimentFeatures:
    def _make_trends(self, n: int, interests: list[int] | None = None) -> pd.DataFrame:
        if interests is None:
            interests = [50 + i for i in range(n)]
        return pd.DataFrame(
            {
                "timestamp": [datetime(2024, 1, d + 1, tzinfo=UTC) for d in range(n)],
                "interest": interests[:n],
            }
        )

    def test_returns_none_on_empty(self):
        result = compute_sentiment_features(None, CONFIG)
        assert result["gt_interest"] is None
        assert result["gt_interest_ma7"] is None
        assert result["gt_interest_zscore"] is None

    def test_returns_latest_interest(self):
        df = self._make_trends(5, [40, 50, 60, 70, 80])
        result = compute_sentiment_features(df, CONFIG)
        assert result["gt_interest"] == 80.0

    def test_zscore_none_with_fewer_than_7_points(self):
        df = self._make_trends(5)
        result = compute_sentiment_features(df, CONFIG)
        assert result["gt_interest_zscore"] is None

    def test_zscore_computed_with_7_points(self):
        df = self._make_trends(10)
        result = compute_sentiment_features(df, CONFIG)
        assert result["gt_interest_ma7"] is not None
        assert result["gt_interest_zscore"] is not None

    def test_zscore_none_when_std_is_zero(self):
        df = self._make_trends(10, [50] * 10)  # constant → std=0
        result = compute_sentiment_features(df, CONFIG)
        assert result["gt_interest_zscore"] is None


# ---------------------------------------------------------------------------
# derivatives.py
# ---------------------------------------------------------------------------


class TestDerivativesFeatures:
    def _make_oi(self, n: int, base: float = 100000.0) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "timestamp": [
                    datetime(2024, 1, 1, tzinfo=UTC) + timedelta(hours=i) for i in range(n)
                ],
                "open_interest": [base + i * 100 for i in range(n)],
                "sum_open_interest_value": [base * 42000 for _ in range(n)],
            }
        )

    def _make_liqs(self, n: int) -> pd.DataFrame:
        ts_now = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
        return pd.DataFrame(
            {
                "timestamp": [ts_now - timedelta(minutes=i * 10) for i in range(n)],
                "side": ["SELL" if i % 2 == 0 else "BUY" for i in range(n)],
                "qty": [0.5] * n,
                "price": [42000.0] * n,
                "notional": [21000.0] * n,
            }
        )

    def test_returns_none_on_empty(self):
        result = compute_derivatives_features(None, None, None, CONFIG)
        assert result["oi_current"] is None
        assert result["liq_volume_1h"] is None

    def test_computes_oi_current(self):
        oi = self._make_oi(5)
        result = compute_derivatives_features(oi, None, None, CONFIG)
        assert result["oi_current"] == 100400.0  # base + 4*100

    def test_computes_oi_change_1h(self):
        oi = self._make_oi(5)
        result = compute_derivatives_features(oi, None, None, CONFIG)
        assert result["oi_change_1h"] is not None
        # last - second_to_last / second_to_last = 100/100300
        expected = 100 / 100300
        assert abs(result["oi_change_1h"] - expected) < 1e-6

    def test_oi_change_none_when_insufficient_data(self):
        oi = self._make_oi(1)
        result = compute_derivatives_features(oi, None, None, CONFIG)
        assert result["oi_change_1h"] is None

    def test_computes_liq_volume_1h(self):
        ts = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
        liqs = self._make_liqs(4)
        result = compute_derivatives_features(None, liqs, ts, CONFIG)
        assert result["liq_volume_1h"] == pytest.approx(4 * 21000.0)
        assert result["liq_count_1h"] == 4

    def test_liq_buy_ratio_correct(self):
        ts = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
        liqs = self._make_liqs(4)  # alternates SELL/BUY: 2 SELL + 2 BUY
        result = compute_derivatives_features(None, liqs, ts, CONFIG)
        # 2 BUY * 21000 / (4 * 21000) = 0.5
        assert result["liq_buy_ratio_1h"] == pytest.approx(0.5)
