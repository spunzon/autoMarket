"""Derivatives features: Open Interest changes and liquidation volume.

Open Interest features:
  oi_current        — latest OI value (number of contracts)
  oi_change_1h      — % change in OI over last 1h
  oi_change_4h      — % change in OI over last 4h
  oi_change_24h     — % change in OI over last 24h

Liquidation features:
  liq_volume_1h     — total notional liquidated in last 1h (USD)
  liq_buy_ratio_1h  — fraction of liquidations that are BUY-side (shorts liquidated)
  liq_count_1h      — number of liquidation events in last 1h

Note: Liquidations cannot be backfilled — only available going forward from when
the collector started running. Historical rows will have null liq_* features.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig


def _pct_change(
    values: np.ndarray,
    window: int,
) -> float | None:
    """Compute percentage change over `window` bars."""
    if len(values) <= window:
        return None
    past = values[-(window + 1)]
    current = values[-1]
    if past == 0:
        return None
    return float((current - past) / past)


def compute_derivatives_features(
    open_interest: pd.DataFrame | None,
    liquidations: pd.DataFrame | None,
    timestamp: datetime | None = None,
    config: FeatureConfig | None = None,
) -> dict[str, float | None]:
    """Compute open interest and liquidation features.

    Args:
        open_interest: DataFrame with columns (timestamp, open_interest, sum_open_interest_value).
                       Rows sorted ascending.
        liquidations: DataFrame with columns (timestamp, side, qty, price, notional).
                      Rows sorted ascending.
        timestamp: Current hour timestamp (for 1h window on liquidations).
        config: Feature configuration (unused for now, future extensibility).

    Returns dict with oi_* and liq_* features.
    """
    result: dict[str, float | None] = {
        "oi_current": None,
        "oi_change_1h": None,
        "oi_change_4h": None,
        "oi_change_24h": None,
        "liq_volume_1h": None,
        "liq_buy_ratio_1h": None,
        "liq_count_1h": None,
    }

    # -- Open Interest features ----------------------------------------
    if open_interest is not None and not open_interest.empty:
        oi_vals = open_interest["open_interest"].values.astype(float)
        result["oi_current"] = float(oi_vals[-1])
        result["oi_change_1h"] = _pct_change(oi_vals, 1)
        result["oi_change_4h"] = _pct_change(oi_vals, 4)
        result["oi_change_24h"] = _pct_change(oi_vals, 24)

    # -- Liquidation features ------------------------------------------
    if liquidations is not None and not liquidations.empty and timestamp is not None:
        # Only look at last 1 hour
        cutoff = timestamp - timedelta(hours=1)
        if "timestamp" in liquidations.columns:
            ts_col = liquidations["timestamp"]
            # Handle both tz-aware and tz-naive
            if ts_col.dtype == "object" or str(ts_col.dtype).startswith("datetime"):
                try:
                    if ts_col.dt.tz is None:
                        recent = liquidations[ts_col >= cutoff.replace(tzinfo=None)]
                    else:
                        recent = liquidations[ts_col >= cutoff]
                except Exception:
                    recent = liquidations
            else:
                recent = liquidations
        else:
            recent = liquidations

        if not recent.empty and "notional" in recent.columns:
            notional = recent["notional"].fillna(0).values
            result["liq_volume_1h"] = float(np.sum(notional))
            result["liq_count_1h"] = int(len(recent))

            if "side" in recent.columns and len(recent) > 0:
                buy_mask = recent["side"].str.upper() == "BUY"
                buy_notional = recent.loc[buy_mask, "notional"].fillna(0).sum()
                total_notional = recent["notional"].fillna(0).sum()
                result["liq_buy_ratio_1h"] = (
                    float(buy_notional / total_notional) if total_notional > 0 else None
                )

    return result
