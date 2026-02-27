"""Smart money positioning collector — Polymarket holders & trader stats.

Fetches:
  - Active BTC markets from Gamma API (hourly or 5-minute series)
  - Top holders per market from Data API
  - Trader PnL/vol from Data API leaderboard
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.schemas import HolderSnapshotData, TraderStatsData

logger = logging.getLogger(__name__)

DATA_API_BASE = "https://data-api.polymarket.com"
GAMMA_BASE_URL = "https://gamma-api.polymarket.com"
CLOB_BASE_URL = "https://clob.polymarket.com"
BTC_HOURLY_SERIES_ID = "10114"
BTC_5M_SERIES_ID = "10684"
HOLDER_LIMIT = 20
REQUEST_DELAY_S = 0.1


def _parse_json_field(value: Any) -> list[Any]:
    if isinstance(value, str):
        return list(json.loads(value))
    if isinstance(value, list):
        return value
    return []


class SmartMoneyCollector:
    """Collects holders and trader stats from Polymarket Data API."""

    def __init__(
        self,
        series_id: str = BTC_HOURLY_SERIES_ID,
        timeout: float = 10.0,
    ) -> None:
        self.series_id = series_id
        self.timeout = timeout

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_active_markets(self) -> list[dict[str, Any]]:
        """Fetch active BTC up/down events from Gamma API.

        Returns list of dicts with keys: conditionId, endDate,
        outcomePrices, volume, title, outcomes.
        """
        params: dict[str, str] = {
            "series_id": self.series_id,
            "active": "true",
            "closed": "false",
            "limit": "24",
            "order": "endDate",
            "ascending": "true",
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{GAMMA_BASE_URL}/events", params=params)
            resp.raise_for_status()

        events: list[dict[str, Any]] = resp.json()
        results: list[dict[str, Any]] = []

        for event in events:
            markets = event.get("markets", [])
            if not markets:
                continue
            market = markets[0]
            try:
                outcomes = _parse_json_field(market.get("outcomes", "[]"))
                prices = _parse_json_field(market.get("outcomePrices", "[]"))
                price_map = {
                    name.lower(): float(p) for name, p in zip(outcomes, prices, strict=False)
                }
                clob_ids = _parse_json_field(market.get("clobTokenIds", "[]"))
                token_map = {
                    name.lower(): tid for name, tid in zip(outcomes, clob_ids, strict=False)
                }
                results.append(
                    {
                        "conditionId": market["conditionId"],
                        "title": event.get("title", market.get("question", "")),
                        "endDate": market.get("endDate", ""),
                        "volume": float(market.get("volume", 0) or 0),
                        "up_price": price_map.get("up", price_map.get("yes", 0.0)),
                        "down_price": price_map.get("down", price_map.get("no", 0.0)),
                        "up_token_id": token_map.get("up", token_map.get("yes", "")),
                        "down_token_id": token_map.get("down", token_map.get("no", "")),
                    }
                )
            except (KeyError, ValueError) as exc:
                logger.warning("Skipping malformed event: %s", exc)

        return results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_holders(self, condition_id: str) -> list[HolderSnapshotData]:
        """Fetch top holders for a market from Data API.

        Returns list of HolderSnapshotData (both Up and Down outcomes).
        """
        params = {"market": condition_id, "limit": str(HOLDER_LIMIT)}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{DATA_API_BASE}/holders", params=params)
            resp.raise_for_status()

        data: list[dict[str, Any]] = resp.json()
        results: list[HolderSnapshotData] = []

        for token_entry in data:
            holders = token_entry.get("holders", [])
            for h in holders:
                try:
                    results.append(
                        HolderSnapshotData(
                            wallet=h["proxyWallet"],
                            outcome_index=int(h.get("outcomeIndex", 0)),
                            amount=float(h.get("amount", 0)),
                            name=h.get("name", ""),
                            pseudonym=h.get("pseudonym", ""),
                        )
                    )
                except (KeyError, ValueError) as exc:
                    logger.warning("Skipping malformed holder: %s", exc)

        return results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_trader_stats(self, wallet: str) -> TraderStatsData | None:
        """Fetch trader PnL/vol from leaderboard. Returns None if not found."""
        params = {"user": wallet}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{DATA_API_BASE}/v1/leaderboard", params=params)
            resp.raise_for_status()

        data: list[dict[str, Any]] = resp.json()
        if not data:
            return None

        entry = data[0]
        return TraderStatsData(
            wallet=entry.get("proxyWallet", wallet),
            pnl=float(entry.get("pnl", 0)),
            vol=float(entry.get("vol", 0)),
            rank=int(entry["rank"]) if entry.get("rank") else None,
            verified_badge=bool(entry.get("verifiedBadge", False)),
        )

    async def fetch_multiple_trader_stats(self, wallets: list[str]) -> list[TraderStatsData]:
        """Fetch stats for multiple wallets with rate-limit delay."""
        results: list[TraderStatsData] = []
        for wallet in wallets:
            try:
                stats = await self.fetch_trader_stats(wallet)
                if stats:
                    results.append(stats)
            except Exception:
                logger.warning("Failed to fetch stats for %s", wallet)
            await asyncio.sleep(REQUEST_DELAY_S)
        return results

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_market_outcome(self, condition_id: str) -> int | None:
        """Check if a market is resolved. Returns 1 (Up won) or 0 (Down won).

        Uses CLOB API (not Gamma) because Gamma's /markets?condition_id=
        can return the wrong market for 5m series condition IDs.
        """
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{CLOB_BASE_URL}/markets/{condition_id}")
            resp.raise_for_status()

        market: dict[str, Any] = resp.json()
        if not market.get("closed"):
            return None

        tokens = market.get("tokens", [])
        winner_map = {t["outcome"].lower(): t.get("winner") for t in tokens}

        if winner_map.get("up") is True:
            return 1
        if winner_map.get("down") is True:
            return 0
        # Fallback for Yes/No markets
        if winner_map.get("yes") is True:
            return 1
        if winner_map.get("no") is True:
            return 0
        return None  # Not yet resolved
