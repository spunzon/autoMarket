"""Temporal features: cyclic time encoding, market sessions (10 features)."""

from __future__ import annotations

import math
from datetime import datetime


def compute_temporal_features(timestamp: datetime) -> dict[str, float]:
    """Compute 10 deterministic temporal features. Never returns None values.

    All binary features returned as float (1.0 / 0.0).
    """
    hour = timestamp.hour
    minute = timestamp.minute
    dow = timestamp.weekday()  # 0=Monday, 6=Sunday

    # Cyclic time encoding
    hour_frac = hour + minute / 60.0
    hour_sin = math.sin(2 * math.pi * hour_frac / 24)
    hour_cos = math.cos(2 * math.pi * hour_frac / 24)
    dow_sin = math.sin(2 * math.pi * dow / 7)
    dow_cos = math.cos(2 * math.pi * dow / 7)

    # Market session windows (UTC)
    time_decimal = hour + minute / 60.0

    # US market: 14:30 - 21:00 UTC
    is_us = 1.0 if 14.5 <= time_decimal < 21.0 else 0.0

    # Europe market: 08:00 - 16:30 UTC
    is_europe = 1.0 if 8.0 <= time_decimal < 16.5 else 0.0

    # Asia market: 00:00 - 06:00 UTC
    is_asia = 1.0 if time_decimal < 6.0 else 0.0

    # NYSE open hour: 14:00 - 15:00 UTC
    is_open = 1.0 if 14 <= hour < 15 else 0.0

    # NYSE close hour: 20:00 - 21:00 UTC
    is_close = 1.0 if 20 <= hour < 21 else 0.0

    # Weekend: Saturday (5) or Sunday (6)
    is_weekend = 1.0 if dow >= 5 else 0.0

    return {
        "hour_sin": hour_sin,
        "hour_cos": hour_cos,
        "dow_sin": dow_sin,
        "dow_cos": dow_cos,
        "is_us_market_hours": is_us,
        "is_europe_market_hours": is_europe,
        "is_asia_market_hours": is_asia,
        "is_market_open_hour": is_open,
        "is_market_close_hour": is_close,
        "is_weekend": is_weekend,
    }
