"""Derived features for smart money 5m pipeline (EXP-020).

Rolling taker imbalance, VWAP deviation, OI change rate, and feature interactions.
All functions return dict[str, float | None] — None means missing data.
Leakage audit: all features use only past data (PASS).
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

# Prefix all feature names to avoid collision
_P = "sm5_"


def compute_rolling_taker_imbalance(
    klines_df: pd.DataFrame, end_time: datetime
) -> dict[str, float | None]:
    """Rolling taker imbalance over 3, 5, 10 candles.

    Smooths aggressive buy/sell pressure over multiple candles.
    Leakage audit: PASS — uses only past completed candles.
    """
    _none: dict[str, float | None] = {
        f"{_P}taker_imbalance_3c": None,
        f"{_P}taker_imbalance_5c": None,
        f"{_P}taker_imbalance_10c": None,
    }
    if klines_df is None or len(klines_df) < 3:
        return _none
    if "taker_buy_volume" not in klines_df.columns:
        return _none

    df = klines_df.loc[klines_df["timestamp"] <= end_time].copy()
    if len(df) < 3:
        return _none

    tbv = df["taker_buy_volume"].astype(float)
    tsv = (
        df["taker_sell_volume"].astype(float)
        if "taker_sell_volume" in df.columns
        else df["volume"].astype(float) - tbv
    )
    total = tbv + tsv
    raw_imb = (tbv - tsv) / total.replace(0, np.nan)

    result: dict[str, float | None] = {}
    for window, name in [(3, "3c"), (5, "5c"), (10, "10c")]:
        if len(raw_imb) >= window:
            val = raw_imb.iloc[-window:].mean()
            result[f"{_P}taker_imbalance_{name}"] = float(val) if pd.notna(val) else None
        else:
            result[f"{_P}taker_imbalance_{name}"] = None
    return result


def compute_vwap_deviation(klines_df: pd.DataFrame, end_time: datetime) -> dict[str, float | None]:
    """VWAP deviation: (close - VWAP_12) / VWAP_12.

    VWAP = sum(price * volume) / sum(volume) over last 12 candles (1 hour).
    Leakage audit: PASS — uses only past completed candles.
    """
    _none: dict[str, float | None] = {f"{_P}vwap_deviation": None}
    if klines_df is None or len(klines_df) < 6:
        return _none

    df = klines_df.loc[klines_df["timestamp"] <= end_time]
    if len(df) < 6:
        return _none

    window = min(12, len(df))
    tail = df.iloc[-window:]
    pv_sum = (tail["close"].astype(float) * tail["volume"].astype(float)).sum()
    v_sum = tail["volume"].astype(float).sum()
    if v_sum <= 0:
        return _none

    vwap = pv_sum / v_sum
    close = float(tail["close"].iloc[-1])
    return {
        f"{_P}vwap_deviation": (close - vwap) / vwap if vwap > 0 else None,
    }


def compute_oi_change_features(
    oi_df: pd.DataFrame | None, end_time: datetime
) -> dict[str, float | None]:
    """OI change rate over 1h and 4h windows.

    Leakage audit: PASS — uses only past OI snapshots.
    """
    _none: dict[str, float | None] = {
        f"{_P}oi_change_rate_1h": None,
        f"{_P}oi_change_rate_4h": None,
    }
    if oi_df is None or oi_df.empty:
        return _none

    df = oi_df.loc[oi_df["timestamp"] <= end_time].sort_values("timestamp")
    if len(df) < 2:
        return _none

    result: dict[str, float | None] = {}
    current_oi = float(df["open_interest"].iloc[-1])

    for hours, name in [(1, "1h"), (4, "4h")]:
        cutoff = end_time - pd.Timedelta(hours=hours)
        past = df.loc[df["timestamp"] <= cutoff]
        if not past.empty and float(past["open_interest"].iloc[-1]) > 0:
            past_oi = float(past["open_interest"].iloc[-1])
            result[f"{_P}oi_change_rate_{name}"] = (current_oi - past_oi) / past_oi
        else:
            result[f"{_P}oi_change_rate_{name}"] = None

    return result


def compute_interaction_features(
    feats: dict[str, float | None],
) -> dict[str, float | None]:
    """Cross-product interaction features from top sm5 features.

    Leakage audit: PASS — derived from already-clean features.
    """
    interactions = [
        ("holder_velocity", "btc_return_15m"),
        ("btc_basis", "btc_return_15m"),
        ("holder_count", "btc_return_15m"),
    ]
    result: dict[str, float | None] = {}
    for f1, f2 in interactions:
        v1 = feats.get(f"{_P}{f1}")
        v2 = feats.get(f"{_P}{f2}")
        key = f"{_P}{f1}_x_{f2}"
        if v1 is not None and v2 is not None:
            result[key] = v1 * v2
        else:
            result[key] = None
    return result


# Canonical feature order for all features (core + derived)
FEATURE_NAMES: list[str] = [
    # Holder (8)
    f"{_P}holder_count",
    f"{_P}up_concentration",
    f"{_P}whale_lean",
    f"{_P}pnl_weighted_lean",
    f"{_P}verified_lean",
    f"{_P}avg_pnl_up",
    f"{_P}avg_pnl_down",
    f"{_P}pnl_divergence",
    # Market (3)
    f"{_P}up_price",
    f"{_P}spread",
    f"{_P}volume",
    # Evolution (3)
    f"{_P}price_momentum",
    f"{_P}conviction_change",
    f"{_P}holder_velocity",
    # BTC context (5)
    f"{_P}btc_return_5m",
    f"{_P}btc_return_15m",
    f"{_P}btc_return_1h",
    f"{_P}btc_volatility_5m",
    f"{_P}btc_volume_ratio",
    # BTC basis (3)
    f"{_P}btc_basis",
    f"{_P}btc_basis_change_15m",
    f"{_P}btc_funding_premium",
    # Taker volume (3)
    f"{_P}btc_taker_buy_ratio",
    f"{_P}btc_taker_sell_ratio",
    f"{_P}btc_taker_imbalance",
    # Rolling taker imbalance (3)
    f"{_P}taker_imbalance_3c",
    f"{_P}taker_imbalance_5c",
    f"{_P}taker_imbalance_10c",
    # VWAP deviation (1)
    f"{_P}vwap_deviation",
    # OI change rate (2)
    f"{_P}oi_change_rate_1h",
    f"{_P}oi_change_rate_4h",
    # Feature interactions (3)
    f"{_P}holder_velocity_x_btc_return_15m",
    f"{_P}btc_basis_x_btc_return_15m",
    f"{_P}holder_count_x_btc_return_15m",
    # Temporal (2)
    f"{_P}hour_sin",
    f"{_P}hour_cos",
]
