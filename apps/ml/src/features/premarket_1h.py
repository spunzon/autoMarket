"""Pre-market 1h feature functions — EXP-021 to EXP-025.

New features for the hourly BTC model beyond the base premarket_5m set:
  - Funding rate features (EXP-022): 4 features
  - L/S ratio features (EXP-023): 4 features
  - Basis 1h features (EXP-024): 3 features
  - ETH/BTC relative features (EXP-025): 3 features

All functions return dict[str, float | None]. None = missing data.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

_P = "p1h_"


def compute_funding_features(
    funding_df: pd.DataFrame | None, snapshot_time: datetime
) -> dict[str, float | None]:
    """4 features from Binance funding rate (raw_funding).

    - funding_rate: latest 8h funding rate at snapshot_time
    - funding_change_8h: current - 8h ago
    - funding_zscore: (funding - 7d mean) / 7d std
    - funding_direction: sign(funding_change_8h) (1 or -1)

    Leakage check: funding is published at 00:00, 08:00, 16:00 UTC
    → at any T, the current funding rate is already known → NO leakage.
    """
    _none: dict[str, float | None] = {
        f"{_P}funding_rate": None,
        f"{_P}funding_change_8h": None,
        f"{_P}funding_zscore": None,
        f"{_P}funding_direction": None,
    }
    if funding_df is None or funding_df.empty:
        return _none

    df = funding_df.loc[funding_df["timestamp"] <= snapshot_time].sort_values("timestamp")
    if df.empty:
        return _none

    current = float(df["funding_rate"].iloc[-1])
    result: dict[str, float | None] = {f"{_P}funding_rate": current}

    # funding_change_8h
    cutoff_8h = snapshot_time - timedelta(hours=8)
    past_8h = df.loc[df["timestamp"] <= cutoff_8h]
    if not past_8h.empty:
        prev = float(past_8h["funding_rate"].iloc[-1])
        change = current - prev
        result[f"{_P}funding_change_8h"] = change
        result[f"{_P}funding_direction"] = 1.0 if change > 0 else -1.0
    else:
        result[f"{_P}funding_change_8h"] = None
        result[f"{_P}funding_direction"] = None

    # funding_zscore: (current - 7d mean) / 7d std
    cutoff_7d = snapshot_time - timedelta(days=7)
    week = df.loc[df["timestamp"] >= cutoff_7d, "funding_rate"].astype(float)
    if len(week) >= 3:
        std = float(week.std())
        mean = float(week.mean())
        result[f"{_P}funding_zscore"] = (current - mean) / std if std > 1e-12 else 0.0
    else:
        result[f"{_P}funding_zscore"] = None

    return result


def compute_ls_features(
    ls_df: pd.DataFrame | None, snapshot_time: datetime
) -> dict[str, float | None]:
    """4 features from Binance top_account long/short ratio.

    - ls_ratio: latest long/short ratio
    - ls_ratio_change_1h: change in last 1h
    - ls_ratio_change_4h: change in last 4h
    - ls_extreme: 1 if ratio > 2.0, -1 if ratio < 0.5, else 0

    Leakage check: Binance top_account ratio published hourly with ~1h lag.
    Use only data with timestamp <= snapshot_time - 1h for safety.
    """
    _none: dict[str, float | None] = {
        f"{_P}ls_ratio": None,
        f"{_P}ls_ratio_change_1h": None,
        f"{_P}ls_ratio_change_4h": None,
        f"{_P}ls_extreme": None,
    }
    if ls_df is None or ls_df.empty:
        return _none

    safe_time = snapshot_time - timedelta(hours=1)
    df = ls_df.loc[ls_df["timestamp"] <= safe_time].sort_values("timestamp")
    if df.empty:
        return _none

    current = float(df["long_short_ratio"].iloc[-1])
    result: dict[str, float | None] = {f"{_P}ls_ratio": current}

    # ls_extreme
    if current > 2.0:
        result[f"{_P}ls_extreme"] = 1.0
    elif current < 0.5:
        result[f"{_P}ls_extreme"] = -1.0
    else:
        result[f"{_P}ls_extreme"] = 0.0

    for hours, name in [(1, "1h"), (4, "4h")]:
        cutoff = safe_time - timedelta(hours=hours)
        past = df.loc[df["timestamp"] <= cutoff]
        if not past.empty:
            result[f"{_P}ls_ratio_change_{name}"] = current - float(
                past["long_short_ratio"].iloc[-1]
            )
        else:
            result[f"{_P}ls_ratio_change_{name}"] = None

    return result


def compute_basis_1h_features(
    spot_1h_df: pd.DataFrame | None,
    perp_1h_df: pd.DataFrame | None,
    snapshot_time: datetime,
) -> dict[str, float | None]:
    """3 features from 1h perp/spot basis.

    - btc_basis_1h: (perp_close - spot_close) / spot_close
    - btc_basis_change_4h: change in basis over 4 candles
    - btc_funding_premium_annualized: basis * 365 * 24

    Leakage check: both are historical candles → NO leakage.
    """
    _none: dict[str, float | None] = {
        f"{_P}btc_basis_1h": None,
        f"{_P}btc_basis_change_4h": None,
        f"{_P}btc_funding_premium_ann": None,
    }
    if spot_1h_df is None or perp_1h_df is None:
        return _none

    spot = spot_1h_df.loc[spot_1h_df["timestamp"] <= snapshot_time].sort_values("timestamp")
    perp = perp_1h_df.loc[perp_1h_df["timestamp"] <= snapshot_time].sort_values("timestamp")
    if spot.empty or perp.empty:
        return _none

    merged = pd.merge_asof(spot, perp, on="timestamp", suffixes=("_s", "_p"), direction="nearest")
    if merged.empty:
        return _none

    merged["basis"] = (merged["close_p"] - merged["close_s"]) / merged["close_s"]
    basis_now = float(merged["basis"].iloc[-1])

    result: dict[str, float | None] = {
        f"{_P}btc_basis_1h": basis_now,
        f"{_P}btc_funding_premium_ann": basis_now * 365 * 24,
    }

    if len(merged) >= 5:
        result[f"{_P}btc_basis_change_4h"] = basis_now - float(merged["basis"].iloc[-5])
    else:
        result[f"{_P}btc_basis_change_4h"] = None

    return result


def compute_eth_btc_features(
    btc_1h_df: pd.DataFrame | None,
    eth_1h_df: pd.DataFrame | None,
    snapshot_time: datetime,
) -> dict[str, float | None]:
    """3 ETH/BTC relative features.

    - eth_btc_spread_1h: eth_return_1h - btc_return_1h
    - eth_btc_spread_4h: same over 4h
    - eth_btc_correlation_24h: rolling 24h correlation

    Leakage check: historical candles → NO leakage.
    """
    _none: dict[str, float | None] = {
        f"{_P}eth_btc_spread_1h": None,
        f"{_P}eth_btc_spread_4h": None,
        f"{_P}eth_btc_corr_24h": None,
    }
    if btc_1h_df is None or eth_1h_df is None:
        return _none

    btc = btc_1h_df.loc[btc_1h_df["timestamp"] <= snapshot_time].sort_values("timestamp")
    eth = eth_1h_df.loc[eth_1h_df["timestamp"] <= snapshot_time].sort_values("timestamp")
    if len(btc) < 2 or len(eth) < 2:
        return _none

    result: dict[str, float | None] = {}

    btc_c = btc["close"].astype(float).values
    eth_c = eth["close"].astype(float).values

    # 1h spread (1 bar lookback)
    if len(btc_c) >= 2 and len(eth_c) >= 2 and btc_c[-2] > 0 and eth_c[-2] > 0:
        btc_ret_1h = np.log(btc_c[-1] / btc_c[-2])
        eth_ret_1h = np.log(eth_c[-1] / eth_c[-2])
        result[f"{_P}eth_btc_spread_1h"] = float(eth_ret_1h - btc_ret_1h)
    else:
        result[f"{_P}eth_btc_spread_1h"] = None

    # 4h spread
    if len(btc_c) >= 5 and len(eth_c) >= 5 and btc_c[-5] > 0 and eth_c[-5] > 0:
        btc_ret_4h = np.log(btc_c[-1] / btc_c[-5])
        eth_ret_4h = np.log(eth_c[-1] / eth_c[-5])
        result[f"{_P}eth_btc_spread_4h"] = float(eth_ret_4h - btc_ret_4h)
    else:
        result[f"{_P}eth_btc_spread_4h"] = None

    # 24h rolling correlation (need 24+ bars in both)
    if len(btc) >= 25 and len(eth) >= 25:
        merged = pd.merge_asof(
            btc[["timestamp", "close"]].tail(25),
            eth[["timestamp", "close"]].tail(25),
            on="timestamp",
            suffixes=("_btc", "_eth"),
            direction="nearest",
        )
        if len(merged) >= 10:
            btc_rets = np.diff(np.log(merged["close_btc"].astype(float).values))
            eth_rets = np.diff(np.log(merged["close_eth"].astype(float).values))
            if np.std(btc_rets) > 1e-12 and np.std(eth_rets) > 1e-12:
                corr = float(np.corrcoef(btc_rets, eth_rets)[0, 1])
                result[f"{_P}eth_btc_corr_24h"] = corr
            else:
                result[f"{_P}eth_btc_corr_24h"] = None
        else:
            result[f"{_P}eth_btc_corr_24h"] = None
    else:
        result[f"{_P}eth_btc_corr_24h"] = None

    return result


# Feature names by experiment level (cumulative)
BASE_FEATURE_NAMES: list[str] = [
    "sm5_holder_count", "sm5_up_concentration", "sm5_whale_lean", "sm5_verified_lean",
    "sm5_up_price", "sm5_spread", "sm5_volume",
    "sm5_btc_return_5m", "sm5_btc_return_15m", "sm5_btc_return_1h",
    "sm5_btc_volatility_5m", "sm5_btc_volume_ratio",
    "sm5_hour_sin", "sm5_hour_cos",
]  # fmt: skip

FUNDING_FEATURES: list[str] = [
    f"{_P}funding_rate", f"{_P}funding_change_8h",
    f"{_P}funding_zscore", f"{_P}funding_direction",
]  # fmt: skip

LS_FEATURES: list[str] = [
    f"{_P}ls_ratio", f"{_P}ls_ratio_change_1h",
    f"{_P}ls_ratio_change_4h", f"{_P}ls_extreme",
]  # fmt: skip

BASIS_1H_FEATURES: list[str] = [
    f"{_P}btc_basis_1h", f"{_P}btc_basis_change_4h",
    f"{_P}btc_funding_premium_ann",
]  # fmt: skip

ETH_BTC_FEATURES: list[str] = [
    f"{_P}eth_btc_spread_1h", f"{_P}eth_btc_spread_4h",
    f"{_P}eth_btc_corr_24h",
]  # fmt: skip
