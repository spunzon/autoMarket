"""Binance derivatives data: funding rates, open interest, liquidations, 24h stats.

Split from binance.py to keep files under 300 lines.
These methods extend BinanceCollectorBase via mixin.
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

from src.data.schemas import FundingRateData, LiquidationData, OpenInterestData

logger = logging.getLogger(__name__)

FUTURES_BASE_URL = "https://fapi.binance.com"


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


class BinanceDerivativesMixin:
    """Mixin providing derivatives endpoints for BinanceCollector."""

    symbol: str
    timeout: float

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
            resp = await client.get(f"{FUTURES_BASE_URL}/fapi/v1/fundingRate", params=params)
            resp.raise_for_status()

        data = resp.json()
        if not data:
            return None

        entry = data[0]
        return FundingRateData(
            timestamp=datetime.fromtimestamp(int(entry["fundingTime"]) / 1000, tz=UTC),
            symbol=self.symbol,
            funding_rate=float(entry["fundingRate"]),
            mark_price=float(entry.get("markPrice", 0)),
            index_price=0.0,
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
        params: dict[str, Any] = {
            "symbol": self.symbol,
            "limit": min(limit, 1000),
        }
        if start_time:
            params["startTime"] = _ms(start_time)
        if end_time:
            params["endTime"] = _ms(end_time)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{FUTURES_BASE_URL}/fapi/v1/fundingRate", params=params)
            resp.raise_for_status()

        data = resp.json()
        return [
            FundingRateData(
                timestamp=datetime.fromtimestamp(int(entry["fundingTime"]) / 1000, tz=UTC),
                symbol=self.symbol,
                funding_rate=float(entry["fundingRate"]),
                mark_price=float(entry.get("markPrice", 0)),
                index_price=0.0,
            )
            for entry in data
        ]

    # ------------------------------------------------------------------
    # Open Interest
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_open_interest(self) -> OpenInterestData | None:
        """Fetch current open interest for perpetual futures."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/fapi/v1/openInterest",
                params={"symbol": self.symbol},
            )
            resp.raise_for_status()

        raw = resp.json()
        if not raw:
            return None

        return OpenInterestData(
            timestamp=datetime.fromtimestamp(int(raw["time"]) / 1000, tz=UTC),
            symbol=self.symbol,
            open_interest=float(raw["openInterest"]),
            sum_open_interest_value=0.0,
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_open_interest_history(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        period: str = "1h",
        limit: int = 500,
    ) -> list[OpenInterestData]:
        """Fetch historical open interest (for backfill).

        period: 5m, 15m, 30m, 1h, 2h, 4h, 6h, 12h, 1d
        limit: max 500 per request
        """
        params: dict[str, Any] = {
            "symbol": self.symbol,
            "period": period,
            "limit": min(limit, 500),
        }
        if start_time:
            params["startTime"] = _ms(start_time)
        if end_time:
            params["endTime"] = _ms(end_time)

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/futures/data/openInterestHist",
                params=params,
            )
            resp.raise_for_status()

        data = resp.json()
        return [
            OpenInterestData(
                timestamp=datetime.fromtimestamp(int(entry["timestamp"]) / 1000, tz=UTC),
                symbol=self.symbol,
                open_interest=float(entry["sumOpenInterest"]),
                sum_open_interest_value=float(entry["sumOpenInterestValue"]),
            )
            for entry in data
        ]

    # ------------------------------------------------------------------
    # Liquidations
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(httpx.TransportError),
        reraise=True,
    )
    async def fetch_recent_liquidations(self, limit: int = 100) -> list[LiquidationData]:
        """Fetch recent forced liquidation orders.

        Returns empty list on any HTTP error (best-effort data).
        """
        params: dict[str, Any] = {
            "symbol": self.symbol,
            "limit": min(limit, 1000),
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/fapi/v1/allForceOrders",
                params=params,
            )
            if resp.status_code >= 400:
                logger.warning(
                    "allForceOrders returned %d: %s",
                    resp.status_code,
                    resp.text[:200],
                )
                return []
            resp.raise_for_status()

        data = resp.json()
        result = []
        for entry in data:
            try:
                ts = datetime.fromtimestamp(int(entry["time"]) / 1000, tz=UTC)
                qty = float(entry.get("executedQty", entry.get("origQty", 0)))
                price = float(entry.get("averagePrice", entry.get("price", 0)))
                result.append(
                    LiquidationData(
                        timestamp=ts,
                        symbol=self.symbol,
                        side=entry["side"],
                        qty=qty,
                        price=price,
                        notional=qty * price,
                    )
                )
            except (KeyError, ValueError, TypeError):
                continue
        return result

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
