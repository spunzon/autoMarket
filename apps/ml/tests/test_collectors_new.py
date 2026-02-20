"""Tests for new collectors: Binance OI/liquidations, Yahoo Finance, Google Trends."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import httpx
import pandas as pd
import pytest

from src.data.collectors.binance import BinanceCollector
from src.data.collectors.yahoo import YahooCollector, _parse_df_to_ohlcv
from src.data.schemas import LiquidationData, OHLCVData, OpenInterestData


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


# ---------------------------------------------------------------------------
# BinanceCollector — Open Interest
# ---------------------------------------------------------------------------


SAMPLE_OI = {
    "openInterest": "123456.78",
    "symbol": "BTCUSDT",
    "time": 1704067200000,
}

SAMPLE_OI_HIST = [
    {
        "timestamp": "1704067200000",
        "sumOpenInterest": "120000.00",
        "sumOpenInterestValue": "5040000000.00",
    },
    {
        "timestamp": "1704070800000",
        "sumOpenInterest": "121000.00",
        "sumOpenInterestValue": "5082000000.00",
    },
]

SAMPLE_LIQUIDATIONS = [
    {
        "symbol": "BTCUSDT",
        "side": "SELL",
        "type": "LIMIT",
        "timeInForce": "IOC",
        "origQty": "1.000",
        "price": "42000.00",
        "averagePrice": "41950.00",
        "orderStatus": "FILLED",
        "lastFilledQty": "1.000",
        "accumulatedQty": "1.000",
        "executedQty": "1.000",
        "time": 1704067200000,
    },
    {
        "symbol": "BTCUSDT",
        "side": "BUY",
        "type": "LIMIT",
        "timeInForce": "IOC",
        "origQty": "0.500",
        "price": "42100.00",
        "averagePrice": "42050.00",
        "orderStatus": "FILLED",
        "lastFilledQty": "0.500",
        "accumulatedQty": "0.500",
        "executedQty": "0.500",
        "time": 1704070800000,
    },
]


class TestFetchOpenInterest:
    @pytest.mark.asyncio
    async def test_returns_open_interest_data(self):
        collector = BinanceCollector()
        mock_resp = _mock_response(SAMPLE_OI)

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_open_interest()

        assert isinstance(result, OpenInterestData)
        assert result.open_interest == 123456.78
        assert result.symbol == "BTCUSDT"
        assert result.timestamp.tzinfo == UTC

    @pytest.mark.asyncio
    async def test_empty_response_returns_none(self):
        collector = BinanceCollector()
        mock_resp = _mock_response({})  # empty dict
        # empty dict has no "openInterest" key → should raise or return None
        # Actual response from Binance always has data if 200

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            # Empty response → None
            result = await collector.fetch_open_interest()

        assert result is None


class TestFetchOpenInterestHistory:
    @pytest.mark.asyncio
    async def test_returns_list_of_oi(self):
        collector = BinanceCollector()
        mock_resp = _mock_response(SAMPLE_OI_HIST)

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_open_interest_history()

        assert len(result) == 2
        assert all(isinstance(r, OpenInterestData) for r in result)
        assert result[0].open_interest == 120000.0
        assert result[1].sum_open_interest_value == 5082000000.0

    @pytest.mark.asyncio
    async def test_empty_response(self):
        collector = BinanceCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_open_interest_history()

        assert result == []


class TestFetchRecentLiquidations:
    @pytest.mark.asyncio
    async def test_returns_liquidation_list(self):
        collector = BinanceCollector()
        mock_resp = _mock_response(SAMPLE_LIQUIDATIONS)

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_recent_liquidations()

        assert len(result) == 2
        assert all(isinstance(r, LiquidationData) for r in result)
        sell_liq = result[0]
        assert sell_liq.side == "SELL"
        assert sell_liq.qty == 1.0
        assert sell_liq.price == 41950.0
        assert sell_liq.notional == pytest.approx(41950.0, rel=0.01)

        buy_liq = result[1]
        assert buy_liq.side == "BUY"
        assert buy_liq.qty == 0.5

    @pytest.mark.asyncio
    async def test_empty_response(self):
        collector = BinanceCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_recent_liquidations()

        assert result == []

    @pytest.mark.asyncio
    async def test_malformed_entries_skipped(self):
        collector = BinanceCollector()
        malformed = [{"invalid": "data"}]
        mock_resp = _mock_response(malformed)

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_recent_liquidations()

        assert result == []


# ---------------------------------------------------------------------------
# YahooCollector
# ---------------------------------------------------------------------------


def _make_sample_yahoo_df(symbol: str = "ES=F") -> pd.DataFrame:
    """Create a minimal yfinance-like DataFrame."""
    dates = pd.date_range("2024-01-01", periods=5, freq="h", tz="UTC")
    data = {
        "Open": [4800.0, 4805.0, 4810.0, 4820.0, 4830.0],
        "High": [4810.0, 4815.0, 4820.0, 4830.0, 4840.0],
        "Low": [4790.0, 4800.0, 4800.0, 4810.0, 4820.0],
        "Close": [4805.0, 4810.0, 4815.0, 4825.0, 4835.0],
        "Volume": [100000.0, 110000.0, 90000.0, 105000.0, 98000.0],
    }
    return pd.DataFrame(data, index=dates)


class TestYahooCollector:
    @pytest.mark.asyncio
    async def test_fetch_hourly_klines_returns_ohlcv(self):
        collector = YahooCollector(symbols=["ES=F"])
        sample_df = _make_sample_yahoo_df()

        with patch("src.data.collectors.yahoo._download_sync", return_value=sample_df):
            result = await collector.fetch_hourly_klines("ES=F", period="5d")

        assert len(result) == 5
        assert all(isinstance(k, OHLCVData) for k in result)
        assert result[0].symbol == "ES=F"
        assert result[0].interval == "1h"
        assert result[0].close == 4805.0
        assert result[4].close == 4835.0

    @pytest.mark.asyncio
    async def test_fetch_returns_empty_on_exception(self):
        collector = YahooCollector(symbols=["ES=F"])

        with patch(
            "src.data.collectors.yahoo._download_sync", side_effect=Exception("network error")
        ):
            result = await collector.fetch_hourly_klines("ES=F")

        assert result == []

    @pytest.mark.asyncio
    async def test_fetch_returns_empty_on_empty_df(self):
        collector = YahooCollector(symbols=["ES=F"])
        empty_df = pd.DataFrame()

        with patch("src.data.collectors.yahoo._download_sync", return_value=empty_df):
            result = await collector.fetch_hourly_klines("ES=F")

        assert result == []

    def test_parse_df_to_ohlcv_filters_zero_close(self):
        """Rows with close <= 0 should be skipped."""
        dates = pd.date_range("2024-01-01", periods=3, freq="h", tz="UTC")
        df = pd.DataFrame(
            {
                "Open": [100.0, 0.0, 102.0],
                "High": [101.0, 0.0, 103.0],
                "Low": [99.0, 0.0, 101.0],
                "Close": [100.5, 0.0, 102.5],
                "Volume": [1000.0, 0.0, 1100.0],
            },
            index=dates,
        )
        result = _parse_df_to_ohlcv(df, "ES=F")
        assert len(result) == 2  # zero-close row skipped

    @pytest.mark.asyncio
    async def test_fetch_bulk(self):
        collector = YahooCollector(symbols=["ES=F", "GC=F"])
        sample_df = _make_sample_yahoo_df()

        with patch("src.data.collectors.yahoo._download_sync", return_value=sample_df):
            result = await collector.fetch_hourly_klines_bulk(period="5d")

        assert "ES=F" in result
        assert "GC=F" in result
        assert len(result["ES=F"]) == 5
        assert len(result["GC=F"]) == 5


# ---------------------------------------------------------------------------
# GoogleTrendsCollector
# ---------------------------------------------------------------------------


class TestGoogleTrendsCollector:
    @pytest.mark.asyncio
    async def test_fetch_interest_returns_data(self):
        from src.data.collectors.google_trends import GoogleTrendsCollector
        from src.data.schemas import GoogleTrendsData

        # Mock the synchronous fetch function
        mock_data = [
            GoogleTrendsData(
                timestamp=datetime(2024, 1, 1, tzinfo=UTC), keyword="Bitcoin", interest=55
            ),
            GoogleTrendsData(
                timestamp=datetime(2024, 1, 2, tzinfo=UTC), keyword="Bitcoin", interest=60
            ),
        ]

        collector = GoogleTrendsCollector()
        with patch(
            "src.data.collectors.google_trends._fetch_interest_sync", return_value=mock_data
        ):
            result = await collector.fetch_interest(days=7)

        assert len(result) == 2
        assert all(isinstance(r, GoogleTrendsData) for r in result)
        assert result[0].interest == 55
        assert result[1].keyword == "Bitcoin"

    @pytest.mark.asyncio
    async def test_fetch_interest_returns_empty_on_rate_limit(self):
        from src.data.collectors.google_trends import GoogleTrendsCollector

        collector = GoogleTrendsCollector()
        with patch("src.data.collectors.google_trends._fetch_interest_sync", return_value=[]):
            result = await collector.fetch_interest(days=7)

        assert result == []

    @pytest.mark.asyncio
    async def test_fetch_interest_range(self):
        from src.data.collectors.google_trends import GoogleTrendsCollector
        from src.data.schemas import GoogleTrendsData

        mock_data = [
            GoogleTrendsData(
                timestamp=datetime(2024, 1, d, tzinfo=UTC), keyword="Bitcoin", interest=50 + d
            )
            for d in range(1, 8)
        ]

        collector = GoogleTrendsCollector()
        with patch(
            "src.data.collectors.google_trends._fetch_interest_range_sync",
            return_value=mock_data,
        ):
            start = datetime(2024, 1, 1, tzinfo=UTC)
            end = datetime(2024, 1, 7, tzinfo=UTC)
            result = await collector.fetch_interest_range(start=start, end=end)

        assert len(result) == 7
