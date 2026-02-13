"""Tests for the collector worker — collect_tick logic with mocked deps."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.data.schemas import FundingRateData, OHLCVData
from src.workers.collector import collect_tick


def _sample_kline() -> OHLCVData:
    return OHLCVData(
        timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
        open=42000.0,
        high=42100.0,
        low=41900.0,
        close=42050.0,
        volume=100.0,
    )


def _sample_funding() -> FundingRateData:
    return FundingRateData(
        timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
        funding_rate=0.0001,
    )


class TestCollectTick:
    @pytest.mark.asyncio
    async def test_successful_tick(self):
        """Happy path: klines and funding fetched and upserted."""
        mock_session = MagicMock()

        with (
            patch(
                "src.workers.collector.BinanceCollector"
            ) as MockCollector,
            patch(
                "src.workers.collector.upsert_klines", return_value=3
            ) as mock_upsert_k,
            patch(
                "src.workers.collector.upsert_funding_rates", return_value=1
            ) as mock_upsert_f,
            patch(
                "src.workers.collector.SessionLocal", return_value=mock_session
            ),
        ):
            instance = MockCollector.return_value
            instance.fetch_klines = MagicMock(
                return_value=[_sample_kline()] * 3
            )
            # Make fetch_klines awaitable
            instance.fetch_klines = _async_return([_sample_kline()] * 3)
            instance.fetch_funding_rate = _async_return(_sample_funding())

            await collect_tick()

        mock_upsert_k.assert_called_once()
        mock_upsert_f.assert_called_once()
        assert mock_session.close.call_count == 2

    @pytest.mark.asyncio
    async def test_kline_failure_does_not_stop_funding(self):
        """If kline fetch fails, funding collection should still run."""
        mock_session = MagicMock()

        with (
            patch(
                "src.workers.collector.BinanceCollector"
            ) as MockCollector,
            patch(
                "src.workers.collector.upsert_klines"
            ) as mock_upsert_k,
            patch(
                "src.workers.collector.upsert_funding_rates", return_value=1
            ) as mock_upsert_f,
            patch(
                "src.workers.collector.SessionLocal", return_value=mock_session
            ),
        ):
            instance = MockCollector.return_value
            instance.fetch_klines = _async_raise(RuntimeError("network"))
            instance.fetch_funding_rate = _async_return(_sample_funding())

            await collect_tick()

        # Klines upsert was never called because fetch failed
        mock_upsert_k.assert_not_called()
        # But funding upsert ran fine
        mock_upsert_f.assert_called_once()

    @pytest.mark.asyncio
    async def test_both_failures_handled(self):
        """If both fetches fail, collect_tick should not raise."""
        with (
            patch(
                "src.workers.collector.BinanceCollector"
            ) as MockCollector,
            patch("src.workers.collector.upsert_klines") as mock_upsert_k,
            patch("src.workers.collector.upsert_funding_rates") as mock_upsert_f,
            patch("src.workers.collector.SessionLocal"),
        ):
            instance = MockCollector.return_value
            instance.fetch_klines = _async_raise(RuntimeError("fail"))
            instance.fetch_funding_rate = _async_raise(RuntimeError("fail"))

            # Should NOT raise
            await collect_tick()

        mock_upsert_k.assert_not_called()
        mock_upsert_f.assert_not_called()


# ---------------------------------------------------------------------------
# Helpers for making awaitable mocks
# ---------------------------------------------------------------------------


def _async_return(value):
    """Create an async function that returns a fixed value."""

    async def _inner(*args, **kwargs):
        return value

    return _inner


def _async_raise(exc):
    """Create an async function that raises an exception."""

    async def _inner(*args, **kwargs):
        raise exc

    return _inner
