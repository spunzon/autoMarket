"""
Binance data collector.

Uses the public REST API (no auth required for market data).
Endpoints:
  - GET /api/v3/klines        — Spot OHLCV candlesticks (BTCUSDT)
  - GET /fapi/v1/fundingRate  — Perpetual futures funding rates
  - GET /fapi/v1/ticker/24hr  — 24h rolling statistics

Derivatives methods (funding, OI, liquidations, stats) are in
binance_derivatives.py via BinanceDerivativesMixin.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.collectors.binance_derivatives import (
    FUTURES_BASE_URL,
    BinanceDerivativesMixin,
)
from src.data.schemas import OHLCVData

logger = logging.getLogger(__name__)

SPOT_BASE_URL = "https://api.binance.com"
MAX_KLINES_PER_REQUEST = 1000
DEFAULT_SYMBOL = "BTCUSDT"


def _ms(dt: datetime) -> int:
    """Convert datetime to Binance millisecond timestamp."""
    return int(dt.timestamp() * 1000)


def _parse_kline(raw: list[Any], symbol: str = DEFAULT_SYMBOL, interval: str = "5m") -> OHLCVData:
    """Parse a single Binance kline array into OHLCVData."""
    volume = float(raw[5])
    taker_buy_vol = float(raw[9])
    return OHLCVData(
        timestamp=datetime.fromtimestamp(raw[0] / 1000, tz=UTC),
        symbol=symbol,
        interval=interval,
        open=float(raw[1]),
        high=float(raw[2]),
        low=float(raw[3]),
        close=float(raw[4]),
        volume=volume,
        quote_volume=float(raw[7]),
        taker_buy_volume=taker_buy_vol,
        taker_sell_volume=volume - taker_buy_vol,
        num_trades=int(raw[8]),
    )


class BinanceCollector(BinanceDerivativesMixin):
    """Collects OHLCV, funding rate, OI, and liquidation data from Binance."""

    def __init__(
        self,
        symbol: str = DEFAULT_SYMBOL,
        timeout: float = 10.0,
    ) -> None:
        self.symbol = symbol
        self.timeout = timeout

    # ------------------------------------------------------------------
    # OHLCV klines
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_klines(
        self,
        interval: str = "5m",
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = MAX_KLINES_PER_REQUEST,
    ) -> list[OHLCVData]:
        """Fetch OHLCV candlesticks.

        Args:
            interval: Candle interval (1m, 5m, 15m, 1h, 4h, 1d, ...).
            start_time: Start of the window (inclusive). UTC.
            end_time: End of the window (inclusive). UTC.
            limit: Max candles per request (Binance max 1000).

        Returns:
            List of OHLCVData sorted by timestamp ascending.
        """
        params: dict[str, Any] = {
            "symbol": self.symbol,
            "interval": interval,
            "limit": min(limit, MAX_KLINES_PER_REQUEST),
        }
        if start_time:
            params["startTime"] = _ms(start_time)
        if end_time:
            params["endTime"] = _ms(end_time)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{SPOT_BASE_URL}/api/v3/klines", params=params)
            resp.raise_for_status()

        data = resp.json()
        return [_parse_kline(k, self.symbol, interval) for k in data]

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_perp_klines(
        self,
        interval: str = "5m",
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = MAX_KLINES_PER_REQUEST,
    ) -> list[OHLCVData]:
        """Fetch perpetual futures klines from fapi.binance.com.

        Returns OHLCVData with symbol='BTCUSDT_PERP'.
        """
        params: dict[str, Any] = {
            "symbol": self.symbol,
            "interval": interval,
            "limit": min(limit, MAX_KLINES_PER_REQUEST),
        }
        if start_time:
            params["startTime"] = _ms(start_time)
        if end_time:
            params["endTime"] = _ms(end_time)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{FUTURES_BASE_URL}/fapi/v1/klines", params=params)
            resp.raise_for_status()

        data = resp.json()
        perp_symbol = f"{self.symbol}_PERP"
        return [_parse_kline(k, perp_symbol, interval) for k in data]

    async def fetch_klines_paginated(
        self,
        interval: str,
        start_time: datetime,
        end_time: datetime,
    ) -> list[OHLCVData]:
        """Fetch klines with automatic pagination for large ranges.

        Binance returns max 1000 candles per request, so we page forward.
        """
        all_klines: list[OHLCVData] = []
        current_start = start_time

        while current_start < end_time:
            batch = await self.fetch_klines(
                interval=interval,
                start_time=current_start,
                end_time=end_time,
                limit=MAX_KLINES_PER_REQUEST,
            )
            if not batch:
                break

            all_klines.extend(batch)
            last_ts = batch[-1].timestamp
            current_start = datetime.fromtimestamp(last_ts.timestamp() + 0.001, tz=UTC)

            logger.debug(
                "Fetched %d klines, total so far: %d",
                len(batch),
                len(all_klines),
            )

            if len(batch) < MAX_KLINES_PER_REQUEST:
                break

        return all_klines
