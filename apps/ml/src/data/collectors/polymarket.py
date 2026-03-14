"""
Polymarket data collector for BTC hourly up/down contracts.

Uses two APIs:
  - Gamma API (https://gamma-api.polymarket.com) — market discovery, prices
  - CLOB API  (https://clob.polymarket.com)      — orderbook depth, price history

BTC hourly contracts live under series_id=10114 ("BTC Up or Down Hourly").
Each contract resolves based on the Binance BTC/USDT 1h candle:
  - "Up" wins if close >= open (green candle)
  - "Down" wins if close < open (red candle)
"""

from __future__ import annotations

import json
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

from src.data.schemas import PolymarketData

logger = logging.getLogger(__name__)

GAMMA_BASE_URL = "https://gamma-api.polymarket.com"
CLOB_BASE_URL = "https://clob.polymarket.com"

# Series ID for the recurring "BTC Up or Down Hourly" contracts.
BTC_HOURLY_SERIES_ID = "10114"


def _parse_json_field(value: Any) -> list[Any]:
    """Parse a field that may be a JSON-encoded string or already a list."""
    if isinstance(value, str):
        result: list[Any] = json.loads(value)
        return result
    if isinstance(value, list):
        return value
    return []


def _parse_outcome_prices(market: dict[str, Any]) -> dict[str, float]:
    """Extract Up/Down prices from a Gamma API market object.

    Handles both string-encoded and already-parsed outcomes/prices.
    Returns dict with 'up' and 'down' keys.
    """
    outcomes = _parse_json_field(market.get("outcomes", "[]"))
    prices = _parse_json_field(market.get("outcomePrices", "[]"))

    price_map = {name.lower(): float(price) for name, price in zip(outcomes, prices, strict=False)}

    return {
        "up": price_map.get("up", price_map.get("yes", 0.0)),
        "down": price_map.get("down", price_map.get("no", 0.0)),
    }


def _calc_spread(market: dict[str, Any]) -> float:
    """Calculate bid-ask spread from Gamma API bestBid/bestAsk fields."""
    best_bid = float(market.get("bestBid", 0) or 0)
    best_ask = float(market.get("bestAsk", 0) or 0)
    if best_bid > 0 and best_ask > 0:
        return round(best_ask - best_bid, 4)
    return 0.0


class PolymarketCollector:
    """Collects BTC hourly up/down contract data from Polymarket."""

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    # ------------------------------------------------------------------
    # Gamma API — market discovery
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_active_btc_markets(self) -> list[PolymarketData]:
        """Fetch active BTC hourly up/down contracts.

        Queries the Gamma API for the BTC hourly series (series_id=10114).
        Returns PolymarketData for each active (not yet resolved) contract,
        ordered by end date ascending (soonest first).
        """
        params: dict[str, str] = {
            "series_id": BTC_HOURLY_SERIES_ID,
            "active": "true",
            "closed": "false",
            "limit": "24",
            "order": "endDate",
            "ascending": "true",
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{GAMMA_BASE_URL}/events", params=params)
            resp.raise_for_status()

        events = resp.json()
        now = datetime.now(UTC)
        results: list[PolymarketData] = []

        for event in events:
            markets = event.get("markets", [])
            if not markets:
                continue

            market = markets[0]  # Each hourly event has one market

            try:
                prices = _parse_outcome_prices(market)
                results.append(
                    PolymarketData(
                        timestamp=now,
                        contract_id=market["conditionId"],
                        yes_price=prices["up"],
                        no_price=prices["down"],
                        volume=float(market.get("volume", 0) or 0),
                        spread=_calc_spread(market),
                        liquidity=float(market.get("liquidity", 0) or 0),
                    )
                )
            except (KeyError, ValueError, IndexError) as exc:
                logger.warning("Skipping malformed market %s: %s", market.get("id"), exc)
                continue

        return results

    # ------------------------------------------------------------------
    # CLOB API — orderbook & price history
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_orderbook(self, token_id: str) -> dict[str, Any]:
        """Fetch orderbook summary for a CLOB token.

        Args:
            token_id: CLOB token ID (the long numeric string for one side).

        Returns:
            Dict with bids, asks, best_bid, best_ask, spread.
        """
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{CLOB_BASE_URL}/book", params={"token_id": token_id})
            resp.raise_for_status()

        data = resp.json()
        bids = data.get("bids", [])
        asks = data.get("asks", [])

        # CLOB returns bids ascending and asks descending, so best
        # prices (highest bid, lowest ask) are at the end of each list.
        best_bid = max((float(b["price"]) for b in bids), default=0.0)
        best_ask = min((float(a["price"]) for a in asks), default=0.0)
        spread = round(best_ask - best_bid, 4) if (best_bid > 0 and best_ask > 0) else 0.0

        return {
            "bids": bids,
            "asks": asks,
            "best_bid": best_bid,
            "best_ask": best_ask,
            "spread": spread,
        }

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_market_history(
        self,
        token_id: str,
        start_ts: int | None = None,
        end_ts: int | None = None,
        fidelity: int = 1,
    ) -> list[dict[str, Any]]:
        """Fetch price history for a traded token from the CLOB API.

        Args:
            token_id: CLOB token ID.
            start_ts: Start unix timestamp (UTC).
            end_ts: End unix timestamp (UTC).
            fidelity: Data resolution in minutes (default: 1).

        Returns:
            List of {"t": unix_timestamp, "p": price} dicts.
        """
        params: dict[str, Any] = {"market": token_id, "fidelity": fidelity}
        if start_ts is not None:
            params["startTs"] = start_ts
        if end_ts is not None:
            params["endTs"] = end_ts

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{CLOB_BASE_URL}/prices-history", params=params)
            resp.raise_for_status()

        data = resp.json()
        history: list[dict[str, Any]] = data.get("history", [])
        return history
