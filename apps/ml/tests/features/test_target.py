"""Tests for target computation."""

from __future__ import annotations

import pandas as pd

from src.features.target import compute_target


def _make_klines(closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=len(closes), freq="h"),
            "close": closes,
        }
    )


class TestTarget:
    def test_up_returns_1(self):
        klines = _make_klines([100.0, 101.0, 102.0])
        assert compute_target(klines, 0) == 1

    def test_down_returns_0(self):
        klines = _make_klines([102.0, 101.0, 100.0])
        assert compute_target(klines, 0) == 0

    def test_equal_returns_none(self):
        klines = _make_klines([100.0, 100.0, 100.0])
        assert compute_target(klines, 0) is None

    def test_out_of_bounds_last_index(self):
        klines = _make_klines([100.0, 101.0])
        # Index 1 is the last, no next bar
        assert compute_target(klines, 1) is None

    def test_negative_index(self):
        klines = _make_klines([100.0, 101.0])
        assert compute_target(klines, -1) is None

    def test_middle_of_series(self):
        klines = _make_klines([100.0, 99.0, 101.0, 98.0])
        assert compute_target(klines, 1) == 1  # 99 -> 101
        assert compute_target(klines, 2) == 0  # 101 -> 98
