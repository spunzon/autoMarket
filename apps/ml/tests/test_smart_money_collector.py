"""Tests for SmartMoneyCollector — mock httpx responses."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.data.collectors.smart_money import SmartMoneyCollector
from src.data.schemas import HolderSnapshotData, TraderStatsData


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


# ---------------------------------------------------------------------------
# Sample API responses
# ---------------------------------------------------------------------------

SAMPLE_EVENTS = [
    {
        "title": "Bitcoin Up or Down - Feb 23, 3PM ET",
        "markets": [
            {
                "conditionId": "0xabc123",
                "question": "Will BTC go up?",
                "endDate": "2026-02-23T20:00:00Z",
                "volume": "15000",
                "outcomes": '["Up", "Down"]',
                "outcomePrices": "[0.55, 0.45]",
            }
        ],
    }
]

SAMPLE_HOLDERS = [
    {
        "token": "token_up",
        "holders": [
            {
                "proxyWallet": "0xwallet1",
                "amount": 5000.0,
                "outcomeIndex": 0,
                "name": "alice",
                "pseudonym": "Bold-Trader",
            },
            {
                "proxyWallet": "0xwallet2",
                "amount": 3000.0,
                "outcomeIndex": 0,
                "name": "bob",
                "pseudonym": "Shy-Investor",
            },
        ],
    },
    {
        "token": "token_down",
        "holders": [
            {
                "proxyWallet": "0xwallet3",
                "amount": 4000.0,
                "outcomeIndex": 1,
                "name": "charlie",
                "pseudonym": "Risk-Taker",
            },
        ],
    },
]

SAMPLE_LEADERBOARD = [
    {
        "rank": "42",
        "proxyWallet": "0xwallet1",
        "userName": "alice",
        "vol": 120000.0,
        "pnl": 15000.0,
        "verifiedBadge": True,
    }
]

SAMPLE_RESOLVED_MARKET_UP = {
    "condition_id": "0xabc123",
    "question": "Bitcoin Up or Down - Test",
    "closed": True,
    "tokens": [
        {"outcome": "Up", "winner": True},
        {"outcome": "Down", "winner": False},
    ],
}

SAMPLE_RESOLVED_MARKET_DOWN = {
    "condition_id": "0xabc123",
    "question": "Bitcoin Up or Down - Test",
    "closed": True,
    "tokens": [
        {"outcome": "Up", "winner": False},
        {"outcome": "Down", "winner": True},
    ],
}

SAMPLE_UNRESOLVED_MARKET = {
    "condition_id": "0xabc123",
    "question": "Bitcoin Up or Down - Test",
    "closed": False,
    "tokens": [
        {"outcome": "Up", "winner": False},
        {"outcome": "Down", "winner": False},
    ],
}


# ---------------------------------------------------------------------------
# Tests — fetch_active_markets
# ---------------------------------------------------------------------------


class TestFetchActiveMarkets:
    @pytest.mark.asyncio
    async def test_parses_events(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response(SAMPLE_EVENTS)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_markets()

        assert len(result) == 1
        assert result[0]["conditionId"] == "0xabc123"
        assert result[0]["up_price"] == 0.55
        assert result[0]["down_price"] == 0.45
        assert result[0]["volume"] == 15000.0

    @pytest.mark.asyncio
    async def test_empty_events(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_markets()

        assert result == []


# ---------------------------------------------------------------------------
# Tests — fetch_holders
# ---------------------------------------------------------------------------


class TestFetchHolders:
    @pytest.mark.asyncio
    async def test_parses_both_outcomes(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response(SAMPLE_HOLDERS)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_holders("0xabc123")

        assert len(result) == 3
        assert all(isinstance(h, HolderSnapshotData) for h in result)
        up_holders = [h for h in result if h.outcome_index == 0]
        down_holders = [h for h in result if h.outcome_index == 1]
        assert len(up_holders) == 2
        assert len(down_holders) == 1
        assert up_holders[0].wallet == "0xwallet1"
        assert up_holders[0].amount == 5000.0

    @pytest.mark.asyncio
    async def test_empty_market(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_holders("0xabc123")

        assert result == []


# ---------------------------------------------------------------------------
# Tests — fetch_trader_stats
# ---------------------------------------------------------------------------


class TestFetchTraderStats:
    @pytest.mark.asyncio
    async def test_found(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response(SAMPLE_LEADERBOARD)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_trader_stats("0xwallet1")

        assert isinstance(result, TraderStatsData)
        assert result.pnl == 15000.0
        assert result.vol == 120000.0
        assert result.rank == 42
        assert result.verified_badge is True

    @pytest.mark.asyncio
    async def test_not_found(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response([])

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_trader_stats("0xunknown")

        assert result is None


# ---------------------------------------------------------------------------
# Tests — fetch_market_outcome
# ---------------------------------------------------------------------------


class TestFetchMarketOutcome:
    @pytest.mark.asyncio
    async def test_resolved_up(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response(SAMPLE_RESOLVED_MARKET_UP)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_market_outcome("0xabc123")

        assert result == 1  # Up won

    @pytest.mark.asyncio
    async def test_resolved_down(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response(SAMPLE_RESOLVED_MARKET_DOWN)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_market_outcome("0xabc123")

        assert result == 0  # Down won

    @pytest.mark.asyncio
    async def test_unresolved(self):
        collector = SmartMoneyCollector()
        mock_resp = _mock_response(SAMPLE_UNRESOLVED_MARKET)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_market_outcome("0xabc123")

        assert result is None


# ---------------------------------------------------------------------------
# Tests — retry on HTTP error
# ---------------------------------------------------------------------------


class TestRetry:
    @pytest.mark.asyncio
    async def test_retry_on_http_error(self):
        collector = SmartMoneyCollector()
        error_resp = httpx.Response(
            status_code=500,
            request=httpx.Request("GET", "https://fake"),
        )
        ok_resp = _mock_response(SAMPLE_EVENTS)

        with patch("src.data.collectors.smart_money.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.side_effect = [
                httpx.HTTPStatusError("500", request=error_resp.request, response=error_resp),
                ok_resp,
            ]
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_active_markets()

        assert len(result) == 1
        assert instance.get.call_count == 2
