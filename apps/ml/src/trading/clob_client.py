"""
Wrapper over py-clob-client for Polymarket CLOB operations.

Handles order placement, cancellation, status, and fills with error handling
for rate limits, insufficient funds, and closed markets.
"""

from __future__ import annotations

import logging
import os
import time

from src.trading.wallet import get_signer

log = logging.getLogger(__name__)

CLOB_HOST = "https://clob.polymarket.com"
POLYGON_CHAIN_ID = 137

# Retry config for rate limits
MAX_RETRIES = 3
RETRY_DELAY_S = 2.0


class ClobClientError(Exception):
    """Base error for CLOB client operations."""


class InsufficientFundsError(ClobClientError):
    """Not enough USDC to place the order."""


class MarketClosedError(ClobClientError):
    """Market is no longer accepting orders."""


class RateLimitError(ClobClientError):
    """CLOB API rate limit hit."""


def _build_client():
    """
    Build and return an authenticated ClobClient instance.

    Uses POLYMARKET_API_KEY/SECRET/PASSPHRASE if set (faster),
    otherwise derives credentials from the private key.
    """
    from py_clob_client.client import ClobClient

    signer = get_signer()

    api_key = os.environ.get("POLYMARKET_API_KEY", "").strip()
    api_secret = os.environ.get("POLYMARKET_API_SECRET", "").strip()
    passphrase = os.environ.get("POLYMARKET_API_PASSPHRASE", "").strip()
    funder = os.environ.get("POLYMARKET_FUNDER_ADDRESS", "").strip()

    client = ClobClient(
        CLOB_HOST,
        key=f"0x{signer.key.hex()}",
        chain_id=POLYGON_CHAIN_ID,
        signature_type=2,  # GNOSIS_SAFE proxy wallet (most common)
        funder=funder if funder else None,
    )

    if api_key and api_secret and passphrase:
        client.set_api_creds(
            client.create_or_derive_api_creds()
            if not api_key
            else type(
                "Creds",
                (),
                {
                    "api_key": api_key,
                    "api_secret": api_secret,
                    "api_passphrase": passphrase,
                },
            )()
        )
    else:
        # Derive API creds from private key
        creds = client.create_or_derive_api_creds()
        client.set_api_creds(creds)

    return client


_cached_client = None


def get_client():
    """Return a cached authenticated ClobClient."""
    global _cached_client
    if _cached_client is None:
        _cached_client = _build_client()
    return _cached_client


def reset_client():
    """Reset cached client (e.g. after credential rotation)."""
    global _cached_client
    _cached_client = None


def _retry_on_rate_limit(func, *args, **kwargs):
    """Retry a CLOB call up to MAX_RETRIES times on rate limit errors."""
    for attempt in range(MAX_RETRIES):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            err_str = str(e).lower()
            if "rate" in err_str or "429" in err_str:
                if attempt < MAX_RETRIES - 1:
                    delay = RETRY_DELAY_S * (attempt + 1)
                    log.warning("Rate limited, retrying in %.1fs (attempt %d)", delay, attempt + 1)
                    time.sleep(delay)
                    continue
                raise RateLimitError(f"Rate limit exceeded after {MAX_RETRIES} retries") from e
            raise
    return None  # unreachable


def create_api_key() -> dict:
    """
    Derive or create API credentials from the private key.

    Returns:
        dict with api_key, api_secret, api_passphrase
    """
    from py_clob_client.client import ClobClient

    signer = get_signer()
    client = ClobClient(
        CLOB_HOST,
        key=f"0x{signer.key.hex()}",
        chain_id=POLYGON_CHAIN_ID,
    )
    creds = client.create_or_derive_api_creds()
    return {
        "api_key": creds.api_key,
        "api_secret": creds.api_secret,
        "api_passphrase": creds.api_passphrase,
    }


def place_order(
    token_id: str,
    side: str,
    price: float,
    size: float,
) -> str:
    """
    Place a limit order on the CLOB.

    Args:
        token_id: The condition token ID for the outcome.
        side: "BUY" or "SELL".
        price: Limit price (0-1).
        size: Size in USDC.

    Returns:
        order_id (str)

    Raises:
        InsufficientFundsError, MarketClosedError, RateLimitError, ClobClientError
    """
    from py_clob_client.order_builder.constants import BUY, SELL

    client = get_client()
    order_side = BUY if side.upper() == "BUY" else SELL

    try:
        from py_clob_client.clob_types import OrderArgs

        # OrderArgs.size is in tokens (shares), not USDC.
        # Convert: size_tokens = size_usd / price, rounded to 2 decimal places.
        size_tokens = round(size / price, 2)
        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size_tokens,
            side=order_side,
        )
        signed_order = client.create_order(order_args)
        resp = _retry_on_rate_limit(client.post_order, signed_order)
    except (InsufficientFundsError, RateLimitError):
        raise
    except Exception as e:
        err_str = str(e).lower()
        if "insufficient" in err_str or "balance" in err_str:
            raise InsufficientFundsError(f"Insufficient USDC balance: {e}") from e
        if "closed" in err_str or "expired" in err_str:
            raise MarketClosedError(f"Market closed or expired: {e}") from e
        raise ClobClientError(f"Order placement failed: {e}") from e

    order_id = resp.get("orderID") or resp.get("order_id") or resp.get("id", "")
    log.info("Order placed: %s side=%s price=%.3f size=%.2f", order_id, side, price, size)
    return order_id


def cancel_order(order_id: str) -> bool:
    """
    Cancel an open order.

    Returns:
        True if cancelled successfully.
    """
    client = get_client()
    try:
        resp = _retry_on_rate_limit(client.cancel, order_id)
        cancelled = bool(resp)
        log.info("Order cancelled: %s success=%s", order_id, cancelled)
        return cancelled
    except Exception as e:
        log.error("Failed to cancel order %s: %s", order_id, e)
        raise ClobClientError(f"Cancel failed: {e}") from e


def get_order_status(order_id: str) -> dict:
    """
    Get the current status of an order.

    Returns:
        dict with keys: status, filled, remaining
    """
    client = get_client()
    try:
        order = _retry_on_rate_limit(client.get_order, order_id)
        return {
            "status": order.get("status", "unknown"),
            "filled": float(order.get("size_matched", 0)),
            "remaining": float(order.get("original_size", 0)) - float(order.get("size_matched", 0)),
        }
    except Exception as e:
        log.error("Failed to get order status %s: %s", order_id, e)
        raise ClobClientError(f"Get order status failed: {e}") from e


def get_fills(condition_id: str) -> list[dict]:
    """
    Get recent fills for a given condition (market).

    Returns:
        List of fill dicts with price, size, timestamp.
    """
    client = get_client()
    try:
        trades = _retry_on_rate_limit(client.get_trades, condition_id=condition_id)
        if not trades:
            return []
        return [
            {
                "price": float(t.get("price", 0)),
                "size": float(t.get("size", 0)),
                "timestamp": t.get("created_at", ""),
                "side": t.get("side", ""),
            }
            for t in (trades if isinstance(trades, list) else [])
        ]
    except Exception as e:
        log.error("Failed to get fills for %s: %s", condition_id, e)
        raise ClobClientError(f"Get fills failed: {e}") from e
