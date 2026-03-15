"""Tests for EXP-018 new data collectors: orderbook, Deribit, perp klines."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.data.collectors.binance import BinanceCollector
from src.data.collectors.deribit import (
    DeribitCollector,
    _compute_summary,
    _parse_instrument_name,
)
from src.data.collectors.orderbook import (
    OrderbookCollector,
    _aggregate_depth,
    _compute_imbalance,
)
from src.data.schemas import DeribitOptionsData, OHLCVData, OrderbookData


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


# ---------------------------------------------------------------------------
# OrderbookCollector
# ---------------------------------------------------------------------------

SAMPLE_ORDERBOOK = {
    "lastUpdateId": 123456789,
    "bids": [
        ["100000.00", "1.5"],
        ["99900.00", "2.0"],
        ["99800.00", "0.8"],
        ["99500.00", "3.0"],
        ["99000.00", "5.0"],
        ["98000.00", "10.0"],
    ],
    "asks": [
        ["100100.00", "1.0"],
        ["100200.00", "1.5"],
        ["100300.00", "0.5"],
        ["100500.00", "2.0"],
        ["101000.00", "4.0"],
        ["102000.00", "8.0"],
    ],
}


class TestComputeImbalance:
    def test_balanced(self):
        assert _compute_imbalance(10.0, 10.0) == 0.0

    def test_all_bids(self):
        assert _compute_imbalance(10.0, 0.0) == 1.0

    def test_all_asks(self):
        assert _compute_imbalance(0.0, 10.0) == -1.0

    def test_empty(self):
        assert _compute_imbalance(0.0, 0.0) == 0.0


class TestAggregateDepth:
    def test_basic_aggregation(self):
        bids = [["100.0", "5.0"], ["99.0", "3.0"], ["95.0", "10.0"]]
        asks = [["101.0", "4.0"], ["102.0", "2.0"], ["110.0", "20.0"]]
        mid = 100.5

        bv, av, imb, bl, al = _aggregate_depth(bids, asks, mid, 2.0)
        # ±2% of 100.5 → [98.49, 102.51]
        assert bv == 8.0  # 5.0 + 3.0
        assert av == 6.0  # 4.0 + 2.0
        assert bl == 2
        assert al == 2
        assert imb == pytest.approx((8.0 - 6.0) / (8.0 + 6.0))


class TestOrderbookCollector:
    @pytest.mark.asyncio
    async def test_returns_orderbook_data(self):
        collector = OrderbookCollector()
        mock_resp = _mock_response(SAMPLE_ORDERBOOK)

        with patch("src.data.collectors.orderbook.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook_snapshot()

        assert isinstance(result, OrderbookData)
        assert result.symbol == "BTCUSDT"
        assert result.mid_price == pytest.approx(100050.0)
        assert -1.0 <= result.imbalance_05pct <= 1.0
        assert -1.0 <= result.imbalance_1pct <= 1.0
        assert -1.0 <= result.imbalance_2pct <= 1.0
        assert result.bid_levels_05pct >= 0
        assert result.ask_levels_05pct >= 0

    @pytest.mark.asyncio
    async def test_empty_orderbook_returns_none(self):
        collector = OrderbookCollector()
        mock_resp = _mock_response({"bids": [], "asks": []})

        with patch("src.data.collectors.orderbook.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook_snapshot()

        assert result is None


# ---------------------------------------------------------------------------
# DeribitCollector
# ---------------------------------------------------------------------------

SAMPLE_DERIBIT_RESPONSE = {
    "result": [
        {
            "instrument_name": "BTC-28MAR26-90000-C",
            "mark_iv": 55.0,
            "volume": 100.0,
            "open_interest": 5000.0,
            "underlying_price": 85000.0,
        },
        {
            "instrument_name": "BTC-28MAR26-90000-P",
            "mark_iv": 60.0,
            "volume": 80.0,
            "open_interest": 4000.0,
            "underlying_price": 85000.0,
        },
        {
            "instrument_name": "BTC-28MAR26-85000-C",
            "mark_iv": 50.0,
            "volume": 200.0,
            "open_interest": 8000.0,
            "underlying_price": 85000.0,
        },
        {
            "instrument_name": "BTC-28MAR26-80000-P",
            "mark_iv": 65.0,
            "volume": 150.0,
            "open_interest": 6000.0,
            "underlying_price": 85000.0,
        },
    ],
}


class TestParseInstrumentName:
    def test_valid_call(self):
        result = _parse_instrument_name("BTC-28MAR26-90000-C")
        assert result == ("28MAR26", "C", 90000.0)

    def test_valid_put(self):
        result = _parse_instrument_name("BTC-28MAR26-80000-P")
        assert result == ("28MAR26", "P", 80000.0)

    def test_invalid_format(self):
        assert _parse_instrument_name("BTC-INVALID") is None

    def test_invalid_strike(self):
        assert _parse_instrument_name("BTC-28MAR26-abc-C") is None


class TestComputeSummary:
    def test_basic_summary(self):
        instruments = SAMPLE_DERIBIT_RESPONSE["result"]
        pcr, _skew, atm_iv, total_oi, put_vol, call_vol = _compute_summary(instruments, 85000.0)

        assert pcr == pytest.approx(2 / 2)  # 2 puts / 2 calls
        assert total_oi == 23000.0
        assert put_vol == 230.0  # 80 + 150
        assert call_vol == 300.0  # 100 + 200
        assert atm_iv is not None
        assert atm_iv > 0


class TestDeribitCollector:
    @pytest.mark.asyncio
    async def test_returns_deribit_data(self):
        collector = DeribitCollector()
        mock_resp = _mock_response(SAMPLE_DERIBIT_RESPONSE)

        with patch("src.data.collectors.deribit.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_deribit_options()

        assert isinstance(result, DeribitOptionsData)
        assert result.currency == "BTC"
        assert result.put_call_ratio is not None
        assert result.total_open_interest > 0
        assert result.raw_json is not None

    @pytest.mark.asyncio
    async def test_empty_response_returns_none(self):
        collector = DeribitCollector()
        mock_resp = _mock_response({"result": []})

        with patch("src.data.collectors.deribit.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_deribit_options()

        assert result is None


# ---------------------------------------------------------------------------
# BinanceCollector — Perp Klines
# ---------------------------------------------------------------------------

SAMPLE_PERP_KLINE = [
    [
        1704067200000,  # open time
        "42000.00",  # open
        "42100.00",  # high
        "41900.00",  # low
        "42050.00",  # close
        "500.000",  # volume
        1704067499999,  # close time
        "21025000.00",  # quote volume
        1234,  # number of trades
        "250.000",  # taker buy base volume
        "10512500.00",  # taker buy quote volume
        "0",  # ignore
    ],
]


class TestFetchPerpKlines:
    @pytest.mark.asyncio
    async def test_returns_ohlcv_with_perp_symbol(self):
        collector = BinanceCollector()
        mock_resp = _mock_response(SAMPLE_PERP_KLINE)

        with patch("src.data.collectors.binance.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_perp_klines(interval="5m")

        assert len(result) == 1
        assert isinstance(result[0], OHLCVData)
        assert result[0].symbol == "BTCUSDT_PERP"
        assert result[0].close == 42050.0
        assert result[0].interval == "5m"
        assert result[0].timestamp.tzinfo == UTC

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

            result = await collector.fetch_perp_klines()

        assert result == []


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------


class TestOrderbookDataSchema:
    def test_defaults(self):
        data = OrderbookData(
            timestamp=datetime.now(UTC),
            mid_price=100000.0,
        )
        assert data.symbol == "BTCUSDT"
        assert data.imbalance_05pct == 0.0

    def test_full_fields(self):
        data = OrderbookData(
            timestamp=datetime.now(UTC),
            symbol="BTCUSDT",
            mid_price=100000.0,
            bid_vol_05pct=10.0,
            ask_vol_05pct=8.0,
            imbalance_05pct=0.111,
            bid_levels_05pct=5,
            ask_levels_05pct=4,
        )
        assert data.bid_vol_05pct == 10.0


class TestDeribitOptionsDataSchema:
    def test_defaults(self):
        data = DeribitOptionsData(timestamp=datetime.now(UTC))
        assert data.currency == "BTC"
        assert data.put_call_ratio is None

    def test_full_fields(self):
        data = DeribitOptionsData(
            timestamp=datetime.now(UTC),
            put_call_ratio=1.2,
            iv_skew_25d=-5.0,
            atm_iv=55.0,
            total_open_interest=50000.0,
            put_volume=1000.0,
            call_volume=800.0,
            raw_json={"test": True},
        )
        assert data.iv_skew_25d == -5.0
