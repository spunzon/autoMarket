"""Tests for the Binance data collector using mocked HTTP responses."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.data.collectors.binance import (
    BinanceCollector,
    _parse_kline,
)
from src.data.schemas import FundingRateData, OHLCVData

# ---------------------------------------------------------------------------
# Fixtures — realistic Binance response payloads
# ---------------------------------------------------------------------------

SAMPLE_KLINE_RAW = [
    1704067200000,  # open time (2024-01-01 00:00:00 UTC)
    "42000.50",  # open
    "42150.00",  # high
    "41900.00",  # low
    "42100.00",  # close
    "1500.75",  # volume
    1704070799999,  # close time
    "63150000.00",  # quote volume
    28500,  # number of trades
    "800.50",  # taker buy base volume
    "33684000.00",  # taker buy quote volume
    "0",  # ignore
]

SAMPLE_KLINE_RAW_2 = [
    1704067500000,  # open time (+5 min)
    "42100.00",
    "42200.00",
    "42050.00",
    "42180.00",
    "1200.00",
    1704071099999,
    "50580000.00",
    22000,
    "650.00",
    "27417000.00",
    "0",
]

SAMPLE_FUNDING = {
    "symbol": "BTCUSDT",
    "fundingTime": 1704067200000,
    "fundingRate": "0.00012500",
    "markPrice": "42100.00",
}

SAMPLE_24H_STATS = {
    "symbol": "BTCUSDT",
    "priceChange": "350.00",
    "priceChangePercent": "0.838",
    "weightedAvgPrice": "42050.00",
    "lastPrice": "42100.00",
    "volume": "38500.00",
    "quoteVolume": "1618925000.00",
    "highPrice": "42500.00",
    "lowPrice": "41700.00",
    "count": 750000,
}


# ---------------------------------------------------------------------------
# Unit tests — _parse_kline
# ---------------------------------------------------------------------------


class TestParseKline:
    def test_parses_all_fields(self):
        result = _parse_kline(SAMPLE_KLINE_RAW)
        assert isinstance(result, OHLCVData)
        assert result.open == 42000.50
        assert result.high == 42150.00
        assert result.low == 41900.00
        assert result.close == 42100.00
        assert result.volume == 1500.75
        assert result.quote_volume == 63150000.00
        assert result.taker_buy_volume == 800.50
        assert result.num_trades == 28500
        assert result.symbol == "BTCUSDT"

    def test_timestamp_is_utc(self):
        result = _parse_kline(SAMPLE_KLINE_RAW)
        assert result.timestamp.tzinfo == timezone.utc
        assert result.timestamp == datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    def test_taker_sell_volume_derived(self):
        result = _parse_kline(SAMPLE_KLINE_RAW)
        expected_sell = 1500.75 - 800.50
        assert abs(result.taker_sell_volume - expected_sell) < 0.01

    def test_custom_symbol(self):
        result = _parse_kline(SAMPLE_KLINE_RAW, symbol="ETHUSDT")
        assert result.symbol == "ETHUSDT"


# ---------------------------------------------------------------------------
# Helper — build a fake httpx.Response
# ---------------------------------------------------------------------------


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


# ---------------------------------------------------------------------------
# Integration tests — BinanceCollector with mocked HTTP
# ---------------------------------------------------------------------------


class TestFetchKlines:
    @pytest.mark.asyncio
    async def test_returns_ohlcv_list(self):
        collector = BinanceCollector()
        mock_resp = _mock_response([SAMPLE_KLINE_RAW, SAMPLE_KLINE_RAW_2])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_klines(interval="5m")

        assert len(result) == 2
        assert all(isinstance(k, OHLCVData) for k in result)
        assert result[0].close == 42100.00
        assert result[1].close == 42180.00

    @pytest.mark.asyncio
    async def test_passes_params_correctly(self):
        collector = BinanceCollector(symbol="ETHUSDT")
        mock_resp = _mock_response([])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            start = datetime(2024, 1, 1, tzinfo=timezone.utc)
            end = datetime(2024, 1, 2, tzinfo=timezone.utc)
            await collector.fetch_klines(
                interval="1h", start_time=start, end_time=end
            )

            call_kwargs = instance.get.call_args
            params = call_kwargs.kwargs.get("params") or call_kwargs[1].get("params")
            assert params["symbol"] == "ETHUSDT"
            assert params["interval"] == "1h"
            assert "startTime" in params
            assert "endTime" in params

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

            result = await collector.fetch_klines()

        assert result == []


class TestFetchKlinesPaginated:
    @pytest.mark.asyncio
    async def test_single_page(self):
        collector = BinanceCollector()

        async def mock_fetch_klines(**kwargs):
            return [_parse_kline(SAMPLE_KLINE_RAW)]

        with patch.object(collector, "fetch_klines", side_effect=mock_fetch_klines):
            start = datetime(2024, 1, 1, tzinfo=timezone.utc)
            end = datetime(2024, 1, 1, 0, 5, tzinfo=timezone.utc)
            result = await collector.fetch_klines_paginated("5m", start, end)

        assert len(result) == 1

    @pytest.mark.asyncio
    async def test_multi_page_stops_on_short_batch(self):
        collector = BinanceCollector()

        call_count = 0

        async def mock_fetch_klines(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return [_parse_kline(SAMPLE_KLINE_RAW)] * 1000
            return [_parse_kline(SAMPLE_KLINE_RAW_2)] * 50

        with patch.object(collector, "fetch_klines", side_effect=mock_fetch_klines):
            start = datetime(2024, 1, 1, tzinfo=timezone.utc)
            end = datetime(2024, 1, 5, tzinfo=timezone.utc)
            result = await collector.fetch_klines_paginated("5m", start, end)

        assert len(result) == 1050
        assert call_count == 2


class TestFetchFundingRate:
    @pytest.mark.asyncio
    async def test_returns_funding_data(self):
        collector = BinanceCollector()
        mock_resp = _mock_response([SAMPLE_FUNDING])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_funding_rate()

        assert isinstance(result, FundingRateData)
        assert result.funding_rate == 0.000125
        assert result.mark_price == 42100.00
        assert result.timestamp.tzinfo == timezone.utc

    @pytest.mark.asyncio
    async def test_empty_response_returns_none(self):
        collector = BinanceCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_funding_rate()

        assert result is None


class TestFetchFundingRateHistory:
    @pytest.mark.asyncio
    async def test_returns_list(self):
        collector = BinanceCollector()
        entry2 = {**SAMPLE_FUNDING, "fundingTime": 1704096000000}
        mock_resp = _mock_response([SAMPLE_FUNDING, entry2])

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_funding_rate_history()

        assert len(result) == 2
        assert all(isinstance(r, FundingRateData) for r in result)


class TestFetch24hStats:
    @pytest.mark.asyncio
    async def test_returns_parsed_dict(self):
        collector = BinanceCollector()
        mock_resp = _mock_response(SAMPLE_24H_STATS)

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_24h_stats()

        assert result["symbol"] == "BTCUSDT"
        assert result["last_price"] == 42100.00
        assert result["volume"] == 38500.00
        assert result["high_price"] == 42500.00
        assert result["low_price"] == 41700.00
        assert result["count"] == 750000


# ---------------------------------------------------------------------------
# Schema validation tests
# ---------------------------------------------------------------------------


class TestOHLCVDataSchema:
    def test_valid_data(self):
        data = OHLCVData(
            timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
            open=42000.0,
            high=42150.0,
            low=41900.0,
            close=42100.0,
            volume=1500.0,
        )
        assert data.symbol == "BTCUSDT"
        assert data.taker_buy_volume == 0.0

    def test_defaults(self):
        data = OHLCVData(
            timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
            open=1.0,
            high=2.0,
            low=0.5,
            close=1.5,
            volume=100.0,
        )
        assert data.quote_volume == 0.0
        assert data.num_trades == 0


class TestFundingRateDataSchema:
    def test_valid_data(self):
        data = FundingRateData(
            timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
            funding_rate=0.0001,
        )
        assert data.symbol == "BTCUSDT"
        assert data.mark_price == 0.0
