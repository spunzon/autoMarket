#!/usr/bin/env python
"""Build sequence dataset of hourly returns for H-011 experiment.

For each hour t (from t=N to t=T):
    X[t] = [r_{t-N}, r_{t-N+1}, ..., r_{t-1}]   (N lagged returns)
    y[t] = 1 if close_t > close_{t-1} else 0       (target: went up)

Usage (inside ml-api container):
    python scripts/build_sequence_dataset.py --window 24 --output data/sequence_dataset_w24.npz
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from src.data.db.queries import get_klines
from src.data.db.session import SessionLocal


def build_sequence_dataset(
    window: int,
    symbol: str = "BTCUSDT",
    interval: str = "1h",
) -> tuple[np.ndarray, np.ndarray, list]:
    """Build X (sequences of returns) and y (direction labels) from raw klines.

    Returns (X, y, timestamps) where:
        X: shape (n_samples, window) - lagged returns
        y: shape (n_samples,) - binary labels
        timestamps: list of datetime for each sample
    """
    session = SessionLocal()
    try:
        klines = get_klines(session, symbol=symbol, interval=interval)
    finally:
        session.close()

    if len(klines) < window + 2:
        print(f"ERROR: Need at least {window + 2} klines, got {len(klines)}")
        sys.exit(1)

    # Extract close prices and timestamps
    closes = np.array([k.close for k in klines], dtype=np.float64)
    timestamps = [k.timestamp for k in klines]

    # Compute returns: r_t = (close_t - close_{t-1}) / close_{t-1}
    returns = np.diff(closes) / closes[:-1]

    # Check for invalid values
    invalid_mask = ~np.isfinite(returns)
    n_invalid = invalid_mask.sum()
    if n_invalid > 0:
        print(f"WARNING: {n_invalid} non-finite returns found, replacing with 0")
        returns[invalid_mask] = 0.0

    # Build sequences: for each t from window to len(returns)-1
    # X[t] = returns[t-window:t], y[t] = 1 if returns[t] > 0
    n_samples = len(returns) - window
    if n_samples <= 0:
        print(f"ERROR: Not enough data. {len(returns)} returns, window={window}")
        sys.exit(1)

    X = np.zeros((n_samples, window), dtype=np.float64)
    y = np.zeros(n_samples, dtype=np.int32)
    ts_list = []

    for i in range(n_samples):
        t = i + window  # index into returns array
        X[i] = returns[t - window : t]
        y[i] = 1 if returns[t] > 0 else 0
        # timestamp of the candle being predicted (t+1 in klines, since returns[t] = klines[t+1] - klines[t])
        ts_list.append(timestamps[t + 1])

    return X, y, ts_list


def main():
    parser = argparse.ArgumentParser(description="Build sequence dataset for H-011")
    parser.add_argument("--window", type=int, default=24, help="Lookback window size (N)")
    parser.add_argument("--symbol", default="BTCUSDT", help="Trading pair")
    parser.add_argument("--interval", default="1h", help="Kline interval")
    parser.add_argument("--output", default=None, help="Output .npz file path")
    args = parser.parse_args()

    if args.output is None:
        args.output = f"data/sequence_dataset_w{args.window}.npz"

    print(
        f"Building sequence dataset: window={args.window}, symbol={args.symbol}, interval={args.interval}"
    )
    print()

    X, y, timestamps = build_sequence_dataset(
        window=args.window,
        symbol=args.symbol,
        interval=args.interval,
    )

    # Statistics
    n_up = int(y.sum())
    n_down = len(y) - n_up
    pct_up = n_up / len(y) * 100

    print(f"Window={args.window}: {X.shape[0]} samples × {X.shape[1]} features")
    print(f"Target distribution: {n_up} up ({pct_up:.1f}%) / {n_down} down ({100 - pct_up:.1f}%)")
    print()

    # Return statistics
    flat_returns = X.flatten()
    print("Return statistics:")
    print(f"  Mean:  {flat_returns.mean():.6f}")
    print(f"  Std:   {flat_returns.std():.6f}")
    print(f"  Min:   {flat_returns.min():.6f}")
    print(f"  Max:   {flat_returns.max():.6f}")
    print()

    # Save
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Convert timestamps to ISO strings for storage
    ts_strings = np.array([ts.isoformat() for ts in timestamps])

    np.savez(
        output_path,
        X=X,
        y=y,
        timestamps=ts_strings,
        window=np.array([args.window]),
        symbol=np.array([args.symbol]),
    )
    print(f"Saved to: {output_path}")


if __name__ == "__main__":
    main()
