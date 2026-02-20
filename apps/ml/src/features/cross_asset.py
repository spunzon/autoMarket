"""Cross-asset features: ETH returns, volatility, and BTC-ETH divergence."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig


def compute_cross_asset_features(
    eth_klines_1h: pd.DataFrame | None,
    btc_return_1h: float | None,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute ETH-based cross-asset features.

    Args:
        eth_klines_1h: DataFrame with columns (timestamp, open, high, low, close, volume, ...).
                       Rows sorted ascending. Must have at least 2 rows.
        btc_return_1h: Pre-computed BTC 1h log return (to compute divergence).
        config: Feature configuration.

    Returns dict with:
        eth_return_1h, eth_return_4h, eth_return_24h,
        eth_volatility_1h, eth_btc_return_diff_1h
    """
    null_result: dict[str, float | None] = {
        "eth_return_1h": None,
        "eth_return_4h": None,
        "eth_return_24h": None,
        "eth_volatility_1h": None,
        "eth_btc_return_diff_1h": None,
    }

    if eth_klines_1h is None or eth_klines_1h.empty or len(eth_klines_1h) < 2:
        return null_result

    closes = eth_klines_1h["close"].values
    result: dict[str, float | None] = {}

    for window, name in [(1, "eth_return_1h"), (4, "eth_return_4h"), (24, "eth_return_24h")]:
        if len(closes) <= window:
            result[name] = None
        else:
            past = closes[-(window + 1)]
            current = closes[-1]
            result[name] = float(np.log(current / past)) if past > 0 and current > 0 else None

    # Volatility: std of 1h log returns over last 12 bars
    if len(closes) >= 13:
        log_rets = np.log(closes[-13:][1:] / closes[-13:][:-1])
        result["eth_volatility_1h"] = float(np.std(log_rets)) if len(log_rets) > 0 else None
    else:
        result["eth_volatility_1h"] = None

    # ETH-BTC divergence
    eth_ret = result.get("eth_return_1h")
    if eth_ret is not None and btc_return_1h is not None:
        result["eth_btc_return_diff_1h"] = eth_ret - btc_return_1h
    else:
        result["eth_btc_return_diff_1h"] = None

    return result
