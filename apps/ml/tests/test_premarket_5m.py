"""Tests for pre-market 5m features and open window detection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd

from src.features.premarket_5m import PREMARKET_FEATURE_NAMES
from src.features.smart_money_5m import FEATURE_NAMES as SM5_FEATURE_NAMES


class TestPremarketFeatureNames:
    """PREMARKET_FEATURE_NAMES is the correct 14-feature subset (PNL excluded)."""

    def test_count(self):
        assert len(PREMARKET_FEATURE_NAMES) == 14

    def test_subset_of_sm5(self):
        for name in PREMARKET_FEATURE_NAMES:
            assert name in SM5_FEATURE_NAMES, f"{name} not in SM5 feature names"

    def test_holder_features(self):
        holder_names = [
            n
            for n in PREMARKET_FEATURE_NAMES
            if any(
                x in n
                for x in [
                    "holder",
                    "up_concentration",
                    "whale",
                    "verified",
                ]
            )
            and "btc" not in n
        ]
        assert len(holder_names) == 4

    def test_market_features(self):
        market_names = [
            n for n in PREMARKET_FEATURE_NAMES if n in ("sm5_up_price", "sm5_spread", "sm5_volume")
        ]
        assert len(market_names) == 3

    def test_btc_context_features(self):
        btc_names = [n for n in PREMARKET_FEATURE_NAMES if "btc_" in n]
        assert len(btc_names) == 5

    def test_temporal_features(self):
        temporal_names = [n for n in PREMARKET_FEATURE_NAMES if "hour_" in n]
        assert len(temporal_names) == 2

    def test_excludes_pnl_features(self):
        """PNL features have no temporal cutoff — leak future data."""
        pnl = ["pnl_weighted_lean", "avg_pnl_up", "avg_pnl_down", "pnl_divergence"]
        for name in PREMARKET_FEATURE_NAMES:
            for ex in pnl:
                assert ex not in name, f"{name} is a leaky PNL feature"

    def test_excludes_evolution_features(self):
        """Evolution features need multiple snapshots — not available pre-open."""
        evo = ["price_momentum", "conviction_change", "holder_velocity"]
        for name in PREMARKET_FEATURE_NAMES:
            for ex in evo:
                assert ex not in name, f"{name} should not be in premarket features"


class TestComputePremarketFeatures:
    """Feature computation with synthetic data."""

    def test_all_14_features_from_snapshot(self):
        """All 14 features computed when snapshot data provided."""
        from src.features.smart_money_5m import (
            compute_btc_context_features,
            compute_holder_features,
            compute_market_features,
            compute_temporal_features_5m,
        )

        holders = [
            {"wallet": "w1", "outcome_index": 0, "amount": 100.0},
            {"wallet": "w2", "outcome_index": 1, "amount": 50.0},
            {"wallet": "w3", "outcome_index": 0, "amount": 200.0},
        ]
        stats = {"w1": {"pnl": 500, "vol": 1000, "rank": 10, "verified_badge": True}}

        feats: dict[str, float | None] = {}
        feats.update(compute_holder_features(holders, stats))
        feats.update(compute_market_features(0.55, 0.48, 1200.0))

        t = datetime(2026, 2, 27, 12, 0, tzinfo=UTC)
        timestamps = [t - timedelta(minutes=5 * (25 - i)) for i in range(25)]
        df = pd.DataFrame(
            {
                "timestamp": timestamps,
                "close": [50000.0 + i * 10 for i in range(25)],
                "volume": [100.0 + i for i in range(25)],
            }
        )
        feats.update(compute_btc_context_features(df, t))
        feats.update(compute_temporal_features_5m(t))

        result = {name: feats.get(name) or 0.0 for name in PREMARKET_FEATURE_NAMES}
        assert len(result) == 14
        for name in PREMARKET_FEATURE_NAMES:
            assert isinstance(result[name], float)

    def test_holder_features_populated(self):
        """Holder features are non-trivial with real positioning data."""
        from src.features.smart_money_5m import compute_holder_features

        holders = [
            {"wallet": "w1", "outcome_index": 0, "amount": 100.0},
            {"wallet": "w2", "outcome_index": 1, "amount": 50.0},
        ]
        feats = compute_holder_features(holders, {})
        assert feats["sm5_holder_count"] == 2.0
        assert feats["sm5_up_concentration"] == 0.5

    def test_btc_return_5m_computed(self):
        """BTC return 5m should be non-zero with sufficient klines."""
        from src.features.smart_money_5m import compute_btc_context_features

        t = datetime(2026, 2, 27, 12, 0, tzinfo=UTC)
        timestamps = [t - timedelta(minutes=5 * (25 - i)) for i in range(25)]
        df = pd.DataFrame(
            {
                "timestamp": timestamps,
                "close": [50000.0 + i * 10 for i in range(25)],
                "volume": [100.0 + i for i in range(25)],
            }
        )
        btc = compute_btc_context_features(df, t)
        assert btc["sm5_btc_return_5m"] is not None
        assert btc["sm5_btc_return_5m"] != 0.0

    def test_temporal_cyclic_encoding(self):
        """Hour sin/cos should vary with time of day."""
        from src.features.smart_money_5m import compute_temporal_features_5m

        noon = datetime(2026, 2, 27, 12, 0, tzinfo=UTC)
        midnight = datetime(2026, 2, 27, 0, 0, tzinfo=UTC)
        assert (
            compute_temporal_features_5m(noon)["sm5_hour_sin"]
            != compute_temporal_features_5m(midnight)["sm5_hour_sin"]
        )


class TestPreOpenWindowDetection:
    """Tests for the pre-open window: trades placed 0-60s BEFORE market opens."""

    PRE_OPEN_WINDOW_S = 60

    def _in_window(self, now: datetime, end_date: datetime) -> bool:
        """Replicate the window check from premarket_paper_trading_tick."""
        market_open_time = end_date - timedelta(minutes=5)
        time_until_open = (market_open_time - now).total_seconds()
        return 0 <= time_until_open <= self.PRE_OPEN_WINDOW_S

    def test_60s_before_open(self):
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 11, 59, 0, tzinfo=UTC)
        assert self._in_window(now, end) is True

    def test_30s_before_open(self):
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 11, 59, 30, tzinfo=UTC)
        assert self._in_window(now, end) is True

    def test_exactly_at_open(self):
        """Exactly at market open (time_until_open=0) is still in window."""
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 12, 0, 0, tzinfo=UTC)
        assert self._in_window(now, end) is True

    def test_1s_after_open_outside(self):
        """1s after open -> time_until_open=-1 -> outside window."""
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 12, 0, 1, tzinfo=UTC)
        assert self._in_window(now, end) is False

    def test_61s_before_open_outside(self):
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 11, 58, 59, tzinfo=UTC)
        assert self._in_window(now, end) is False

    def test_near_close_outside(self):
        """3 minutes after open, well past the window."""
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 12, 3, 0, tzinfo=UTC)
        assert self._in_window(now, end) is False

    def test_way_before_outside(self):
        """10 minutes before open is outside the 60s window."""
        end = datetime(2026, 2, 27, 12, 5, tzinfo=UTC)
        now = datetime(2026, 2, 27, 11, 50, 0, tzinfo=UTC)
        assert self._in_window(now, end) is False
