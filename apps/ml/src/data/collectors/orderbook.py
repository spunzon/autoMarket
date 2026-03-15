"""Binance order book depth collector.

Fetches the spot order book (BTCUSDT) and computes imbalance metrics
at 0.5%, 1%, and 2% depth bands around the mid price.

API: GET https://api.binance.com/api/v3/depth?symbol=BTCUSDT&limit=500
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

from src.data.schemas import OrderbookData

logger = logging.getLogger(__name__)

SPOT_BASE_URL = "https://api.binance.com"


def _compute_imbalance(bid_vol: float, ask_vol: float) -> float:
    """Compute imbalance ratio in [-1, 1]. Returns 0 if both sides empty."""
    total = bid_vol + ask_vol
    if total == 0:
        return 0.0
    return (bid_vol - ask_vol) / total


def _aggregate_depth(
    bids: list[list[str]],
    asks: list[list[str]],
    mid_price: float,
    pct: float,
) -> tuple[float, float, float, int, int]:
    """Sum volume and count levels within ±pct% of mid price.

    Returns (bid_vol, ask_vol, imbalance, bid_levels, ask_levels).
    """
    lower = mid_price * (1 - pct / 100)
    upper = mid_price * (1 + pct / 100)

    bid_vol = 0.0
    bid_levels = 0
    for price_s, qty_s in bids:
        price = float(price_s)
        if price < lower:
            break
        bid_vol += float(qty_s)
        bid_levels += 1

    ask_vol = 0.0
    ask_levels = 0
    for price_s, qty_s in asks:
        price = float(price_s)
        if price > upper:
            break
        ask_vol += float(qty_s)
        ask_levels += 1

    return bid_vol, ask_vol, _compute_imbalance(bid_vol, ask_vol), bid_levels, ask_levels


class OrderbookCollector:
    """Collects Binance spot order book and computes imbalance metrics."""

    def __init__(self, symbol: str = "BTCUSDT", timeout: float = 10.0) -> None:
        self.symbol = symbol
        self.timeout = timeout

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_orderbook_snapshot(self) -> OrderbookData | None:
        """Fetch order book and return aggregated imbalance snapshot."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{SPOT_BASE_URL}/api/v3/depth",
                params={"symbol": self.symbol, "limit": 500},
            )
            resp.raise_for_status()

        data = resp.json()
        bids = data.get("bids", [])
        asks = data.get("asks", [])

        if not bids or not asks:
            logger.warning("Empty order book for %s", self.symbol)
            return None

        best_bid = float(bids[0][0])
        best_ask = float(asks[0][0])
        mid_price = (best_bid + best_ask) / 2

        bv05, av05, imb05, bl05, al05 = _aggregate_depth(bids, asks, mid_price, 0.5)
        bv1, av1, imb1, _, _ = _aggregate_depth(bids, asks, mid_price, 1.0)
        bv2, av2, imb2, _, _ = _aggregate_depth(bids, asks, mid_price, 2.0)

        return OrderbookData(
            timestamp=datetime.now(UTC),
            symbol=self.symbol,
            mid_price=mid_price,
            bid_vol_05pct=bv05,
            ask_vol_05pct=av05,
            imbalance_05pct=imb05,
            bid_vol_1pct=bv1,
            ask_vol_1pct=av1,
            imbalance_1pct=imb1,
            bid_vol_2pct=bv2,
            ask_vol_2pct=av2,
            imbalance_2pct=imb2,
            bid_levels_05pct=bl05,
            ask_levels_05pct=al05,
        )
