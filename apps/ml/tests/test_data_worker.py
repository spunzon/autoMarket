"""Tests for the data worker module."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.data.gap_filler import FillResult


class TestDailyHealthCheck:
    @pytest.mark.asyncio
    async def test_calls_all_sources(self) -> None:
        """Verify health check processes all sources and upserts health status."""
        from src.workers.data_worker import daily_health_check

        with (
            patch("src.workers.data_worker.detect_gaps", return_value=[]),
            patch(
                "src.workers.data_worker.get_source_stats",
                return_value={
                    "total_records": 100,
                    "last_data_at": datetime.now(UTC),
                    "first_data_at": datetime.now(UTC) - timedelta(days=30),
                },
            ),
            patch("src.workers.data_worker.upsert_data_health") as mock_upsert,
            patch("src.workers.data_worker.SessionLocal") as mock_session_cls,
            patch(
                "src.workers.data_worker._compute_pending_features",
                new_callable=AsyncMock,
                return_value=0,
            ),
        ):
            mock_session = MagicMock()
            mock_session_cls.return_value = mock_session

            await daily_health_check()

            # Should have been called for each source (10 total)
            assert mock_upsert.call_count == 10

    @pytest.mark.asyncio
    async def test_fills_gaps_when_detected(self) -> None:
        """Verify gap filler is called when gaps are detected."""
        from src.workers.data_worker import daily_health_check

        gaps = [datetime(2026, 1, 1, 10, 0, tzinfo=UTC)]
        fill_result = FillResult(source="btc_klines_1h", attempted=1, filled=1)

        with (
            patch("src.workers.data_worker.detect_gaps", return_value=gaps),
            patch(
                "src.workers.data_worker.get_source_stats",
                return_value={
                    "total_records": 100,
                    "last_data_at": datetime.now(UTC),
                    "first_data_at": datetime.now(UTC) - timedelta(days=30),
                },
            ),
            patch("src.workers.data_worker.upsert_data_health"),
            patch("src.workers.data_worker.SessionLocal") as mock_session_cls,
            patch(
                "src.workers.data_worker.fill_gaps",
                new_callable=AsyncMock,
                return_value=fill_result,
            ) as mock_fill,
            patch(
                "src.workers.data_worker._compute_pending_features",
                new_callable=AsyncMock,
                return_value=0,
            ),
        ):
            mock_session = MagicMock()
            mock_session_cls.return_value = mock_session

            await daily_health_check()

            # fill_gaps should be called for fillable sources with gaps
            assert mock_fill.call_count > 0
