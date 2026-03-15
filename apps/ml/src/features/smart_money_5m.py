"""Smart money 5-minute features for Polymarket BTC markets (H-025).

Five compute functions that extract predictive signals from holder positioning,
market prices, temporal evolution, BTC context, and cyclic time features.
All functions return dict[str, float | None] — None means the feature
could not be computed (missing data).
"""

from __future__ import annotations

import math
from datetime import datetime

import numpy as np
import pandas as pd

# Prefix all feature names to avoid collision with hourly pipeline
_P = "sm5_"


def compute_holder_features(
    holders: list[dict],
    trader_stats: dict[str, dict],
) -> dict[str, float | None]:
    """8 features from holder positioning in the last snapshot.

    holders: list of {"wallet", "outcome_index", "amount"}
      outcome_index: 0=Up, 1=Down (Polymarket convention)
    trader_stats: wallet -> {"pnl", "vol", "rank", "verified_badge"}
    """
    result: dict[str, float | None] = {}

    n = len(holders)
    result[f"{_P}holder_count"] = float(n)

    if n == 0:
        result[f"{_P}up_concentration"] = None
        result[f"{_P}whale_lean"] = None
        result[f"{_P}pnl_weighted_lean"] = None
        result[f"{_P}verified_lean"] = None
        result[f"{_P}avg_pnl_up"] = None
        result[f"{_P}avg_pnl_down"] = None
        result[f"{_P}pnl_divergence"] = None
        return result

    # Directions: +1 for Up (outcome_index=0), -1 for Down (outcome_index=1)
    up_holders = [h for h in holders if h["outcome_index"] == 0]
    down_holders = [h for h in holders if h["outcome_index"] == 1]
    n_up = len(up_holders)

    # --- up_concentration: fraction of holders betting Up ---
    result[f"{_P}up_concentration"] = n_up / n

    # --- whale_lean: lean of top-3 holders by amount ---
    sorted_by_amount = sorted(holders, key=lambda h: h["amount"], reverse=True)
    top3 = sorted_by_amount[:3]
    if top3:
        directions = [1.0 if h["outcome_index"] == 0 else -1.0 for h in top3]
        result[f"{_P}whale_lean"] = sum(directions) / len(directions)
    else:
        result[f"{_P}whale_lean"] = None

    # --- pnl_weighted_lean: lean weighted by abs(PnL) ---
    pnl_num, pnl_den = 0.0, 0.0
    for h in holders:
        stats = trader_stats.get(h["wallet"])
        if stats is None or stats.get("pnl") is None:
            continue
        direction = 1.0 if h["outcome_index"] == 0 else -1.0
        weight = abs(stats["pnl"])
        pnl_num += direction * weight
        pnl_den += weight

    result[f"{_P}pnl_weighted_lean"] = (pnl_num / pnl_den) if pnl_den > 0 else None

    # --- verified_lean: lean of verified traders only ---
    ver_dirs: list[float] = []
    for h in holders:
        stats = trader_stats.get(h["wallet"])
        if stats is not None and stats.get("verified_badge"):
            ver_dirs.append(1.0 if h["outcome_index"] == 0 else -1.0)
    result[f"{_P}verified_lean"] = (sum(ver_dirs) / len(ver_dirs)) if ver_dirs else None

    # --- avg_pnl_up / avg_pnl_down / pnl_divergence ---
    pnl_up = [
        trader_stats[h["wallet"]]["pnl"]
        for h in up_holders
        if h["wallet"] in trader_stats and trader_stats[h["wallet"]].get("pnl") is not None
    ]
    pnl_down = [
        trader_stats[h["wallet"]]["pnl"]
        for h in down_holders
        if h["wallet"] in trader_stats and trader_stats[h["wallet"]].get("pnl") is not None
    ]

    avg_up = (sum(pnl_up) / len(pnl_up)) if pnl_up else None
    avg_down = (sum(pnl_down) / len(pnl_down)) if pnl_down else None
    result[f"{_P}avg_pnl_up"] = avg_up
    result[f"{_P}avg_pnl_down"] = avg_down
    result[f"{_P}pnl_divergence"] = (
        (avg_up - avg_down) if avg_up is not None and avg_down is not None else None
    )

    return result


