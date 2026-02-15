"""Price features: returns, volatility, range position, moving averages (15 features)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig

# Map return window hours to feature names
_RETURN_NAMES = {
    1: "return_1h",
    4: "return_4h",
    12: "return_12h",
    24: "return_24h",
    168: "return_7d",
}
_VOL_BAR_NAMES = {12: "volatility_1h", 48: "volatility_4h", 288: "volatility_24h"}


def compute_price_features(
    klines_1h: pd.DataFrame,
    klines_5m: pd.DataFrame,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute 15 price features from 1h and 5m kline DataFrames.

    DataFrames must have columns: timestamp, open, high, low, close, volume.
    Rows should be sorted by timestamp ascending.
    """
    result: dict[str, float | None] = {}

    # --- Returns (log returns from 1h klines) ---
    result.update(_compute_returns(klines_1h, config))

    # --- Volatility (std of 5m log returns) ---
    result.update(_compute_volatility(klines_5m, config))

    # --- Volatility ratio ---
    vol_1h = result.get("volatility_1h")
    vol_24h = result.get("volatility_24h")
    if vol_1h is not None and vol_24h is not None and vol_24h > 0:
        result["volatility_ratio"] = vol_1h / vol_24h
    else:
        result["volatility_ratio"] = None

    # --- Range & position (24h from 1h klines) ---
    result.update(_compute_range_features(klines_1h))

    # --- Moving average ratios ---
    result.update(_compute_ma_features(klines_1h, config))

    return result


def _compute_returns(klines_1h: pd.DataFrame, config: FeatureConfig) -> dict[str, float | None]:
    """Log returns over various windows."""
    result: dict[str, float | None] = {}
    closes = klines_1h["close"].values

    for window_h in config.return_windows_hours:
        name = _RETURN_NAMES.get(window_h, f"return_{window_h}h")
        if len(closes) <= window_h:
            result[name] = None
            continue
        current = closes[-1]
        past = closes[-(window_h + 1)]
        if past <= 0:
            result[name] = None
        else:
            result[name] = float(np.log(current / past))

    return result


def _compute_volatility(klines_5m: pd.DataFrame, config: FeatureConfig) -> dict[str, float | None]:
    """Std dev of 5m log returns over rolling windows."""
    result: dict[str, float | None] = {}
    closes = klines_5m["close"]

    if len(closes) < 2:
        for bars in config.volatility_windows_bars:
            name = _VOL_BAR_NAMES.get(bars, f"volatility_{bars}bars")
            result[name] = None
        return result

    log_returns = np.log(closes / closes.shift(1)).dropna()

    for bars in config.volatility_windows_bars:
        name = _VOL_BAR_NAMES.get(bars, f"volatility_{bars}bars")
        if len(log_returns) < bars:
            result[name] = None
        else:
            result[name] = float(log_returns.iloc[-bars:].std())

    return result


def _compute_range_features(klines_1h: pd.DataFrame) -> dict[str, float | None]:
    """Distance to 24h high/low and range position."""
    result: dict[str, float | None] = {}

    if len(klines_1h) < 24:
        return {
            "distance_to_high_24h": None,
            "distance_to_low_24h": None,
            "range_position_24h": None,
        }

    last_24h = klines_1h.iloc[-24:]
    current_close = float(last_24h["close"].iloc[-1])
    high_24h = float(last_24h["high"].max())
    low_24h = float(last_24h["low"].min())

    if current_close <= 0:
        result["distance_to_high_24h"] = None
        result["distance_to_low_24h"] = None
    else:
        result["distance_to_high_24h"] = (current_close - high_24h) / current_close
        result["distance_to_low_24h"] = (current_close - low_24h) / current_close

    range_size = high_24h - low_24h
    if range_size <= 0:
        result["range_position_24h"] = None
    else:
        result["range_position_24h"] = (current_close - low_24h) / range_size

    return result


def _compute_ma_features(klines_1h: pd.DataFrame, config: FeatureConfig) -> dict[str, float | None]:
    """SMA ratios and EMA crossover."""
    result: dict[str, float | None] = {}
    closes = klines_1h["close"]
    current_close = float(closes.iloc[-1]) if len(closes) > 0 else 0.0

    # SMA ratios
    for window in config.sma_windows:
        name = f"sma_ratio_{window}"
        if len(closes) < window:
            result[name] = None
        else:
            sma = float(closes.iloc[-window:].mean())
            if sma <= 0:
                result[name] = None
            else:
                result[name] = current_close / sma - 1.0

    # EMA crossover: (EMA_short - EMA_long) / close
    if len(closes) < config.ema_long or current_close <= 0:
        result["ema_crossover"] = None
    else:
        ema_short = float(closes.ewm(span=config.ema_short, adjust=False).mean().iloc[-1])
        ema_long = float(closes.ewm(span=config.ema_long, adjust=False).mean().iloc[-1])
        result["ema_crossover"] = (ema_short - ema_long) / current_close

    return result
