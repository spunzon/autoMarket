"""Tests for gap detection and health queries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.data.db.health_queries import (
    SourceConfig,
    _align_to_grid,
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
        # NYSE hours: 14:30-21:00 UTC → grid-aligned hours 14-20 = 7 hours
        assert len(result) == 7
        for ts in result:
            assert 14 <= ts.hour < 21

    def test_five_minute_interval(self) -> None:
        since = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 1, 0, 55, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(minutes=5), market_hours_only=False
        )
        assert len(result) == 12  # 0, 5, 10, ..., 55

    def test_misaligned_since_aligns_to_grid(self) -> None:
        """since with arbitrary minutes/seconds/microseconds must snap to grid."""
        since = datetime(2026, 1, 1, 0, 23, 45, 123456, tzinfo=UTC)
        until = datetime(2026, 1, 1, 3, 17, 0, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(hours=1), market_hours_only=False
        )
        # Aligned: since→00:00, until→03:00 → 00:00,01:00,02:00,03:00 = 4
        assert len(result) == 4
        for ts in result:
            assert ts.minute == 0
            assert ts.second == 0
            assert ts.microsecond == 0

    def test_misaligned_5m_aligns_to_grid(self) -> None:
        since = datetime(2026, 1, 1, 0, 3, 22, tzinfo=UTC)
        until = datetime(2026, 1, 1, 0, 18, 59, tzinfo=UTC)
        result = _generate_expected_timestamps(
            since, until, timedelta(minutes=5), market_hours_only=False
        )
        # Aligned: since→00:00, until→00:15 → 00:00,00:05,00:10,00:15 = 4
        assert len(result) == 4
        for ts in result:
            assert ts.minute % 5 == 0
            assert ts.second == 0


class TestAlignToGrid:
    def test_hourly_alignment(self) -> None:
        dt = datetime(2026, 1, 1, 15, 23, 45, 123456, tzinfo=UTC)
        assert _align_to_grid(dt, 3600) == datetime(2026, 1, 1, 15, 0, 0, tzinfo=UTC)

    def test_already_aligned(self) -> None:
        dt = datetime(2026, 1, 1, 15, 0, 0, tzinfo=UTC)
        assert _align_to_grid(dt, 3600) == dt

    def test_8h_alignment(self) -> None:
        dt = datetime(2026, 1, 1, 15, 30, 0, tzinfo=UTC)
        assert _align_to_grid(dt, 28800) == datetime(2026, 1, 1, 8, 0, 0, tzinfo=UTC)

    def test_daily_alignment(self) -> None:
        dt = datetime(2026, 1, 1, 15, 30, 0, tzinfo=UTC)
        assert _align_to_grid(dt, 86400) == datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)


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

    def test_misaligned_existing_timestamps_snapped_to_grid(self) -> None:
        """DB timestamps with arbitrary offsets should be aligned before comparison.

        This covers open_interest/polymarket where collectors may store
        timestamps like 14:03:22 instead of 14:00:00.
        """
        from unittest.mock import patch

        source = SourceConfig(
            "open_interest", timedelta(hours=1), fillable=True, max_backfill_days=30
        )
        since = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 5, 3, 0, tzinfo=UTC)

        # Simulate DB returning offset timestamps (e.g., 3 min after each hour)
        misaligned = {
            datetime(2026, 1, 5, 0, 3, 22, tzinfo=UTC),
            datetime(2026, 1, 5, 1, 2, 44, tzinfo=UTC),
            datetime(2026, 1, 5, 2, 1, 11, tzinfo=UTC),
            datetime(2026, 1, 5, 3, 4, 55, tzinfo=UTC),
        }

        with patch(
            "src.data.db.health_queries._query_existing_timestamps",
            return_value=misaligned,
        ):

            class FakeSession:
                pass

            result = detect_gaps(
                FakeSession(),  # type: ignore[arg-type]
                source,
                since,
                until,
            )
        # All 4 expected hours (0,1,2,3) covered by misaligned data → no gaps
        assert result == []

    def test_query_boundary_extended_for_non_grid_timestamps(self) -> None:
        """Timestamps slightly after aligned_until must still be captured.

        The Polymarket collector stores datetime.now(UTC) (e.g. 13:03:22),
        which falls AFTER the aligned boundary (13:00:00).  The query
        window must extend by one interval so these rows are included.
        """
        from unittest.mock import call, patch

        source = SourceConfig(
            "polymarket", timedelta(hours=1), fillable=False
        )
        # Simulate a health check at 13:45:30 with a 4-hour lookback
        since = datetime(2026, 1, 5, 9, 45, 30, tzinfo=UTC)
        until = datetime(2026, 1, 5, 13, 45, 30, tzinfo=UTC)

        # aligned_since = 09:00, aligned_until = 13:00
        # Expected slots: 09, 10, 11, 12, 13 (5 hours)
        # The collector stored timestamps a few minutes past each hour
        misaligned = {
            datetime(2026, 1, 5, 9, 2, 11, tzinfo=UTC),
            datetime(2026, 1, 5, 10, 3, 5, tzinfo=UTC),
            datetime(2026, 1, 5, 11, 1, 44, tzinfo=UTC),
            datetime(2026, 1, 5, 12, 4, 9, tzinfo=UTC),
            datetime(2026, 1, 5, 13, 3, 22, tzinfo=UTC),  # after aligned_until
        }

        with patch(
            "src.data.db.health_queries._query_existing_timestamps",
            return_value=misaligned,
        ) as mock_query:

            class FakeSession:
                pass

            result = detect_gaps(
                FakeSession(),  # type: ignore[arg-type]
                source,
                since,
                until,
            )

        # The query upper bound must be aligned_until + 1 interval (14:00)
        # so that 13:03:22 is included
        expected_call = call(
            mock_query.call_args[0][0],  # session
            mock_query.call_args[0][1],  # model
            mock_query.call_args[0][2],  # filters
            datetime(2026, 1, 5, 9, 0, tzinfo=UTC),   # aligned_since
            datetime(2026, 1, 5, 14, 0, tzinfo=UTC),  # aligned_until + 1h
        )
        assert mock_query.call_args == expected_call

        # All 5 hours covered → no gaps
        assert result == []

    def test_real_gaps_detected_with_misaligned_timestamps(self) -> None:
        """Verify genuine gaps are still detected after alignment."""
        from unittest.mock import patch

        source = SourceConfig(
            "open_interest", timedelta(hours=1), fillable=True, max_backfill_days=30
        )
        since = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
        until = datetime(2026, 1, 5, 3, 0, tzinfo=UTC)

        # Only hours 0 and 2 have data (misaligned); hours 1 and 3 are missing
        misaligned = {
            datetime(2026, 1, 5, 0, 3, 22, tzinfo=UTC),
            datetime(2026, 1, 5, 2, 1, 11, tzinfo=UTC),
        }

        with patch(
            "src.data.db.health_queries._query_existing_timestamps",
            return_value=misaligned,
        ):

            class FakeSession:
                pass

            result = detect_gaps(
                FakeSession(),  # type: ignore[arg-type]
                source,
                since,
                until,
            )
        assert len(result) == 2
        assert datetime(2026, 1, 5, 1, 0, tzinfo=UTC) in result
        assert datetime(2026, 1, 5, 3, 0, tzinfo=UTC) in result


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