def compute_market_features(
    up_price: float,
    down_price: float,
    volume: float,
) -> dict[str, float | None]:
    """3 features from market prices and volume."""
    return {
        f"{_P}up_price": up_price,
        f"{_P}spread": up_price - (1.0 - down_price),
        f"{_P}volume": volume,
    }


def compute_evolution_features(
    snapshots_sorted: list[dict],
) -> dict[str, float | None]:
    """3 features from temporal evolution across multiple snapshots.

    snapshots_sorted: list of dicts sorted by snapshot_time ASC, each having:
      {"up_price", "holder_count", "up_concentration"}
    Uses first and last snapshot to compute deltas.
    """
    result: dict[str, float | None] = {}

    if len(snapshots_sorted) < 2:
        return {
            f"{_P}price_momentum": None,
            f"{_P}conviction_change": None,
            f"{_P}holder_velocity": None,
        }

    first = snapshots_sorted[0]
    last = snapshots_sorted[-1]

    result[f"{_P}price_momentum"] = last["up_price"] - first["up_price"]
    result[f"{_P}conviction_change"] = last["up_concentration"] - first["up_concentration"]
    result[f"{_P}holder_velocity"] = last["holder_count"] - first["holder_count"]

    return result


def compute_btc_context_features(
    klines_5m_df: pd.DataFrame,
    end_time: datetime,
) -> dict[str, float | None]:
    """5 features from BTC 5m klines as market context.

    klines_5m_df: DataFrame with columns: timestamp, close, volume.
      Rows sorted by timestamp ascending.
    end_time: snapshot time (pre-market). Must NOT be end_date to avoid leakage.
    """
    none_result: dict[str, float | None] = {
        f"{_P}btc_return_5m": None,
        f"{_P}btc_return_15m": None,
        f"{_P}btc_return_1h": None,
        f"{_P}btc_volatility_5m": None,
        f"{_P}btc_volume_ratio": None,
    }

    if klines_5m_df is None or len(klines_5m_df) < 2:
        return none_result

    # Filter to candles completed before end_time
    mask = klines_5m_df["timestamp"] <= end_time
    df = klines_5m_df.loc[mask]

    if len(df) < 2:
        return none_result

    closes = df["close"].values
    result: dict[str, float | None] = {}

    # Log returns over various lookbacks (in number of 5m bars)
    for bars, name in [(1, "5m"), (3, "15m"), (12, "1h")]:
        if len(closes) > bars and closes[-(bars + 1)] > 0:
            result[f"{_P}btc_return_{name}"] = float(np.log(closes[-1] / closes[-(bars + 1)]))
        else:
            result[f"{_P}btc_return_{name}"] = None

    # Volatility: std of log returns over last 12 bars
    if len(closes) >= 13:
        log_rets = np.diff(np.log(closes[-13:]))
        result[f"{_P}btc_volatility_5m"] = float(np.std(log_rets))
    else:
        result[f"{_P}btc_volatility_5m"] = None

    # Volume ratio: last bar / mean of last 12 bars
    volumes = df["volume"].values
    if len(volumes) >= 12:
        mean_vol = float(np.mean(volumes[-12:]))
        if mean_vol > 0:
            result[f"{_P}btc_volume_ratio"] = float(volumes[-1]) / mean_vol
        else:
            result[f"{_P}btc_volume_ratio"] = None
    else:
        result[f"{_P}btc_volume_ratio"] = None

    return result


