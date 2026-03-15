"""Black-Scholes touch probability + volatility helpers for barrier options.

Used by build_touch_dataset.py and future touch-model inference.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
from scipy.stats import norm
from sqlalchemy import select

from src.data.db.models import RawKline


def bs_touch_probability(
    s: float, k: float, t: float, sigma: float, mu: float = 0.0
) -> float | None:
    """Probability that GBM starting at S touches level K within time T.

    Args:
        s: current price
        k: target (barrier) price
        t: time in years
        sigma: annualized volatility
        mu: annualized drift (0 = conservative)

    Returns:
        Touch probability in [0, 1], or None if inputs invalid.
    """
    if t <= 0 or sigma <= 0 or s <= 0 or k <= 0:
        return None

    h = np.log(k / s)

    if abs(mu) < 1e-12:
        return float(2 * norm.cdf(-abs(h) / (sigma * np.sqrt(t))))

    d1 = (-h + mu * t) / (sigma * np.sqrt(t))
    d2 = (h + mu * t) / (sigma * np.sqrt(t))
    p = norm.cdf(d1) + np.exp(2 * mu * h / sigma**2) * norm.cdf(-d2)
    return float(np.clip(p, 0, 1))


def compute_volatility(closes: list[float], window: int) -> float | None:
    """Annualized volatility from hourly closes.

    Args:
        closes: list of close prices (oldest first)
        window: number of 1h returns (24=24h, 168=7d, 720=30d)

    Returns:
        Annualized vol, or None if insufficient data.
    """
    if len(closes) < window + 1:
        return None

    recent = closes[-(window + 1) :]
    log_returns = [
        np.log(recent[i + 1] / recent[i])
        for i in range(len(recent) - 1)
        if recent[i] > 0 and recent[i + 1] > 0
    ]

    if len(log_returns) < max(window // 2, 10):
        return None

    hourly_std = float(np.std(log_returns, ddof=1))
    return float(hourly_std * np.sqrt(8760))


def get_btc_context(session, target_time: datetime) -> dict[str, float | None]:
    """Get BTC price and volatility at a given time from raw_klines 1h."""
    lookback = target_time - timedelta(days=31)
    stmt = (
        select(RawKline.timestamp, RawKline.close)
        .where(
            RawKline.symbol == "BTCUSDT",
            RawKline.interval == "1h",
            RawKline.timestamp >= lookback,
            RawKline.timestamp <= target_time,
        )
        .order_by(RawKline.timestamp.asc())
    )
    rows = session.execute(stmt).all()

    if not rows:
        return {
            "btc_price": None,
            "vol_24h": None,
            "vol_7d": None,
            "vol_30d": None,
        }

    closes = [float(r.close) for r in rows]
    return {
        "btc_price": closes[-1],
        "vol_24h": compute_volatility(closes, 24),
        "vol_7d": compute_volatility(closes, 168),
        "vol_30d": compute_volatility(closes, 720),
    }
