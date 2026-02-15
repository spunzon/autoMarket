"""Tests for the Polymarket data collector and DB queries."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.data.collectors.polymarket import (
    PolymarketCollector,
    _calc_spread,
    _parse_json_field,
    _parse_outcome_prices,
)
from src.data.schemas import PolymarketData

# ---------------------------------------------------------------------------
# Fixtures — realistic Gamma API / CLOB API payloads
# ---------------------------------------------------------------------------

SAMPLE_GAMMA_EVENT = {
    "id": 205893,
    "ticker": "bitcoin-up-or-down-february-14-12am-et",
    "title": "Bitcoin Up or Down - February 14, 12AM ET",
    "slug": "bitcoin-up-or-down-february-14-12am-et",
    "markets": [
        {
            "id": 1368184,
            "conditionId": "0x014d5994ef3eea96bc03427d7cecd5b17f353f39",
            "outcomes": '["Up", "Down"]',
            "outcomePrices": '["0.505", "0.495"]',
            "volume": "498.12",
            "liquidity": "9543.25",
            "bestBid": "0.50",
            "bestAsk": "0.52",
            "clobTokenIds": '["524754479647", "710283642337"]',
        }
    ],
}

SAMPLE_GAMMA_EVENT_LIST_FORMAT = {
    "id": 205390,
    "title": "Bitcoin Up or Down - February 13, 6PM ET",
    "markets": [
        {
            "id": 1367421,
            "conditionId": "0x2c986e69750048c6afc8bf4c7d9e3e6beb69508e",
            "outcomes": ["Up", "Down"],
            "outcomePrices": [0.375, 0.625],
            "volume": 54803.46,
            "liquidity": 18178.19,
            "bestBid": 0.37,
            "bestAsk": 0.38,
        }
    ],
}

SAMPLE_ORDERBOOK = {
    "market": "524754479647",
    "asset_id": "524754479647",
    "bids": [
        {"price": "0.50", "size": "100.0"},
        {"price": "0.49", "size": "200.0"},
    ],
    "asks": [
        {"price": "0.52", "size": "150.0"},
        {"price": "0.53", "size": "250.0"},
    ],
}

SAMPLE_PRICE_HISTORY = {
    "history": [
        {"t": 1707868800, "p": 0.50},
        {"t": 1707872400, "p": 0.52},
        {"t": 1707876000, "p": 0.48},
    ]
}


# ---------------------------------------------------------------------------
# Unit tests — helper functions
# ---------------------------------------------------------------------------


class TestParseJsonField:
    def test_string_input(self):
        result = _parse_json_field('["Up", "Down"]')
        assert result == ["Up", "Down"]

    def test_list_input(self):
        result = _parse_json_field(["Up", "Down"])
        assert result == ["Up", "Down"]

    def test_none_input(self):
        result = _parse_json_field(None)
        assert result == []

    def test_empty_string(self):
        result = _parse_json_field("[]")
        assert result == []


class TestParseOutcomePrices:
    def test_string_encoded(self):
        market = {
            "outcomes": '["Up", "Down"]',
            "outcomePrices": '["0.505", "0.495"]',
        }
        result = _parse_outcome_prices(market)
        assert result["up"] == 0.505
        assert result["down"] == 0.495

    def test_already_parsed(self):
        market = {
            "outcomes": ["Up", "Down"],
            "outcomePrices": [0.375, 0.625],
        }
        result = _parse_outcome_prices(market)
        assert result["up"] == 0.375
        assert result["down"] == 0.625

    def test_yes_no_fallback(self):
        market = {
            "outcomes": '["Yes", "No"]',
            "outcomePrices": '["0.60", "0.40"]',
        }
        result = _parse_outcome_prices(market)
        assert result["up"] == 0.60
        assert result["down"] == 0.40

    def test_empty_outcomes(self):
        market = {"outcomes": "[]", "outcomePrices": "[]"}
        result = _parse_outcome_prices(market)
        assert result["up"] == 0.0
        assert result["down"] == 0.0


class TestCalcSpread:
    def test_normal_spread(self):
        market = {"bestBid": "0.50", "bestAsk": "0.52"}
        assert _calc_spread(market) == 0.02

    def test_zero_bid(self):
        market = {"bestBid": 0, "bestAsk": "0.52"}
        assert _calc_spread(market) == 0.0

    def test_missing_fields(self):
        assert _calc_spread({}) == 0.0

    def test_null_values(self):
        market = {"bestBid": None, "bestAsk": None}
        assert _calc_spread(market) == 0.0


# ---------------------------------------------------------------------------
# Helper — build fake httpx.Response
# ---------------------------------------------------------------------------


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


# ---------------------------------------------------------------------------
# Integration tests — PolymarketCollector with mocked HTTP
# ---------------------------------------------------------------------------


class TestFetchActiveBtcMarkets:
    @pytest.mark.asyncio
    async def test_returns_polymarket_data(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response([SAMPLE_GAMMA_EVENT])

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_btc_markets()

        assert len(result) == 1
        assert isinstance(result[0], PolymarketData)
        assert result[0].contract_id == "0x014d5994ef3eea96bc03427d7cecd5b17f353f39"
        assert result[0].yes_price == 0.505
        assert result[0].no_price == 0.495
        assert result[0].spread == 0.02
        assert result[0].volume == 498.12
        assert result[0].liquidity == 9543.25

    @pytest.mark.asyncio
    async def test_handles_list_format(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response([SAMPLE_GAMMA_EVENT_LIST_FORMAT])

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_btc_markets()

        assert len(result) == 1
        assert result[0].yes_price == 0.375
        assert result[0].no_price == 0.625

    @pytest.mark.asyncio
    async def test_multiple_events(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response(
            [SAMPLE_GAMMA_EVENT, SAMPLE_GAMMA_EVENT_LIST_FORMAT]
        )

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_btc_markets()

        assert len(result) == 2

    @pytest.mark.asyncio
    async def test_empty_response(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_btc_markets()

        assert result == []

    @pytest.mark.asyncio
    async def test_skips_malformed_market(self):
        """Market missing conditionId should be skipped, not crash."""
        bad_event = {
            "id": 99999,
            "markets": [{"id": 1, "outcomes": "[]", "outcomePrices": "[]"}],
        }
        collector = PolymarketCollector()
        mock_resp = _mock_response([bad_event, SAMPLE_GAMMA_EVENT])

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_btc_markets()

        assert len(result) == 1


class TestFetchOrderbook:
    @pytest.mark.asyncio
    async def test_returns_orderbook(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response(SAMPLE_ORDERBOOK)

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook("524754479647")

        assert result["best_bid"] == 0.50
        assert result["best_ask"] == 0.52
        assert result["spread"] == 0.02
        assert len(result["bids"]) == 2
        assert len(result["asks"]) == 2

    @pytest.mark.asyncio
    async def test_empty_orderbook(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response({"bids": [], "asks": []})

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_orderbook("000")

        assert result["best_bid"] == 0.0
        assert result["best_ask"] == 0.0
        assert result["spread"] == 0.0


class TestFetchMarketHistory:
    @pytest.mark.asyncio
    async def test_returns_history(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response(SAMPLE_PRICE_HISTORY)

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_market_history(
                "524754479647", start_ts=1707868800, end_ts=1707876000
            )

        assert len(result) == 3
        assert result[0]["t"] == 1707868800
        assert result[0]["p"] == 0.50

    @pytest.mark.asyncio
    async def test_empty_history(self):
        collector = PolymarketCollector()
        mock_resp = _mock_response({"history": []})

        with patch("src.data.collectors.polymarket.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_market_history("000")

        assert result == []


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------


class TestPolymarketDataSchema:
    def test_valid_data(self):
        data = PolymarketData(
            timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
            contract_id="0xabc123",
            yes_price=0.55,
            no_price=0.45,
        )
        assert data.volume == 0.0
        assert data.spread is None
        assert data.liquidity is None

    def test_full_data(self):
        data = PolymarketData(
            timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc),
            contract_id="0xabc123",
            yes_price=0.55,
            no_price=0.45,
            volume=10000.0,
            spread=0.02,
            liquidity=5000.0,
        )
        assert data.yes_price == 0.55
        assert data.no_price == 0.45
        assert data.volume == 10000.0