def compute_basis_features(
    klines_5m_df: pd.DataFrame,
    perp_klines_df: pd.DataFrame,
    end_time: datetime,
) -> dict[str, float | None]:
    """3 features from BTC perp/spot basis.

    Returns:
        btc_basis: (perp_close - spot_close) / spot_close at T-10m snapshot
        btc_basis_change_15m: change in basis over last 15m (3 candles)
        btc_funding_premium: basis annualized (basis * 365 * 24 * 12) as proxy
    """
    none_result: dict[str, float | None] = {
        f"{_P}btc_basis": None,
        f"{_P}btc_basis_change_15m": None,
        f"{_P}btc_funding_premium": None,
    }

    if klines_5m_df is None or perp_klines_df is None:
        return none_result
    if len(klines_5m_df) < 2 or len(perp_klines_df) < 2:
        return none_result

    # Filter to candles completed before end_time
    spot = klines_5m_df.loc[klines_5m_df["timestamp"] <= end_time].copy()
    perp = perp_klines_df.loc[perp_klines_df["timestamp"] <= end_time].copy()

    if len(spot) < 1 or len(perp) < 1:
        return none_result

    # Merge on nearest timestamp
    spot = spot.sort_values("timestamp")
    perp = perp.sort_values("timestamp")
    merged = pd.merge_asof(
        spot, perp, on="timestamp", suffixes=("_spot", "_perp"), direction="nearest"
    )

    if len(merged) < 1:
        return none_result

    # Compute basis series
    merged["basis"] = (merged["close_perp"] - merged["close_spot"]) / merged["close_spot"]

    basis_now = float(merged["basis"].iloc[-1])
    result: dict[str, float | None] = {}
    result[f"{_P}btc_basis"] = basis_now

    # basis_change_15m: 3 candles back
    if len(merged) >= 4:
        basis_3_ago = float(merged["basis"].iloc[-4])
        result[f"{_P}btc_basis_change_15m"] = basis_now - basis_3_ago
    else:
        result[f"{_P}btc_basis_change_15m"] = None

    # funding_premium: annualized
    result[f"{_P}btc_funding_premium"] = basis_now * 365 * 24 * 12

    return result


def compute_taker_volume_features(
    klines_df: pd.DataFrame, end_time: datetime
) -> dict[str, float | None]:
    """3 taker volume ratios from last completed candle before end_time.

    Same candle as btc_return_5m — no look-ahead. EXP-019 leakage audit: PASS.
    """
    _none: dict[str, float | None] = {
        f"{_P}btc_taker_buy_ratio": None,
        f"{_P}btc_taker_sell_ratio": None,
        f"{_P}btc_taker_imbalance": None,
    }
    if klines_df is None or len(klines_df) < 1:
        return _none
    df = klines_df.loc[klines_df["timestamp"] <= end_time]
    if len(df) < 1 or "taker_buy_volume" not in df.columns:
        return _none

    last = df.iloc[-1]
    vol, tbv = float(last["volume"]), float(last["taker_buy_volume"])
    tsv = float(last["taker_sell_volume"]) if "taker_sell_volume" in df.columns else vol - tbv
    total = tbv + tsv
    return {
        f"{_P}btc_taker_buy_ratio": (tbv / vol) if vol > 0 else None,
        f"{_P}btc_taker_sell_ratio": (tsv / vol) if vol > 0 else None,
        f"{_P}btc_taker_imbalance": ((tbv - tsv) / total) if total > 0 else None,
    }


def compute_temporal_features_5m(
    end_time: datetime,
) -> dict[str, float | None]:
    """2 cyclic temporal features from market end time."""
    hour = end_time.hour + end_time.minute / 60.0
    return {
        f"{_P}hour_sin": math.sin(2 * math.pi * hour / 24.0),
        f"{_P}hour_cos": math.cos(2 * math.pi * hour / 24.0),
    }


# Canonical feature order for all 21 features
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
    # Temporal (2)
    f"{_P}hour_sin",
    f"{_P}hour_cos",
]
