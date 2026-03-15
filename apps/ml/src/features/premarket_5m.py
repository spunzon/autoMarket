"""Pre-market 5-minute features — 18 features available before market opens.

Uses the T-5min-before-close snapshot (= 5min before open) which already has
holder positioning data, plus market prices, BTC context, and temporal features.

Feature groups (18 total):
  8 holder features  — from pre-open snapshot (T-10min before close)
  3 market features  — up_price, spread, volume from pre-open snapshot
  5 BTC context      — from klines ending before reference time
  2 temporal          — cyclic hour encoding
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.features.smart_money_5m import (
    compute_btc_context_features,
    compute_holder_features,
    compute_market_features,
    compute_temporal_features_5m,
)

logger = logging.getLogger(__name__)

# 14 pre-market features: holders(4) + market(3) + BTC(5) + temporal(2)
# PNL features excluded: polymarket_trader_stats has no temporal cutoff,
# so sm5_pnl_weighted_lean, sm5_avg_pnl_up, sm5_avg_pnl_down, sm5_pnl_divergence
# leak future PnL data into training (see inference.py PNL_FEATURES).
PREMARKET_FEATURE_NAMES: list[str] = [
    # Holder (4) — PNL-based features excluded (temporal leakage)
    "sm5_holder_count",
    "sm5_up_concentration",
    "sm5_whale_lean",
    "sm5_verified_lean",
    # Market (3)
    "sm5_up_price",
    "sm5_spread",
    "sm5_volume",
    # BTC context (5)
    "sm5_btc_return_5m",
    "sm5_btc_return_15m",
    "sm5_btc_return_1h",
    "sm5_btc_volatility_5m",
    "sm5_btc_volume_ratio",
    # Temporal (2)
    "sm5_hour_sin",
    "sm5_hour_cos",
]

MIN_HOLDERS = 2


def compute_premarket_features(
    ref_time: datetime,
    session: Session,
    condition_id: str | None = None,
    snapshot_data: dict | None = None,
    series_id: str = "10684",
    market_duration_min: int = 5,
) -> dict[str, float] | None:
    """Compute 18 pre-market features.

    Args:
        ref_time: current time (before market open) for kline/temporal features
        session: DB session for kline queries
        condition_id: if provided, load the latest pre-open snapshot from DB
        snapshot_data: pre-loaded snapshot dict with keys:
            up_price, down_price, volume, holders, trader_stats

    Returns dict of feature_name -> value, or None if insufficient data.
    """
    feats: dict[str, float | None] = {}

    # --- Holder + Market features from snapshot ---
    if snapshot_data is not None:
        holders = snapshot_data.get("holders", [])
        trader_stats = snapshot_data.get("trader_stats", {})
        feats.update(compute_holder_features(holders, trader_stats))
        feats.update(
            compute_market_features(
                snapshot_data.get("up_price", 0.5),
                snapshot_data.get("down_price", 0.5),
                snapshot_data.get("volume", 0.0),
            )
        )
    elif condition_id is not None:
        snap = _load_preopen_snapshot(condition_id, ref_time, session, series_id)
        if snap is not None:
            feats.update(compute_holder_features(snap["holders"], snap["trader_stats"]))
            feats.update(
                compute_market_features(
                    snap["up_price"],
                    snap["down_price"],
                    snap["volume"],
                )
            )
        else:
            # No pre-open snapshot — fill holder+market with None
            feats.update(compute_holder_features([], {}))
            feats.update(compute_market_features(0.5, 0.5, 0.0))
    else:
        feats.update(compute_holder_features([], {}))
        feats.update(compute_market_features(0.5, 0.5, 0.0))

    # --- BTC context features from klines ---
    kline_start = ref_time - timedelta(hours=2)
    kline_rows = session.execute(
        text(
            "SELECT timestamp, close, volume "
            "FROM raw_klines "
            "WHERE symbol = 'BTCUSDT' AND interval = '5m' "
            "  AND timestamp >= :start AND timestamp < :end "
            "ORDER BY timestamp ASC"
        ),
        {"start": kline_start, "end": ref_time},
    ).fetchall()

    klines_df = (
        pd.DataFrame(kline_rows, columns=["timestamp", "close", "volume"])
        if kline_rows
        else pd.DataFrame(columns=["timestamp", "close", "volume"])
    )
    feats.update(compute_btc_context_features(klines_df, ref_time))

    # --- Temporal features ---
    feats.update(compute_temporal_features_5m(ref_time))

    if feats.get("sm5_btc_return_5m") is None:
        logger.debug("premarket: btc_return_5m missing at %s", ref_time)
        return None

    return {name: feats.get(name) or 0.0 for name in PREMARKET_FEATURE_NAMES}


def _load_preopen_snapshot(
    condition_id: str,
    ref_time: datetime,
    session: Session,
    series_id: str = "10684",
) -> dict | None:
    """Load the latest snapshot before ref_time for a condition_id."""
    snap_row = session.execute(
        text(
            "SELECT id, up_price, down_price, volume "
            "FROM polymarket_market_snapshots "
            "WHERE condition_id = :cid AND series_id = :sid "
            "  AND snapshot_time <= :ref "
            "ORDER BY snapshot_time DESC LIMIT 1"
        ),
        {"cid": condition_id, "ref": ref_time, "sid": series_id},
    ).fetchone()

    if snap_row is None:
        return None

    snap_id = str(snap_row[0])
    holders_rows = session.execute(
        text(
            "SELECT wallet, outcome_index, amount "
            "FROM polymarket_holder_snapshots "
            "WHERE snapshot_id = :sid"
        ),
        {"sid": snap_id},
    ).fetchall()

    holders = [
        {"wallet": r[0], "outcome_index": int(r[1]), "amount": float(r[2])} for r in holders_rows
    ]

    if len(holders) < MIN_HOLDERS:
        return None

    wallets = [h["wallet"] for h in holders]
    stats_rows = session.execute(
        text(
            "SELECT wallet, pnl, vol, rank, verified_badge "
            "FROM polymarket_trader_stats WHERE wallet = ANY(:wallets)"
        ),
        {"wallets": wallets},
    ).fetchall()

    trader_stats = {
        r[0]: {
            "pnl": float(r[1]) if r[1] is not None else None,
            "vol": float(r[2]) if r[2] is not None else None,
            "rank": int(r[3]) if r[3] is not None else None,
            "verified_badge": bool(r[4]),
        }
        for r in stats_rows
    }

    return {
        "up_price": float(snap_row[1]) if snap_row[1] else 0.5,
        "down_price": float(snap_row[2]) if snap_row[2] else 0.5,
        "volume": float(snap_row[3]) if snap_row[3] else 0.0,
        "holders": holders,
        "trader_stats": trader_stats,
    }
