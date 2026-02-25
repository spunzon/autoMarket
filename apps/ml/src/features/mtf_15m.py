"""Multi-timeframe 15m sequence features (H-015).

For each hourly timestamp t, extracts the last N 15-minute candles
preceding t and computes 7 features per candle, flattened into a vector.

Features per candle (7):
  - ret_15m:         (close - open) / open
  - range_15m:       (high - low) / open
  - body_ratio_15m:  (close - open) / (high - low)
  - upper_wick_15m:  (high - max(open, close)) / (high - low)
  - lower_wick_15m:  (min(open, close) - low) / (high - low)
  - volume_ratio_15m: volume / rolling mean of last 8 candles
  - taker_buy_ratio_15m: taker_buy_volume / volume

Naming: vela_0_ret (most recent), vela_1_ret, ..., vela_{N-1}_ret (oldest).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES_PER_CANDLE = 7
FEATURE_SUFFIXES = [
    "ret",
    "range",
    "body_ratio",
    "upper_wick",
    "lower_wick",
    "volume_ratio",
    "taker_buy_ratio",
]
VOLUME_LOOKBACK = 8  # candles for rolling mean volume


def compute_candle_features(df_15m: pd.DataFrame) -> pd.DataFrame:
    """Compute 7 raw features for every 15m candle.

    Parameters
    ----------
    df_15m : DataFrame with columns: open, high, low, close, volume,
             taker_buy_volume.  Sorted by timestamp ascending.

    Returns
    -------
    DataFrame with 7 feature columns, same index as input.
    """
    o = df_15m["open"].values
    h = df_15m["high"].values
    lo = df_15m["low"].values
    c = df_15m["close"].values
    vol = df_15m["volume"].values
    tbv = df_15m["taker_buy_volume"].values

    hl = h - lo
    hl_safe = np.where(hl > 0, hl, 1e-10)

    ret = (c - o) / np.where(o > 0, o, 1e-10)
    rng = hl / np.where(o > 0, o, 1e-10)
    body = (c - o) / hl_safe
    upper = (h - np.maximum(o, c)) / hl_safe
    lower = (np.minimum(o, c) - lo) / hl_safe
    taker = tbv / np.where(vol > 0, vol, 1e-10)

    # Rolling mean volume (last 8 candles)
    vol_series = pd.Series(vol)
    vol_ma = vol_series.rolling(VOLUME_LOOKBACK, min_periods=1).mean().values
    vol_ratio = vol / np.where(vol_ma > 0, vol_ma, 1e-10)

    return pd.DataFrame(
        {
            "ret": ret,
            "range": rng,
            "body_ratio": body,
            "upper_wick": upper,
            "lower_wick": lower,
            "volume_ratio": vol_ratio,
            "taker_buy_ratio": taker,
        },
        index=df_15m.index,
    )


def build_sequence_features(
    df_15m: pd.DataFrame,
    hourly_timestamps: list,
    n_candles: int = 4,
) -> tuple[np.ndarray, list[str]]:
    """Build flat feature matrix from 15m candle sequences.

    For each hourly timestamp, takes the N most recent 15m candles
    *strictly before* that timestamp and flattens their features.

    Parameters
    ----------
    df_15m : DataFrame of 15m klines sorted by timestamp ascending,
             with columns: open, high, low, close, volume, taker_buy_volume.
    hourly_timestamps : list of hourly timestamps to build features for.
    n_candles : number of 15m candles to include in the sequence.

    Returns
    -------
    (feature_matrix, feature_names)
    feature_matrix: shape (len(hourly_timestamps), n_candles * 7).
                    NaN rows where insufficient 15m data.
    feature_names: list of column names.
    """
    candle_feats = compute_candle_features(df_15m)
    feat_vals = candle_feats.values  # (n_15m, 7)
    ts_15m = pd.DatetimeIndex(df_15m.index)

    n_features = n_candles * FEATURES_PER_CANDLE
    feature_names = [f"vela_{i}_{suffix}" for i in range(n_candles) for suffix in FEATURE_SUFFIXES]

    result = np.full((len(hourly_timestamps), n_features), np.nan)

    for row_idx, h_ts in enumerate(hourly_timestamps):
        # Find 15m candles strictly before this hourly timestamp
        mask = ts_15m < h_ts
        valid_indices = np.where(mask)[0]

        if len(valid_indices) < n_candles:
            continue

        # Take the last n_candles (most recent first in output)
        last_n = valid_indices[-n_candles:]
        for candle_pos, src_idx in enumerate(reversed(last_n)):
            start_col = candle_pos * FEATURES_PER_CANDLE
            result[row_idx, start_col : start_col + FEATURES_PER_CANDLE] = feat_vals[src_idx]

    return result, feature_names
