"""
Binance data collector.

Uses the public REST API (no auth required for market data).
Endpoints:
  - GET /api/v3/klines        — Spot OHLCV candlesticks (BTCUSDT)
  - GET /fapi/v1/fundingRate  — Perpetual futures funding rates
  - GET /fapi/v1/ticker/24hr  — 24h rolling statistics
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.schemas import FundingRateData, OHLCVData

logger = logging.getLogger(__name__)

SPOT_BASE_URL = "https://api.binance.com"
FUTURES_BASE_URL = "https://fapi.binance.com"
MAX_KLINES_PER_REQUEST = 1000
DEFAULT_SYMBOL = "BTCUSDT"


def _ms(dt: datetime) -> int:
    """Convert datetime to Binance millisecond timestamp."""
    return int(dt.timestamp() * 1000)


def _parse_kline(
    raw: list[Any], symbol: str = DEFAULT_SYMBOL, interval: str = "5m"
) -> OHLCVData:
    """Parse a single Binance kline array into OHLCVData."""
    volume = float(raw[5])
    taker_buy_vol = float(raw[9])
    return OHLCVData(
        timestamp=datetime.fromtimestamp(raw[0] / 1000, tz=timezone.utc),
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


class BinanceCollector:
    """Collects OHLCV and funding rate data from Binance."""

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
            # Move start to 1ms after the last candle to avoid duplicates
            last_ts = batch[-1].timestamp
            current_start = datetime.fromtimestamp(
                last_ts.timestamp() + 0.001, tz=timezone.utc
            )

            logger.debug(
                "Fetched %d klines, total so far: %d", len(batch), len(all_klines)
            )

            # Binance returned fewer than requested → we've reached the end
            if len(batch) < MAX_KLINES_PER_REQUEST:
                break

        return all_klines

    # ------------------------------------------------------------------
    # Funding rate
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_funding_rate(self) -> FundingRateData | None:
        """Fetch the most recent funding rate for the perpetual futures contract."""
        params: dict[str, Any] = {"symbol": self.symbol, "limit": 1}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/fapi/v1/fundingRate", params=params
            )
            resp.raise_for_status()

        data = resp.json()
        if not data:
            return None

        entry = data[0]
        return FundingRateData(
            timestamp=datetime.fromtimestamp(
                int(entry["fundingTime"]) / 1000, tz=timezone.utc
            ),
            symbol=self.symbol,
            funding_rate=float(entry["fundingRate"]),
            mark_price=float(entry.get("markPrice", 0)),
            index_price=0.0,  # Not always in this endpoint
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_funding_rate_history(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 100,
    ) -> list[FundingRateData]:
        """Fetch historical funding rates."""
        params: dict[str, Any] = {"symbol": self.symbol, "limit": min(limit, 1000)}
        if start_time:
            params["startTime"] = _ms(start_time)
        if end_time:
            params["endTime"] = _ms(end_time)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/fapi/v1/fundingRate", params=params
            )
            resp.raise_for_status()

        data = resp.json()
        return [
            FundingRateData(
                timestamp=datetime.fromtimestamp(
                    int(entry["fundingTime"]) / 1000, tz=timezone.utc
                ),
                symbol=self.symbol,
                funding_rate=float(entry["fundingRate"]),
                mark_price=float(entry.get("markPrice", 0)),
                index_price=0.0,
            )
            for entry in data
        ]

    # ------------------------------------------------------------------
    # 24h stats
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_24h_stats(self) -> dict[str, Any]:
        """Fetch 24h rolling window statistics for the futures contract."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/fapi/v1/ticker/24hr",
                params={"symbol": self.symbol},
            )
            resp.raise_for_status()

        raw = resp.json()
        return {
            "symbol": raw["symbol"],
            "price_change": float(raw["priceChange"]),
            "price_change_percent": float(raw["priceChangePercent"]),
            "weighted_avg_price": float(raw["weightedAvgPrice"]),
            "last_price": float(raw["lastPrice"]),
            "volume": float(raw["volume"]),
            "quote_volume": float(raw["quoteVolume"]),
            "high_price": float(raw["highPrice"]),
            "low_price": float(raw["lowPrice"]),
            "count": int(raw["count"]),
        }
