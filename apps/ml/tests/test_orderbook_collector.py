"""Tests for OrderbookCollector — order book snapshot and imbalance metrics."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.data.collectors.orderbook import (
    OrderbookCollector,
    _aggregate_depth,
    _compute_imbalance,
)
from src.data.schemas import OrderbookData


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


# Bids sorted descending, asks sorted ascending (as Binance returns them)
SAMPLE_DEPTH = {
    "lastUpdateId": 123456,
    "bids": [
        ["50000.00", "1.0"],  # best bid
        ["49900.00", "2.0"],  # -0.2%
        ["49750.00", "3.0"],  # -0.5%
        ["49500.00", "4.0"],  # -1.0%
        ["49000.00", "5.0"],  # -2.0%
    ],
    "asks": [
        ["50100.00", "1.5"],  # best ask
        ["50200.00", "2.5"],  # +0.2%
        ["50300.00", "3.5"],  # +0.6%
        ["50500.00", "4.5"],  # +1.0%
        ["51000.00", "5.5"],  # +2.0%
    ],
}


class TestComputeImbalance:
    def test_equal_volumes(self):
        assert _compute_imbalance(10.0, 10.0) == pytest.approx(0.0)

    def test_all_bids(self):
        assert _compute_imbalance(10.0, 0.0) == pytest.approx(1.0)

    def test_all_asks(self):
        assert _compute_imbalance(0.0, 10.0) == pytest.approx(-1.0)

    def test_empty(self):
        assert _compute_imbalance(0.0, 0.0) == 0.0


class TestAggregateDepth:
    def test_narrow_band(self):
        """0.5% band around mid=50050: lower=49799.75, upper=50300.25."""
        bids = SAMPLE_DEPTH["bids"]
        asks = SAMPLE_DEPTH["asks"]
        mid = 50050.0
        bv, av, imb, bl, al = _aggregate_depth(bids, asks, mid, 0.5)
        # Bids >= 49799.75: 50000(1), 49900(2), 49750 < 49799.75 → breaks
        assert bv == pytest.approx(3.0)
        assert bl == 2
        # Asks <= 50300.25: 50100(1.5), 50200(2.5), 50300(3.5) = 7.5
        assert av == pytest.approx(7.5)
        assert al == 3
        assert imb < 0  # more asks

    def test_wide_band(self):
        """2% band around mid=50050: lower=49049, upper=51051."""
        bids = SAMPLE_DEPTH["bids"]
        asks = SAMPLE_DEPTH["asks"]
        mid = 50050.0
        bv, av, _, _, _ = _aggregate_depth(bids, asks, mid, 2.0)
        # lower=49049. Bids: 50000(1)+49900(2)+49750(3)+49500(4)=10 (49000<49049→excluded)
        assert bv == pytest.approx(10.0)
        # upper=51051. All asks included: 1.5+2.5+3.5+4.5+5.5=17.5
        assert av == pytest.approx(17.5)


class TestOrderbookCollector:
    @pytest.mark.asyncio
    async def test_fetch_returns_orderbook_data(self):
        collector = OrderbookCollector()
        mock_resp = _mock_response(SAMPLE_DEPTH)

        with patch("src.data.collectors.orderbook.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook_snapshot()

        assert isinstance(result, OrderbookData)
        assert result.symbol == "BTCUSDT"
        assert result.mid_price == pytest.approx(50050.0)
        assert result.bid_vol_05pct == pytest.approx(3.0)
        assert result.imbalance_05pct < 0

    @pytest.mark.asyncio
    async def test_empty_bids_returns_none(self):
        collector = OrderbookCollector()
        mock_resp = _mock_response({"bids": [], "asks": [["50000", "1"]]})

        with patch("src.data.collectors.orderbook.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook_snapshot()

        assert result is None

    @pytest.mark.asyncio
    async def test_empty_asks_returns_none(self):
        collector = OrderbookCollector()
        mock_resp = _mock_response({"bids": [["50000", "1"]], "asks": []})

        with patch("src.data.collectors.orderbook.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook_snapshot()

        assert result is None
