"""Collector for BTC Touch Price Monthly markets (series 10016).

"Will Bitcoin hit $X by end of month?" — binary barrier option.
Fetches historical resolved and active markets from Gamma API.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.schemas import TouchMarketData  # noqa: F401

logger = logging.getLogger(__name__)

GAMMA_BASE_URL = "https://gamma-api.polymarket.com"
BTC_TOUCH_SERIES_ID = "10016"

# Regex to extract dollar amount from title like
# "Will Bitcoin hit $75000 by end of February?"
_TARGET_PRICE_RE = re.compile(r"\$([0-9,]+(?:\.\d+)?)")


def parse_target_price(title: str) -> float | None:
    """Extract target price from market title. Returns None if no match."""
    match = _TARGET_PRICE_RE.search(title)
    if not match:
        return None
    return float(match.group(1).replace(",", ""))


def _parse_json_field(value: Any) -> list[Any]:
    if isinstance(value, str):
        return list(json.loads(value))
    if isinstance(value, list):
        return value
    return []


class TouchMarketCollector:
    """Fetches BTC Touch Price Monthly markets from Gamma API."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = timeout

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def _fetch_page(
        self,
        closed: bool,
        offset: int = 0,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Fetch one page of events from Gamma API."""
        params: dict[str, str] = {
            "series_id": BTC_TOUCH_SERIES_ID,
            "limit": str(limit),
            "offset": str(offset),
        }
        if closed:
            params["closed"] = "true"
        else:
            params["active"] = "true"
            params["closed"] = "false"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{GAMMA_BASE_URL}/events", params=params)
            resp.raise_for_status()

        result: list[dict[str, Any]] = resp.json()
        return result

    async def fetch_resolved_markets(self) -> list[dict[str, Any]]:
        """Fetch ALL resolved markets from series 10016, paginating."""
        all_markets: list[dict[str, Any]] = []
        offset = 0
        page_size = 100

        while True:
            events = await self._fetch_page(closed=True, offset=offset, limit=page_size)
            if not events:
                break

            for event in events:
                parsed_list = self._parse_event_all_markets(event, resolved=True)
                all_markets.extend(parsed_list)

            logger.info(
                "Fetched page offset=%d, got %d events, total=%d markets",
                offset,
                len(events),
                len(all_markets),
            )

            if len(events) < page_size:
                break
            offset += page_size

        return all_markets

    async def fetch_active_markets(self) -> list[dict[str, Any]]:
        """Fetch currently active (unresolved) markets."""
        events = await self._fetch_page(closed=False, limit=100)
        results: list[dict[str, Any]] = []
        for event in events:
            parsed = self._parse_event_all_markets(event, resolved=False)
            results.extend(parsed)
        return results

    def _parse_event_all_markets(self, event: dict[str, Any], resolved: bool) -> list[dict[str, Any]]:
        """Parse ALL markets within a Gamma API event into flat dicts."""
        results = []
        for market in event.get("markets", []):
            # Use market question for price, fall back to event title
            title = market.get("question", event.get("title", ""))
            target = parse_target_price(title)
            if target is None:
                continue
            parsed = self._parse_single_market(event, market, target, resolved)
            if parsed:
                results.append(parsed)
        return results

    def _parse_single_market(
        self,
        event: dict[str, Any],
        market: dict[str, Any],
        target: float,
        resolved: bool,
    ) -> dict[str, Any] | None:
        """Parse one market dict into flat structure."""
        condition_id = market.get("conditionId", "")
        end_date = market.get("endDate", "")
        creation_date = market.get("createdAt", event.get("startDate", ""))

        outcome: int | None = None
        if resolved:
            last = market.get("lastTradePrice")
            if last is not None:
                last_f = float(last)
                if last_f >= 0.95:
                    outcome = 1
                elif last_f <= 0.05:
                    outcome = 0
            if outcome is None:
                prices = _parse_json_field(market.get("outcomePrices", "[]"))
                outcomes_list = _parse_json_field(market.get("outcomes", "[]"))
                price_map = {n.lower(): float(p) for n, p in zip(outcomes_list, prices, strict=False)}
                yes_price = price_map.get("yes", 0.0)
                if yes_price > 0.9:
                    outcome = 1
                elif yes_price < 0.1:
                    outcome = 0

        market_price: float | None = None
        if not resolved:
            prices = _parse_json_field(market.get("outcomePrices", "[]"))
            outcomes_list = _parse_json_field(market.get("outcomes", "[]"))
            price_map = {n.lower(): float(p) for n, p in zip(outcomes_list, prices, strict=False)}
            market_price = price_map.get("yes") or market.get("lastTradePrice")
            if market_price:
                market_price = float(market_price)

        return {
            "condition_id": condition_id,
            "market_title": title if (title := market.get("question", "")) else event.get("title", ""),
            "target_price": target,
            "end_date": end_date,
            "creation_date": creation_date,
            "resolved": resolved,
            "outcome": outcome,
            "market_price_at_snapshot": market_price,
        }

    def _parse_event(self, event: dict[str, Any], resolved: bool) -> dict[str, Any] | None:
        """Parse a Gamma API event into a flat market dict."""
        markets = event.get("markets", [])
        if not markets:
            return None

        market = markets[0]
        title = event.get("title", market.get("question", ""))
        target = parse_target_price(title)
        if target is None:
            logger.debug("Could not parse target from: %s", title)
            return None

        condition_id = market.get("conditionId", "")
        end_date = market.get("endDate", "")
        creation_date = market.get("createdAt", "")

        # Determine outcome for resolved markets
        outcome: int | None = None
        if resolved:
            outcomes_list = _parse_json_field(market.get("outcomes", "[]"))
            prices = _parse_json_field(market.get("outcomePrices", "[]"))
            price_map = {
                name.lower(): float(p) for name, p in zip(outcomes_list, prices, strict=False)
            }
            # For touch markets: Yes means touched, No means didn't
            # Prefer lastTradePrice (most reliable for closed markets)
            last = market.get("lastTradePrice")
            if last is not None:
                last_f = float(last)
                if last_f >= 0.95:
                    outcome = 1
                elif last_f <= 0.05:
                    outcome = 0
            # Fallback: outcomePrices
            if outcome is None:
                yes_price = price_map.get("yes", 0.0)
                if yes_price > 0.9:
                    outcome = 1
                elif yes_price < 0.1:
                    outcome = 0
            # Last resort: resolved field
            if outcome is None:
                if market.get("resolved") == "Yes":
                    outcome = 1
                elif market.get("resolved") == "No":
                    outcome = 0

        # Get market price (last trade or midpoint)
        market_price: float | None = None
        if not resolved:
            outcomes_list = _parse_json_field(market.get("outcomes", "[]"))
            prices = _parse_json_field(market.get("outcomePrices", "[]"))
            price_map = {
                name.lower(): float(p) for name, p in zip(outcomes_list, prices, strict=False)
            }
            market_price = price_map.get("yes")
        else:
            # For resolved, try lastTradePrice or bestBid
            ltp = market.get("lastTradePrice")
            if ltp is not None:
                with contextlib.suppress(TypeError, ValueError):
                    market_price = float(ltp)

        return {
            "condition_id": condition_id,
            "title": title,
            "end_date": end_date,
            "creation_date": creation_date,
            "target_price": target,
            "resolved": resolved,
            "outcome": outcome,
            "market_price": market_price,
            "volume": float(market.get("volume", 0) or 0),
        }
