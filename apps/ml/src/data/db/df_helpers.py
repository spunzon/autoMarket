"""Shared helpers for converting SQLAlchemy rows to DataFrames."""

from __future__ import annotations

import pandas as pd

KLINE_COLS = [
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "taker_buy_volume",
    "taker_sell_volume",
    "num_trades",
]
FUNDING_COLS = ["timestamp", "funding_rate"]
POLY_COLS = ["timestamp", "yes_price", "no_price", "volume", "spread"]
OI_COLS = ["timestamp", "open_interest", "sum_open_interest_value"]
LIQ_COLS = ["timestamp", "side", "qty", "price", "notional"]
TRENDS_COLS = ["timestamp", "interest"]


def rows_to_df(rows: list, columns: list[str]) -> pd.DataFrame:
    """Convert SQLAlchemy model instances to a DataFrame."""
    if not rows:
        return pd.DataFrame(columns=columns)
    data = [{col: getattr(row, col) for col in columns} for row in rows]
    return pd.DataFrame(data)
