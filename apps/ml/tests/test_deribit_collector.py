"""Tests for DeribitCollector — options summary fetching and metric computation."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.data.collectors.deribit import (
    DeribitCollector,
    _compute_summary,
    _parse_instrument_name,
)
from src.data.schemas import DeribitOptionsData


def _mock_response(json_data, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("GET", "https://fake"),
    )


SAMPLE_INSTRUMENTS = [
    {
        "instrument_name": "BTC-28MAR26-90000-C",
        "mark_iv": 55.0,
        "volume": 100.0,
        "open_interest": 500.0,
        "underlying_price": 85000.0,
    },
    {
        "instrument_name": "BTC-28MAR26-90000-P",
        "mark_iv": 60.0,
        "volume": 80.0,
        "open_interest": 400.0,
        "underlying_price": 85000.0,
    },
    {
        "instrument_name": "BTC-28MAR26-85000-C",
        "mark_iv": 50.0,
        "volume": 200.0,
        "open_interest": 1000.0,
        "underlying_price": 85000.0,
    },
    {
        "instrument_name": "BTC-28MAR26-80000-P",
        "mark_iv": 65.0,
        "volume": 50.0,
        "open_interest": 300.0,
        "underlying_price": 85000.0,
    },
]


class TestParseInstrumentName:
    def test_valid_call(self):
        result = _parse_instrument_name("BTC-28MAR26-90000-C")
        assert result == ("28MAR26", "C", 90000.0)

    def test_valid_put(self):
        result = _parse_instrument_name("BTC-28MAR26-80000-P")
        assert result == ("28MAR26", "P", 80000.0)

    def test_invalid_format(self):
        assert _parse_instrument_name("INVALID") is None

    def test_invalid_strike(self):
        assert _parse_instrument_name("BTC-28MAR26-abc-C") is None


class TestComputeSummary:
    def test_basic_summary(self):
        pcr, _skew, atm_iv, total_oi, put_vol, call_vol = _compute_summary(
            SAMPLE_INSTRUMENTS, 85000.0
        )
        # 2 puts, 2 calls → pcr = 1.0
        assert pcr == pytest.approx(1.0)
        assert put_vol == pytest.approx(130.0)  # 80 + 50
        assert call_vol == pytest.approx(300.0)  # 100 + 200
        assert total_oi == pytest.approx(2200.0)  # 500+400+1000+300
        # ATM IV: closest call to 85000 is strike=85000 with IV=50
        assert atm_iv == pytest.approx(50.0)

    def test_no_instruments(self):
        pcr, _skew, atm_iv, total_oi, _put_vol, _call_vol = _compute_summary([], 85000.0)
        assert pcr is None
        assert atm_iv is None
        assert total_oi == 0.0


class TestDeribitCollector:
    @pytest.mark.asyncio
    async def test_fetch_returns_options_data(self):
        collector = DeribitCollector()
        mock_resp = _mock_response({"result": SAMPLE_INSTRUMENTS})

        with patch("src.data.collectors.deribit.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_deribit_options()

        assert isinstance(result, DeribitOptionsData)
        assert result.currency == "BTC"
        assert result.put_call_ratio == pytest.approx(1.0)
        assert result.total_open_interest == pytest.approx(2200.0)
        assert result.put_volume == pytest.approx(130.0)
        assert result.call_volume == pytest.approx(300.0)

    @pytest.mark.asyncio
    async def test_empty_result_returns_none(self):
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

    @pytest.mark.asyncio
    async def test_no_underlying_price_returns_none(self):
        collector = DeribitCollector()
        instruments = [
            {
                "instrument_name": "BTC-28MAR26-90000-C",
                "mark_iv": 55.0,
                "volume": 100.0,
                "open_interest": 500.0,
                # No underlying_price field
            }
        ]
        mock_resp = _mock_response({"result": instruments})

        with patch("src.data.collectors.deribit.httpx.AsyncClient") as MockClient:
            instance = AsyncMock()
            instance.get.return_value = mock_resp
            instance.__aenter__ = AsyncMock(return_value=instance)
            instance.__aexit__ = AsyncMock(return_value=False)
            MockClient.return_value = instance

            result = await collector.fetch_deribit_options()

        assert result is None
