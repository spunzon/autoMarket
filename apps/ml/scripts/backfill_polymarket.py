#!/usr/bin/env python
"""Backfill historical Polymarket BTC hourly contract data into PostgreSQL.

Discovers all resolved BTC hourly contracts via the Gamma API, then fetches
price history for each from the CLOB API using explicit startTs/endTs
(chunked into 15-day windows to avoid empty responses on resolved markets).

Only stores data actually available from the API — spread and liquidity are
set to None since they are not available historically.

Usage (inside ml-api container):
    python scripts/backfill_polymarket.py
    python scripts/backfill_polymarket.py --days 30
    python scripts/backfill_polymarket.py --days 90 --fidelity 1

Idempotent: uses upsert (ON CONFLICT DO UPDATE), safe to run multiple times.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.data.collectors.polymarket import (
    BTC_HOURLY_SERIES_ID,
    GAMMA_BASE_URL,
    CLOB_BASE_URL,
    _parse_json_field,
)
from src.data.db.queries import upsert_polymarket
from src.data.db.session import SessionLocal
from src.data.schemas import PolymarketData

logger = logging.getLogger(__name__)

# Polymarket API is not documented with strict rate limits,
# but we stay polite: 200ms between requests.
REQUEST_DELAY_S = 0.2

# Gamma API pagination
GAMMA_PAGE_LIMIT = 100

# CLOB /prices-history can be unreliable for long ranges on resolved markets.
# We chunk into windows of this many seconds (15 days).
CLOB_CHUNK_SECONDS = 15 * 24 * 3600


def _progress_bar(current: int, total: int, width: int = 40) -> str:
    """Render a simple ASCII progress bar."""
    pct = min(1.0, current / max(total, 1))
    filled = int(width * pct)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct:6.1%}"


# ------------------------------------------------------------------
# Gamma API: discover resolved contracts
# ------------------------------------------------------------------


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
    reraise=True,
)
async def _fetch_gamma_page(
    client: httpx.AsyncClient,
    offset: int,
    cutoff: datetime,
) -> list[dict[str, Any]]:
    """Fetch one page of resolved BTC hourly events from Gamma API."""
    params: dict[str, str] = {
        "series_id": BTC_HOURLY_SERIES_ID,
        "closed": "true",
        "limit": str(GAMMA_PAGE_LIMIT),
        "offset": str(offset),
        "order": "endDate",
        "ascending": "false",
        "end_date_min": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    resp = await client.get(f"{GAMMA_BASE_URL}/events", params=params)
    resp.raise_for_status()
    return resp.json()


async def discover_resolved_contracts(
    cutoff: datetime,
) -> list[dict[str, Any]]:
    """Paginate through all resolved BTC hourly contracts since cutoff.

    Returns list of dicts with keys: condition_id, token_id, start_date,
    end_date, volume, title.
    """
    contracts: list[dict[str, Any]] = []
    offset = 0

    async with httpx.AsyncClient(timeout=15.0) as client:
        while True:
            events = await _fetch_gamma_page(client, offset, cutoff)
            if not events:
                break

            for event in events:
                markets = event.get("markets", [])
                if not markets:
                    continue

                market = markets[0]
                condition_id = market.get("conditionId", "")
                if not condition_id:
                    continue

                # Extract token IDs for Up/Down outcomes
                clob_ids = _parse_json_field(market.get("clobTokenIds", "[]"))
                outcomes = _parse_json_field(market.get("outcomes", "[]"))

                # Find the "Up" (or "Yes") token for price history
                token_id = ""
                for out, tid in zip(outcomes, clob_ids):
                    if out.lower() in ("up", "yes"):
                        token_id = tid
                        break
                if not token_id and clob_ids:
                    token_id = clob_ids[0]

                # Parse event timestamps
                end_date = event.get("endDate") or market.get("endDate", "")
                start_date = event.get("startDate") or market.get("startDate", "")

                contracts.append({
                    "condition_id": condition_id,
                    "token_id": token_id,
                    "start_date": start_date,
                    "end_date": end_date,
                    "volume": float(market.get("volume", 0) or 0),
                    "title": event.get("title", ""),
                })

            if len(events) < GAMMA_PAGE_LIMIT:
                break

            offset += GAMMA_PAGE_LIMIT
            await asyncio.sleep(REQUEST_DELAY_S)

    return contracts


# ------------------------------------------------------------------
# CLOB API: price history (chunked)
# ------------------------------------------------------------------


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
    reraise=True,
)
async def _fetch_clob_prices(
    client: httpx.AsyncClient,
    token_id: str,
    start_ts: int,
    end_ts: int,
    fidelity: int,
) -> list[dict[str, Any]]:
    """Fetch one chunk of price history from CLOB API."""
    params: dict[str, Any] = {
        "market": token_id,
        "startTs": start_ts,
        "endTs": end_ts,
        "fidelity": fidelity,
    }
    resp = await client.get(f"{CLOB_BASE_URL}/prices-history", params=params)
    resp.raise_for_status()
    data = resp.json()
    return data.get("history", [])


async def fetch_price_history(
    token_id: str,
    start_ts: int,
    end_ts: int,
    fidelity: int,
) -> list[dict[str, Any]]:
    """Fetch full price history via CLOB, chunking into 15-day windows."""
    all_points: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=15.0) as client:
        chunk_start = start_ts
        while chunk_start < end_ts:
            chunk_end = min(chunk_start + CLOB_CHUNK_SECONDS, end_ts)

            points = await _fetch_clob_prices(
                client, token_id, chunk_start, chunk_end, fidelity
            )
            all_points.extend(points)

            chunk_start = chunk_end
            if chunk_start < end_ts:
                await asyncio.sleep(REQUEST_DELAY_S)

    return all_points


# ------------------------------------------------------------------
# Convert price points → PolymarketData snapshots
# ------------------------------------------------------------------


def _price_points_to_snapshots(
    points: list[dict[str, Any]],
    condition_id: str,
    volume: float,
) -> list[PolymarketData]:
    """Convert raw {t, p} price points into PolymarketData objects.

    spread and liquidity are left as None — not available historically.
    """
    snapshots: list[PolymarketData] = []

    for point in points:
        try:
            ts = int(point["t"])
            yes_price = float(point["p"])
        except (KeyError, ValueError, TypeError):
            continue

        snapshots.append(
            PolymarketData(
                timestamp=datetime.fromtimestamp(ts, tz=timezone.utc),
                contract_id=condition_id,
                yes_price=yes_price,
                no_price=round(1.0 - yes_price, 4),
                volume=volume,
            )
        )

    return snapshots


# ------------------------------------------------------------------
# Main backfill logic
# ------------------------------------------------------------------


async def backfill_contract(
    contract: dict[str, Any],
    fidelity: int,
    session,
) -> int:
    """Backfill a single contract. Returns number of snapshots upserted."""
    token_id = contract["token_id"]
    condition_id = contract["condition_id"]
    volume = contract["volume"]

    if not token_id:
        return 0

    # Parse start/end timestamps
    try:
        start_dt = datetime.fromisoformat(
            contract["start_date"].replace("Z", "+00:00")
        )
        end_dt = datetime.fromisoformat(
            contract["end_date"].replace("Z", "+00:00")
        )
    except (ValueError, KeyError):
        return 0

    start_ts = int(start_dt.timestamp())
    end_ts = int(end_dt.timestamp())

    points = await fetch_price_history(token_id, start_ts, end_ts, fidelity)
    if not points:
        return 0

    snapshots = _price_points_to_snapshots(points, condition_id, volume)
    if not snapshots:
        return 0

    count = upsert_polymarket(session, snapshots)
    return count


async def run_backfill(days: int, fidelity: int) -> None:
    """Main backfill orchestrator."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    print(f"Backfill Polymarket: BTC hourly contracts | last {days} days")
    print(f"Cutoff: {cutoff.strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"Fidelity: {fidelity} min")
    print()

    # Step 1: Discover resolved contracts
    print("Discovering resolved contracts...")
    contracts = await discover_resolved_contracts(cutoff)
    print(f"Found {len(contracts)} resolved contracts")
    print()

    if not contracts:
        print("No contracts found. Nothing to backfill.")
        return

    # Step 2: Fetch price history for each
    session = SessionLocal()
    grand_total = 0
    empty_count = 0
    t0 = time.monotonic()

    try:
        for i, contract in enumerate(contracts, 1):
            bar = _progress_bar(i, len(contracts))
            title = contract["title"][:50]

            print(
                f"\r  {bar}  {i}/{len(contracts)}  "
                f"{grand_total:>7,} snapshots  "
                f"{title:<50}",
                end="",
                flush=True,
            )

            try:
                count = await backfill_contract(contract, fidelity, session)
                grand_total += count
                if count == 0:
                    empty_count += 1
            except Exception as exc:
                logger.warning(
                    "Failed to backfill contract %s: %s",
                    contract["condition_id"],
                    exc,
                )
                empty_count += 1

            await asyncio.sleep(REQUEST_DELAY_S)

        # Final line
        bar = _progress_bar(len(contracts), len(contracts))
        print(
            f"\r  {bar}  {len(contracts)}/{len(contracts)}  "
            f"{grand_total:>7,} snapshots  "
            f"{'DONE':>50}"
        )
    finally:
        session.close()

    elapsed = time.monotonic() - t0
    print()
    print(f"Backfill complete: {grand_total:,} snapshots from "
          f"{len(contracts)} contracts in {elapsed:.1f}s")
    if empty_count:
        print(f"  ({empty_count} contracts returned no price history from CLOB)")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill historical Polymarket BTC hourly data",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=90,
        help="Number of days to backfill (default: 90)",
    )
    parser.add_argument(
        "--fidelity",
        type=int,
        default=60,
        help="CLOB price resolution in minutes (default: 60)",
    )

    args = parser.parse_args()

    if args.days < 1:
        print("Error: --days must be >= 1")
        sys.exit(1)

    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    asyncio.run(run_backfill(args.days, args.fidelity))


if __name__ == "__main__":
    main()
