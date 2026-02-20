"""Tests for gap detection and health queries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.data.db.health_queries import (
    SourceConfig,
    _generate_expected_timestamps,
    detect_gaps,
)


class TestGenerateExpectedTimestamps:
    def test_hourly_generates_correct_count(self) -> None:
        since = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 1, 23, 0, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(hours=1), market_hours_only=False
        )
        assert len(result) == 24

    def test_market_hours_only_excludes_weekends(self) -> None:
        # 2026-01-03 is a Saturday, 2026-01-04 is a Sunday
        since = datetime(2026, 1, 3, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 4, 23, 0, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(hours=1), market_hours_only=True
        )
        assert len(result) == 0

    def test_market_hours_only_filters_hours(self) -> None:
        # 2026-01-05 is a Monday
        since = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 5, 23, 0, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(hours=1), market_hours_only=True
        )
        # CME hours: 14:00-22:00 UTC (hours 14,15,...,22 = 9 hours)
        assert len(result) == 9
        for ts in result:
            assert 14 <= ts.hour < 23

    def test_five_minute_interval(self) -> None:
        since = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 1, 0, 55, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(minutes=5), market_hours_only=False
        )
        assert len(result) == 12  # 0, 5, 10, ..., 55


class TestDetectGaps:
    """Test detect_gaps with a mock session."""

    def test_returns_empty_for_unknown_source(self) -> None:
        source = SourceConfig("unknown_source", timedelta(hours=1), fillable=False)

        class FakeSession:
            pass

        result = detect_gaps(
            FakeSession(),  # type: ignore[arg-type]
            source,
            datetime(2026, 1, 1, tzinfo=UTC),
            datetime(2026, 1, 2, tzinfo=UTC),
        )
        assert result == []


class TestSourceConfig:
    def test_all_sources_have_valid_interval(self) -> None:
        from src.data.db.health_queries import ALL_SOURCES

        for source in ALL_SOURCES:
            assert source.expected_interval.total_seconds() > 0
            assert isinstance(source.fillable, bool)

    def test_source_names_unique(self) -> None:
        from src.data.db.health_queries import ALL_SOURCES

        names = [s.name for s in ALL_SOURCES]
        assert len(names) == len(set(names))

    def test_source_names_in_query_map(self) -> None:
        from src.data.db.health_queries import ALL_SOURCES, _SOURCE_QUERY_MAP  # noqa: I001

        for source in ALL_SOURCES:
            assert source.name in _SOURCE_QUERY_MAP, f"{source.name} not in query map"
