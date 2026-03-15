"""Deribit BTC options collector.

Fetches the public book summary for all BTC options and computes:
- put/call ratio
- 25-delta IV skew (put IV - call IV)
- ATM implied volatility for the nearest expiry

API: GET https://www.deribit.com/api/v2/public/get_book_summary_by_currency
No authentication required.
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

from src.data.schemas import DeribitOptionsData

logger = logging.getLogger(__name__)

DERIBIT_BASE_URL = "https://www.deribit.com"


def _parse_instrument_name(name: str) -> tuple[str, str, float] | None:
    """Parse 'BTC-28MAR26-90000-C' → (expiry_str, type, strike).

    Returns None if unparseable.
    """
    parts = name.split("-")
    if len(parts) < 4:
        return None
    expiry = parts[1]
    try:
        strike = float(parts[2])
    except ValueError:
        return None
    opt_type = parts[3].upper()  # "C" or "P"
    if opt_type not in ("C", "P"):
        return None
    return expiry, opt_type, strike


def _compute_summary(
    instruments: list[dict],
    underlying_price: float,
) -> tuple[float | None, float | None, float | None, float, float, float]:
    """Compute put/call ratio, 25d IV skew, ATM IV from instrument list.

    Returns (put_call_ratio, iv_skew_25d, atm_iv, total_oi, put_vol, call_vol).
    """
    put_count = 0
    call_count = 0
    put_volume = 0.0
    call_volume = 0.0
    total_oi = 0.0

    # Group by expiry for ATM/skew calculation
    nearest_expiry: str | None = None
    nearest_calls: list[tuple[float, float]] = []  # (strike, mark_iv)
    nearest_puts: list[tuple[float, float]] = []

    for inst in instruments:
        name = inst.get("instrument_name", "")
        parsed = _parse_instrument_name(name)
        if parsed is None:
            continue

        expiry, opt_type, strike = parsed
        mark_iv = inst.get("mark_iv", 0) or 0
        vol = inst.get("volume", 0) or 0
        oi = inst.get("open_interest", 0) or 0
        total_oi += oi

        if opt_type == "P":
            put_count += 1
            put_volume += vol
        else:
            call_count += 1
            call_volume += vol

        # Track nearest expiry instruments for skew/ATM
        if nearest_expiry is None or expiry < nearest_expiry:
            if nearest_expiry is not None and expiry < nearest_expiry:
                nearest_calls.clear()
                nearest_puts.clear()
            nearest_expiry = expiry

        if expiry == nearest_expiry and mark_iv > 0:
            if opt_type == "C":
                nearest_calls.append((strike, mark_iv))
            else:
                nearest_puts.append((strike, mark_iv))

    # Put/call ratio
    pcr = put_count / call_count if call_count > 0 else None

    # ATM IV: option with strike closest to underlying price
    atm_iv = None
    if nearest_calls:
        closest = min(nearest_calls, key=lambda x: abs(x[0] - underlying_price))
        atm_iv = closest[1]

    # 25-delta IV skew approximation:
    # Use strikes ~5% OTM for puts (strike < spot) and calls (strike > spot)
    iv_skew = None
    if nearest_puts and nearest_calls:
        otm_put_strike = underlying_price * 0.95
        otm_call_strike = underlying_price * 1.05
        put_candidates = [(s, iv) for s, iv in nearest_puts if s <= underlying_price and iv > 0]
        call_candidates = [(s, iv) for s, iv in nearest_calls if s >= underlying_price and iv > 0]
        if put_candidates and call_candidates:
            best_put = min(put_candidates, key=lambda x: abs(x[0] - otm_put_strike))
            best_call = min(call_candidates, key=lambda x: abs(x[0] - otm_call_strike))
            iv_skew = best_put[1] - best_call[1]

    return pcr, iv_skew, atm_iv, total_oi, put_volume, call_volume


class DeribitCollector:
    """Collects BTC options summary from Deribit public API."""

    def __init__(self, currency: str = "BTC", timeout: float = 15.0) -> None:
        self.currency = currency
        self.timeout = timeout

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.TransportError)),
        reraise=True,
    )
    async def fetch_deribit_options(self) -> DeribitOptionsData | None:
        """Fetch options book summary and return computed metrics."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                f"{DERIBIT_BASE_URL}/api/v2/public/get_book_summary_by_currency",
                params={"currency": self.currency, "kind": "option"},
            )
            resp.raise_for_status()

        payload = resp.json()
        instruments = payload.get("result", [])
        if not instruments:
            logger.warning("Empty Deribit options response")
            return None

        # Get underlying price from the index_price of any instrument
        underlying = None
        for inst in instruments:
            up = inst.get("underlying_price") or inst.get("estimated_delivery_price")
            if up and up > 0:
                underlying = float(up)
                break

        if underlying is None or underlying <= 0:
            logger.warning("Cannot determine BTC underlying price from Deribit")
            return None

        pcr, skew, atm_iv, total_oi, put_vol, call_vol = _compute_summary(instruments, underlying)

        return DeribitOptionsData(
            timestamp=datetime.now(UTC),
            currency=self.currency,
            put_call_ratio=pcr,
            iv_skew_25d=skew,
            atm_iv=atm_iv,
            total_open_interest=total_oi,
            put_volume=put_vol,
            call_volume=call_vol,
            raw_json={"instrument_count": len(instruments), "underlying": underlying},
        )
