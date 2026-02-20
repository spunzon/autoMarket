"""Macro features: S&P 500, Gold, DXY returns and volatility.

Data comes from Yahoo Finance hourly klines. Markets are closed on weekends
and holidays, so DataFrames may have gaps — forward-fill logic is applied
by using the most recent available candle.

Symbol → prefix mapping:
  "ES=F"     → "sp500"   (S&P 500 E-mini futures)
  "GC=F"     → "gold"    (Gold futures)
  "DX-Y.NYB" → "dxy"     (US Dollar Index)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig

_SYMBOL_PREFIX = {
    "ES=F": "sp500",
    "GC=F": "gold",
    "DX-Y.NYB": "dxy",
}


def _compute_asset_features(
    klines: pd.DataFrame,
    prefix: str,
) -> dict[str, float | None]:
    """Compute return and volatility features for a single macro asset."""
    result: dict[str, float | None] = {
        f"{prefix}_return_1h": None,
        f"{prefix}_return_24h": None,
        f"{prefix}_volatility_24h": None,
    }

    if klines is None or klines.empty or len(klines) < 2:
        return result

    closes = klines["close"].values

    for window, key in [(1, f"{prefix}_return_1h"), (24, f"{prefix}_return_24h")]:
        if len(closes) > window:
            past = closes[-(window + 1)]
            current = closes[-1]
            result[key] = float(np.log(current / past)) if past > 0 and current > 0 else None

    # Volatility: std of 1h log returns over last 24 bars
    if len(closes) >= 25:
        log_rets = np.log(closes[-25:][1:] / closes[-25:][:-1])
        valid = log_rets[np.isfinite(log_rets)]
        result[f"{prefix}_volatility_24h"] = float(np.std(valid)) if len(valid) > 1 else None

    return result


def compute_macro_features(
    macro_klines: dict[str, pd.DataFrame] | None,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute macro features for all configured symbols.

    Args:
        macro_klines: Dict mapping Yahoo Finance symbol to DataFrame of 1h klines.
                      May be empty or None — all features return None in that case.
        config: Feature configuration.

    Returns dict with sp500_*, gold_*, dxy_* features.
    """
    result: dict[str, float | None] = {}

    for symbol, prefix in _SYMBOL_PREFIX.items():
        # Initialize with None
        for key in [f"{prefix}_return_1h", f"{prefix}_return_24h", f"{prefix}_volatility_24h"]:
            result[key] = None

        if not macro_klines:
            continue

        klines = macro_klines.get(symbol)
        if klines is not None and not klines.empty:
            result.update(_compute_asset_features(klines, prefix))

    return result
