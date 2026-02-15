"""Tests for temporal feature computation."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from src.features.temporal import compute_temporal_features


class TestCyclicEncoding:
    def test_midnight_sin_cos(self):
        ts = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert abs(result["hour_sin"] - 0.0) < 1e-10
        assert abs(result["hour_cos"] - 1.0) < 1e-10

    def test_6am_sin(self):
        ts = datetime(2024, 1, 1, 6, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert abs(result["hour_sin"] - 1.0) < 1e-10  # sin(pi/2) = 1

    def test_noon_sin_cos(self):
        ts = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert abs(result["hour_sin"] - 0.0) < 1e-10
        assert abs(result["hour_cos"] - (-1.0)) < 1e-10

    def test_monday_dow(self):
        # 2024-01-01 is Monday
        ts = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        expected_sin = math.sin(2 * math.pi * 0 / 7)
        assert abs(result["dow_sin"] - expected_sin) < 1e-10

    def test_friday_dow(self):
        # 2024-01-05 is Friday (weekday=4)
        ts = datetime(2024, 1, 5, 0, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        expected_sin = math.sin(2 * math.pi * 4 / 7)
        assert abs(result["dow_sin"] - expected_sin) < 1e-10


class TestMarketSessions:
    def test_us_market_hours(self):
        # 15:00 UTC is within US market hours (14:30-21:00)
        ts = datetime(2024, 1, 1, 15, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_us_market_hours"] == 1.0

    def test_not_us_market_hours(self):
        # 13:00 UTC is before US market
        ts = datetime(2024, 1, 1, 13, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_us_market_hours"] == 0.0

    def test_europe_market_hours(self):
        ts = datetime(2024, 1, 1, 10, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_europe_market_hours"] == 1.0

    def test_asia_market_hours(self):
        ts = datetime(2024, 1, 1, 3, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_asia_market_hours"] == 1.0

    def test_market_open_hour(self):
        ts = datetime(2024, 1, 1, 14, 30, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_market_open_hour"] == 1.0

    def test_market_close_hour(self):
        ts = datetime(2024, 1, 1, 20, 30, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_market_close_hour"] == 1.0


class TestWeekend:
    def test_saturday_is_weekend(self):
        # 2024-01-06 is Saturday
        ts = datetime(2024, 1, 6, 12, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_weekend"] == 1.0

    def test_sunday_is_weekend(self):
        ts = datetime(2024, 1, 7, 12, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_weekend"] == 1.0

    def test_monday_is_not_weekend(self):
        ts = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert result["is_weekend"] == 0.0


class TestNeverNone:
    def test_all_values_are_float(self):
        ts = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
        result = compute_temporal_features(ts)
        assert len(result) == 10
        for key, val in result.items():
            assert isinstance(val, float), f"{key} is {type(val)}, expected float"
            assert val is not None, f"{key} is None"
