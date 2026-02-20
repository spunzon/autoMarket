"""Tests for gap filler module."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.data.db.health_queries import SourceConfig
from src.data.gap_filler import FillResult, _group_contiguous, fill_gaps


class TestGroupContiguous:
    def test_empty_list(self) -> None:
        assert _group_contiguous([], timedelta(hours=1)) == []

    def test_single_gap(self) -> None:
        ts = [datetime(2026, 1, 1, 10, 0, tzinfo=UTC)]
        result = _group_contiguous(ts, timedelta(hours=1))
        assert len(result) == 1
        assert result[0] == (ts[0], ts[0])

    def test_contiguous_range(self) -> None:
        ts = [
            datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 11, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        ]
        result = _group_contiguous(ts, timedelta(hours=1))
        assert len(result) == 1
        assert result[0] == (ts[0], ts[2])

    def test_two_separate_ranges(self) -> None:
        ts = [
            datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 11, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 15, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 16, 0, tzinfo=UTC),
        ]
        result = _group_contiguous(ts, timedelta(hours=1))
        assert len(result) == 2
        assert result[0] == (ts[0], ts[2])
        assert result[1] == (ts[3], ts[4])

    def test_five_minute_interval(self) -> None:
        ts = [
            datetime(2026, 1, 1, 10, 0, tzinfo=UTC),
            datetime(2026, 1, 1, 10, 5, tzinfo=UTC),
            datetime(2026, 1, 1, 10, 10, tzinfo=UTC),
            datetime(2026, 1, 1, 10, 30, tzinfo=UTC),
        ]
        result = _group_contiguous(ts, timedelta(minutes=5))
        assert len(result) == 2


class TestFillGaps:
    @pytest.mark.asyncio
    async def test_unfillable_source_returns_empty(self) -> None:
        source = SourceConfig("polymarket", timedelta(hours=1), fillable=False)
        gaps = [datetime(2026, 1, 1, 10, 0, tzinfo=UTC)]
        result = await fill_gaps(source, gaps)
        assert result.attempted == 0
        assert result.filled == 0

    @pytest.mark.asyncio
    async def test_empty_gaps_returns_empty(self) -> None:
        source = SourceConfig("btc_klines_1h", timedelta(hours=1), fillable=True)
        result = await fill_gaps(source, [])
        assert result.attempted == 0

    @pytest.mark.asyncio
    async def test_max_backfill_days_filters_old_gaps(self) -> None:
        source = SourceConfig(
            "open_interest", timedelta(hours=1), fillable=True, max_backfill_days=30
        )
        # Gap 60 days ago — should be filtered
        old_gap = datetime.now(UTC) - timedelta(days=60)
        result = await fill_gaps(source, [old_gap])
        assert result.attempted == 0


class TestFillResult:
    def test_default_values(self) -> None:
        r = FillResult(source="test")
        assert r.attempted == 0
        assert r.filled == 0
        assert r.failed == 0
        assert r.errors == []
