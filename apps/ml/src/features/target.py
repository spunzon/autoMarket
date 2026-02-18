"""Target computation: next-hour price direction label."""

from __future__ import annotations

import pandas as pd


def compute_target(klines_1h: pd.DataFrame, current_idx: int) -> int | None:
    """Compute binary target label based on next-hour close.

    Returns:
        1 if close[current_idx + 1] > close[current_idx]
        0 if close[current_idx + 1] < close[current_idx]
        None if equal or out of bounds (exclude from training)
    """
    if current_idx < 0 or current_idx + 1 >= len(klines_1h):
        return None

    current_close = float(klines_1h["close"].iloc[current_idx])
    next_close = float(klines_1h["close"].iloc[current_idx + 1])

    if next_close > current_close:
        return 1
    if next_close < current_close:
        return 0
    return None  # equal — ambiguous, exclude
