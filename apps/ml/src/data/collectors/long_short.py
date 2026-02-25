"""Long/Short ratio collector — Binance Futures + Bybit.

Binance exposes 3 endpoints (top traders by account, by position, global).
Bybit exposes 1 endpoint (global account ratio).

All endpoints update each hour and require no API key.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.schemas import LongShortData

logger = logging.getLogger(__name__)

BINANCE_ENDPOINTS = {
    "global": "https://fapi.binance.com/futures/data/globalLongShortAccountRatio",
    "top_account": "https://fapi.binance.com/futures/data/topLongShortAccountRatio",
    "top_position": "https://fapi.binance.com/futures/data/topLongShortPositionRatio",
}
BYBIT_URL = "https://api.bybit.com/v5/market/account-ratio"


class LongShortCollector:
    """Fetches the latest Long/Short ratio from Binance and Bybit."""

    def __init__(self, symbol: str = "BTCUSDT", timeout: float = 15.0) -> None:
        self.symbol = symbol
        self.timeout = timeout

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_binance(self, limit: int = 2) -> list[LongShortData]:
        """Fetch latest L/S data from all 3 Binance Futures endpoints."""
        results: list[LongShortData] = []

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for source_name, url in BINANCE_ENDPOINTS.items():
                params = {"symbol": self.symbol, "period": "1h", "limit": limit}
                try:
                    resp = await client.get(url, params=params)
                    resp.raise_for_status()
                    records = resp.json()

                    for rec in records:
                        ts_ms = int(rec.get("timestamp", 0))
                        ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
                        long_r = float(rec.get("longAccount", rec.get("longPosition", 0)))
                        short_r = float(rec.get("shortAccount", rec.get("shortPosition", 0)))
                        ls_r = float(rec.get("longShortRatio", 0))
                        results.append(
                            LongShortData(
                                timestamp=ts,
                                symbol=self.symbol,
                                source=source_name,
                                long_ratio=long_r,
                                short_ratio=short_r,
                                ls_ratio=ls_r,
                            )
                        )
                except Exception:
                    logger.exception("Failed to fetch Binance L/S [%s]", source_name)

        logger.info("Binance L/S: %d records fetched", len(results))
        return results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_bybit(self, limit: int = 2) -> list[LongShortData]:
        """Fetch latest L/S data from Bybit."""
        results: list[LongShortData] = []
        params = {
            "category": "linear",
            "symbol": self.symbol,
            "period": "1h",
            "limit": limit,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(BYBIT_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

        if data.get("retCode") != 0:
            logger.error("Bybit L/S API error: %s", data)
            return results

        for rec in data.get("result", {}).get("list", []):
            ts_ms = int(rec["timestamp"])
            ts = datetime.fromtimestamp(ts_ms / 1000, tz=UTC)
            long_r = float(rec["buyRatio"])
            short_r = float(rec["sellRatio"])
            ls_r = long_r / short_r if short_r > 0 else 1.0
            results.append(
                LongShortData(
                    timestamp=ts,
                    symbol=self.symbol,
                    source="bybit_account",
                    long_ratio=long_r,
                    short_ratio=short_r,
                    ls_ratio=ls_r,
                )
            )

        logger.info("Bybit L/S: %d records fetched", len(results))
        return results

    async def fetch_all(self, limit: int = 2) -> list[LongShortData]:
        """Fetch from both Binance and Bybit. One failure never stops the other."""
        results: list[LongShortData] = []

        try:
            results.extend(await self.fetch_binance(limit=limit))
        except Exception:
            logger.exception("Binance L/S collection failed (non-fatal)")

        try:
            results.extend(await self.fetch_bybit(limit=limit))
        except Exception:
            logger.exception("Bybit L/S collection failed (non-fatal)")

        return results
