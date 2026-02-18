"""Polymarket features: market price, spread, volume, momentum (5 features)."""

from __future__ import annotations

import pandas as pd

from src.features.config import FeatureConfig


def compute_polymarket_features(
    polymarket_data: pd.DataFrame | None,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute 5 Polymarket features. Returns all None if data unavailable.

    polymarket_data: timestamp, yes_price, no_price, volume, spread
    """
    none_result: dict[str, float | None] = {
        "pm_market_price": None,
        "pm_spread": None,
        "pm_volume_24h": None,
        "pm_price_momentum": None,
        "pm_market_vs_naive": None,
    }

    if polymarket_data is None or len(polymarket_data) == 0:
        return none_result

    latest = polymarket_data.iloc[-1]

    result: dict[str, float | None] = {
        "pm_market_price": float(latest["yes_price"]),
        "pm_spread": float(latest["spread"]) if "spread" in latest.index else None,
        "pm_volume_24h": float(latest["volume"]) if "volume" in latest.index else None,
        "pm_market_vs_naive": float(latest["yes_price"]) - 0.5,
    }

    # Momentum: price change over last 4 data points
    if len(polymarket_data) < 4:
        result["pm_price_momentum"] = None
    else:
        price_now = float(polymarket_data["yes_price"].iloc[-1])
        price_past = float(polymarket_data["yes_price"].iloc[-4])
        result["pm_price_momentum"] = price_now - price_past

    return result
