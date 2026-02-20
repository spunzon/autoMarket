"""Volume features: volume ratios, buy/sell pressure, activity, funding (14 features)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig


def compute_volume_features(
    klines_1h: pd.DataFrame,
    funding_rates: pd.DataFrame,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute 14 volume/funding features.

    klines_1h: timestamp, open, high, low, close, volume, taker_buy_volume, num_trades
    funding_rates: timestamp, funding_rate
    """
    result: dict[str, float | None] = {}

    result.update(_compute_volume_ratios(klines_1h, config))
    result.update(_compute_buy_sell(klines_1h, config))
    result.update(_compute_activity(klines_1h, config))
    result.update(_compute_funding(funding_rates, config))

    return result


def _compute_volume_ratios(
    klines_1h: pd.DataFrame, config: FeatureConfig
) -> dict[str, float | None]:
    """Volume ratios vs 24h MA and volume trend (linreg slope)."""
    result: dict[str, float | None] = {}
    volumes = klines_1h["volume"]

    if len(volumes) < config.volume_ma_window:
        return {"volume_ratio_1h": None, "volume_ratio_4h": None, "volume_trend": None}

    ma_24h = float(volumes.iloc[-config.volume_ma_window :].mean())

    if ma_24h <= 0:
        result["volume_ratio_1h"] = None
        result["volume_ratio_4h"] = None
    else:
        result["volume_ratio_1h"] = float(volumes.iloc[-1]) / ma_24h
        if len(volumes) >= 4:
            vol_4h = float(volumes.iloc[-4:].sum())
            result["volume_ratio_4h"] = vol_4h / (ma_24h * 4)
        else:
            result["volume_ratio_4h"] = None

    # Volume trend: linear regression slope over volume_trend_window hours
    if len(volumes) < config.volume_trend_window:
        result["volume_trend"] = None
    else:
        recent = volumes.iloc[-config.volume_trend_window :].values.astype(float)
        x = np.arange(len(recent), dtype=float)
        coeffs = np.polyfit(x, recent, 1)
        result["volume_trend"] = float(coeffs[0])

    return result


def _compute_buy_sell(klines_1h: pd.DataFrame, config: FeatureConfig) -> dict[str, float | None]:
    """Buy/sell pressure ratio, MA, and divergence."""
    result: dict[str, float | None] = {}

    if "taker_buy_volume" not in klines_1h.columns or len(klines_1h) == 0:
        return {"buy_sell_ratio": None, "buy_sell_ratio_ma": None, "buy_sell_divergence": None}

    buy_vol = klines_1h["taker_buy_volume"]
    total_vol = klines_1h["volume"]

    # Current hour ratio
    current_total = float(total_vol.iloc[-1])
    if current_total <= 0:
        result["buy_sell_ratio"] = None
        result["buy_sell_ratio_ma"] = None
        result["buy_sell_divergence"] = None
        return result

    current_ratio = float(buy_vol.iloc[-1]) / current_total
    result["buy_sell_ratio"] = current_ratio

    # MA of ratio over buy_sell_ma_window
    if len(klines_1h) < config.buy_sell_ma_window:
        result["buy_sell_ratio_ma"] = None
        result["buy_sell_divergence"] = None
    else:
        window = klines_1h.iloc[-config.buy_sell_ma_window :]
        window_total = window["volume"]
        window_buy = window["taker_buy_volume"]
        # Avoid zero division per-bar by computing ratio of sums
        total_sum = float(window_total.sum())
        if total_sum <= 0:
            result["buy_sell_ratio_ma"] = None
            result["buy_sell_divergence"] = None
        else:
            ma_ratio = float(window_buy.sum()) / total_sum
            result["buy_sell_ratio_ma"] = ma_ratio
            result["buy_sell_divergence"] = current_ratio - ma_ratio

    return result


def _compute_activity(klines_1h: pd.DataFrame, config: FeatureConfig) -> dict[str, float | None]:
    """Trades per minute and trades ratio vs 24h MA."""
    result: dict[str, float | None] = {}

    if "num_trades" not in klines_1h.columns or len(klines_1h) == 0:
        return {"trades_per_minute": None, "trades_ratio": None}

    num_trades = klines_1h["num_trades"]
    current_trades = float(num_trades.iloc[-1])

    # 1h bar = 60 minutes
    result["trades_per_minute"] = current_trades / 60.0

    if len(num_trades) < config.volume_ma_window:
        result["trades_ratio"] = None
    else:
        ma = float(num_trades.iloc[-config.volume_ma_window :].mean())
        if ma <= 0:
            result["trades_ratio"] = None
        else:
            result["trades_ratio"] = current_trades / ma

    return result


def _compute_funding(funding_rates: pd.DataFrame, config: FeatureConfig) -> dict[str, float | None]:
    """Current funding rate, z-score, divergence features (6 features total)."""
    none_result = {
        "funding_rate": None,
        "funding_rate_zscore": None,
        "funding_rate_ma": None,
        "funding_rate_change": None,
        "funding_extreme": None,
        "funding_cumulative_3d": None,
    }

    if funding_rates is None or len(funding_rates) == 0:
        return none_result

    rates = funding_rates["funding_rate"]
    result: dict[str, float | None] = {}
    current_rate = float(rates.iloc[-1])
    result["funding_rate"] = current_rate

    # Z-score needs at least 2 data points for meaningful std
    if len(rates) < 2:
        result["funding_rate_zscore"] = None
        result["funding_extreme"] = None
    else:
        mean = float(rates.mean())
        std = float(rates.std())
        if std <= 0:
            result["funding_rate_zscore"] = None
            result["funding_extreme"] = None
        else:
            zscore = (current_rate - mean) / std
            result["funding_rate_zscore"] = zscore
            threshold = config.funding_extreme_threshold
            result["funding_extreme"] = 1.0 if abs(zscore) > threshold else 0.0

    # Moving average of funding rate
    ma_window = config.funding_ma_window
    if len(rates) >= ma_window:
        result["funding_rate_ma"] = float(rates.iloc[-ma_window:].mean())
    else:
        result["funding_rate_ma"] = None

    # Change from previous funding rate
    if len(rates) >= 2:
        result["funding_rate_change"] = current_rate - float(rates.iloc[-2])
    else:
        result["funding_rate_change"] = None

    # Cumulative funding over last 3 days (9 x 8h observations)
    cum_window = config.funding_ma_window  # same as MA window (3 days)
    if len(rates) >= cum_window:
        result["funding_cumulative_3d"] = float(rates.iloc[-cum_window:].sum())
    else:
        result["funding_cumulative_3d"] = None

    return result
