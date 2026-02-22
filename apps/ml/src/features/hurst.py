"""Hurst exponent features (H-013).

Computes the Hurst exponent via the Rescaled Range (R/S) method on rolling
windows of hourly returns.  H > 0.5 indicates momentum (trending),
H < 0.5 indicates mean-reversion, H ≈ 0.5 indicates a random walk.

Features produced (6):
  - hurst_168h:  H over last 168 hours (7 days)
  - hurst_336h:  H over last 336 hours (14 days)
  - hurst_720h:  H over last 720 hours (30 days)
  - hurst_trend: hurst_168h - hurst_720h (increasing/decreasing predictability)
  - hurst_regime: 0 (mean-revert H<0.47), 1 (random 0.47-0.53), 2 (momentum H>0.53)
  - hurst_momentum_signal: directional signal conditioned on regime
"""

from __future__ import annotations

import numpy as np
import pandas as pd

HURST_FEATURES = [
    "hurst_168h",
    "hurst_336h",
    "hurst_720h",
    "hurst_trend",
    "hurst_regime",
    "hurst_momentum_signal",
]


def compute_hurst_rs(series: np.ndarray, min_window: int = 20) -> float:
    """Compute the Hurst exponent using the Rescaled Range (R/S) method.

    Parameters
    ----------
    series : 1-D array of returns (or any time series).
    min_window : smallest sub-series length used in the R/S calculation.

    Returns
    -------
    Estimated Hurst exponent (float).  Returns NaN if estimation fails.
    """
    n = len(series)
    if n < min_window * 2:
        return np.nan

    # Use powers-of-2 subseries lengths from min_window up to n//2
    max_k = n // 2
    sizes = []
    k = min_window
    while k <= max_k:
        sizes.append(k)
        k = int(k * 1.5)  # geometric spacing
    if not sizes:
        return np.nan

    log_rs = []
    log_n = []

    for size in sizes:
        n_chunks = n // size
        if n_chunks < 1:
            continue
        rs_vals = []
        for i in range(n_chunks):
            chunk = series[i * size : (i + 1) * size]
            mean_c = chunk.mean()
            deviations = chunk - mean_c
            cumdev = np.cumsum(deviations)
            r = cumdev.max() - cumdev.min()
            s = chunk.std(ddof=1)
            if s < 1e-15:
                continue
            rs_vals.append(r / s)
        if rs_vals:
            log_rs.append(np.log(np.mean(rs_vals)))
            log_n.append(np.log(size))

    if len(log_rs) < 2:
        return np.nan

    # OLS fit: log(R/S) = H * log(n) + c
    log_rs_arr = np.array(log_rs)
    log_n_arr = np.array(log_n)
    coeffs = np.polyfit(log_n_arr, log_rs_arr, 1)
    return float(coeffs[0])


def compute_hurst_features_rolling(
    returns: np.ndarray,
) -> pd.DataFrame:
    """Compute 6 Hurst features for every timestamp using rolling windows.

    Parameters
    ----------
    returns : 1-D array of hourly returns (length N).

    Returns
    -------
    DataFrame of shape (N, 6) with columns from HURST_FEATURES.
    NaN rows where insufficient history.
    """
    n = len(returns)
    data = {f: np.full(n, np.nan) for f in HURST_FEATURES}
    clean = np.where(np.isfinite(returns), returns, 0.0)

    windows = {"hurst_168h": 168, "hurst_336h": 336, "hurst_720h": 720}

    for t in range(720, n):
        for feat_name, w in windows.items():
            window_data = clean[t - w + 1 : t + 1]
            data[feat_name][t] = compute_hurst_rs(window_data)

        h168 = data["hurst_168h"][t]
        h720 = data["hurst_720h"][t]

        if np.isnan(h168) or np.isnan(h720):
            continue

        # hurst_trend
        data["hurst_trend"][t] = h168 - h720

        # hurst_regime
        if h168 < 0.47:
            data["hurst_regime"][t] = 0  # mean-reversion
        elif h168 > 0.53:
            data["hurst_regime"][t] = 2  # momentum
        else:
            data["hurst_regime"][t] = 1  # random walk

        # hurst_momentum_signal: sign(recent return) conditioned on regime
        ret_1h = clean[t]
        sign_ret = 1.0 if ret_1h > 0 else (-1.0 if ret_1h < 0 else 0.0)

        if h168 > 0.53:
            data["hurst_momentum_signal"][t] = sign_ret
        elif h168 < 0.47:
            data["hurst_momentum_signal"][t] = -sign_ret
        else:
            data["hurst_momentum_signal"][t] = 0.0

    return pd.DataFrame(data)
