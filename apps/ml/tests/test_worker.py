"""Tests for the collector worker — collect_tick logic with mocked deps."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from src.data.schemas import FundingRateData, OHLCVData, OpenInterestData, PolymarketData
from src.workers.collector import collect_tick


def _sample_kline() -> OHLCVData:
    return OHLCVData(
        timestamp=datetime(2024, 1, 1, tzinfo=UTC),
        open=42000.0,
        high=42100.0,
        low=41900.0,
        close=42050.0,
        volume=100.0,
    )


def _sample_funding() -> FundingRateData:
    return FundingRateData(
        timestamp=datetime(2024, 1, 1, tzinfo=UTC),
        funding_rate=0.0001,
    )


def _sample_oi() -> OpenInterestData:
    return OpenInterestData(
        timestamp=datetime(2024, 1, 1, tzinfo=UTC),
        open_interest=50000.0,
        sum_open_interest_value=2_100_000_000.0,
    )


def _sample_polymarket() -> PolymarketData:
    return PolymarketData(
        timestamp=datetime(2024, 1, 1, tzinfo=UTC),
        contract_id="0xabc123",
        yes_price=0.55,
        no_price=0.45,
        volume=1000.0,
        spread=0.02,
        liquidity=5000.0,
    )


# Shared patches used across all tests — skips macro/trends polling
_COMMON_PATCHES = {
    "_should_fetch_macro": False,
    "_should_fetch_trends": False,
}


class TestCollectTick:
    @pytest.mark.asyncio
    async def test_successful_tick(self):
        """Happy path: klines (BTC+ETH), funding, OI, polymarket fetched."""
        mock_session = MagicMock()

        with (
            patch("src.workers.collector.BinanceCollector") as MockCollector,
            patch("src.workers.collector.PolymarketCollector") as MockPolyCollector,
            patch("src.workers.collector.upsert_klines") as mock_upsert_k,
            patch("src.workers.collector.upsert_funding_rates") as mock_upsert_f,
            patch("src.workers.collector.upsert_open_interest") as mock_upsert_oi,
            patch("src.workers.collector.upsert_polymarket") as mock_upsert_p,
            patch("src.workers.collector._report_tick"),
            patch("src.workers.collector._should_fetch_macro", return_value=False),
            patch("src.workers.collector._should_fetch_trends", return_value=False),
            patch("src.workers.collector.SessionLocal", return_value=mock_session),
        ):
            instance = MockCollector.return_value
            instance.fetch_klines = _async_return([_sample_kline()] * 3)
            instance.fetch_funding_rate = _async_return(_sample_funding())
            instance.fetch_open_interest = _async_return(_sample_oi())

            poly_instance = MockPolyCollector.return_value
            poly_instance.fetch_active_btc_markets = _async_return(
                [_sample_polymarket()] * 2
            )

            await collect_tick()

        # BTC 5m + BTC 1h + ETH 5m + ETH 1h = 4 kline upserts
        assert mock_upsert_k.call_count == 4
        mock_upsert_f.assert_called_once()
        mock_upsert_oi.assert_called_once()
        mock_upsert_p.assert_called_once()

    @pytest.mark.asyncio
    async def test_kline_failure_does_not_stop_others(self):
        """If kline fetch fails, funding and polymarket should still run."""
        mock_session = MagicMock()

        with (
            patch("src.workers.collector.BinanceCollector") as MockCollector,
            patch("src.workers.collector.PolymarketCollector") as MockPolyCollector,
            patch("src.workers.collector.upsert_klines") as mock_upsert_k,
            patch("src.workers.collector.upsert_funding_rates") as mock_upsert_f,
            patch("src.workers.collector.upsert_open_interest") as mock_upsert_oi,
            patch("src.workers.collector.upsert_polymarket") as mock_upsert_p,
            patch("src.workers.collector._report_tick"),
            patch("src.workers.collector._should_fetch_macro", return_value=False),
            patch("src.workers.collector._should_fetch_trends", return_value=False),
            patch("src.workers.collector.SessionLocal", return_value=mock_session),
        ):
            instance = MockCollector.return_value
            instance.fetch_klines = _async_raise(RuntimeError("network"))
            instance.fetch_funding_rate = _async_return(_sample_funding())
            instance.fetch_open_interest = _async_return(_sample_oi())

            poly_instance = MockPolyCollector.return_value
            poly_instance.fetch_active_btc_markets = _async_return(
                [_sample_polymarket()] * 2
            )

            await collect_tick()

        mock_upsert_k.assert_not_called()
        mock_upsert_f.assert_called_once()
        mock_upsert_oi.assert_called_once()
        mock_upsert_p.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_failures_handled(self):
        """If all fetches fail, collect_tick should not raise."""
        with (
            patch("src.workers.collector.BinanceCollector") as MockCollector,
            patch("src.workers.collector.PolymarketCollector") as MockPolyCollector,
            patch("src.workers.collector.upsert_klines") as mock_upsert_k,
            patch("src.workers.collector.upsert_funding_rates") as mock_upsert_f,
            patch("src.workers.collector.upsert_open_interest") as mock_upsert_oi,
            patch("src.workers.collector.upsert_polymarket") as mock_upsert_p,
            patch("src.workers.collector._report_tick"),
            patch("src.workers.collector._should_fetch_macro", return_value=False),
            patch("src.workers.collector._should_fetch_trends", return_value=False),
            patch("src.workers.collector.SessionLocal"),
        ):
            instance = MockCollector.return_value
            instance.fetch_klines = _async_raise(RuntimeError("fail"))
            instance.fetch_funding_rate = _async_raise(RuntimeError("fail"))
            instance.fetch_open_interest = _async_raise(RuntimeError("fail"))

            poly_instance = MockPolyCollector.return_value
            poly_instance.fetch_active_btc_markets = _async_raise(RuntimeError("fail"))

            # Should NOT raise
            await collect_tick()

        mock_upsert_k.assert_not_called()
        mock_upsert_f.assert_not_called()
        mock_upsert_oi.assert_not_called()
        mock_upsert_p.assert_not_called()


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
