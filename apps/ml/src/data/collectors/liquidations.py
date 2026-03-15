"""Binance futures liquidations collector (authenticated endpoint).

Uses GET /fapi/v1/forceOrders with X-MBX-APIKEY header for higher rate limits
and more complete data than the public allForceOrders endpoint.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.schemas import LiquidationData

logger = logging.getLogger(__name__)

FUTURES_BASE_URL = "https://fapi.binance.com"


class LiquidationsCollector:
    """Fetches recent liquidations via authenticated Binance futures endpoint."""

    def __init__(
        self,
        symbol: str = "BTCUSDT",
        timeout: float = 10.0,
        api_key: str | None = None,
    ) -> None:
        self.symbol = symbol
        self.timeout = timeout
        self.api_key = api_key or os.environ.get("BINANCE_API_KEY", "")

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(httpx.TransportError),
        reraise=True,
    )
    async def fetch_recent_liquidations(
        self,
        limit: int = 1000,
    ) -> list[LiquidationData]:
        """Fetch recent forced liquidation orders.

        Uses the authenticated /fapi/v1/forceOrders endpoint.
        Returns empty list on HTTP errors (best-effort).
        """
        params: dict[str, Any] = {
            "symbol": self.symbol,
            "limit": min(limit, 1000),
        }
        headers: dict[str, str] = {}
        if self.api_key:
            headers["X-MBX-APIKEY"] = self.api_key

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{FUTURES_BASE_URL}/fapi/v1/forceOrders",
                params=params,
                headers=headers,
            )
            if resp.status_code >= 400:
                logger.warning(
                    "forceOrders returned %d: %s",
                    resp.status_code,
                    resp.text[:200],
                )
                return []

        data = resp.json()
        result: list[LiquidationData] = []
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
