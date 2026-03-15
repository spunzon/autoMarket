"""Batch data loader for premarket 1h model — EXP-021 to EXP-025.

Loads ALL hourly market snapshots (not just one per market) to maximise
training data: 4,252 snapshots from 428 markets vs 398 previously.
Also loads funding, L/S, 1h klines for new feature groups.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.features.premarket_1h import (
    compute_basis_1h_features,
    compute_eth_btc_features,
    compute_funding_features,
    compute_ls_features,
)
from src.features.smart_money_5m import (
    compute_btc_context_features,
    compute_holder_features,
    compute_market_features,
    compute_temporal_features_5m,
)

SERIES_ID = "10114"
MIN_HOLDERS = 2


def load_all_hourly_snapshots(min_gap_minutes: int = 60) -> list[dict]:
    """Load resolved hourly snapshots with holders and stats.

    Filters out snapshots too close to market close to prevent leakage
    (up_price near close reveals outcome). Default: keep only snapshots
    taken >= 60 min before end_date.

    Returns one dict per snapshot (multiple per market) sorted by
    snapshot_time ASC. Each has: condition_id, end_date, outcome,
    snapshot_time, up_price, down_price, volume, holders, trader_stats.
    """
    session = SessionLocal()
    try:
        # 1) All snapshots for resolved hourly markets (filter close-to-resolution)
        rows = session.execute(
            text("""
            SELECT s.id, s.condition_id, s.end_date, s.outcome,
                   s.snapshot_time, s.up_price, s.down_price, s.volume
            FROM polymarket_market_snapshots s
            WHERE s.series_id = :sid AND s.outcome IS NOT NULL
              AND EXTRACT(EPOCH FROM s.end_date - s.snapshot_time) / 60 >= :min_gap
            ORDER BY s.snapshot_time ASC
        """),
            {"sid": SERIES_ID, "min_gap": min_gap_minutes},
        ).fetchall()

        if not rows:
            return []

        snap_ids = [str(r[0]) for r in rows]

        # 2) Holders for all snapshots
        holders_by_snap: dict[str, list[dict]] = {}
        for chunk_start in range(0, len(snap_ids), 500):
            chunk = snap_ids[chunk_start : chunk_start + 500]
            h_rows = session.execute(
                text(
                    "SELECT snapshot_id, wallet, outcome_index, amount "
                    "FROM polymarket_holder_snapshots WHERE snapshot_id = ANY(:sids)"
                ),
                {"sids": chunk},
            ).fetchall()
            for sid, wallet, oi, amount in h_rows:
                holders_by_snap.setdefault(str(sid), []).append(
                    {"wallet": wallet, "outcome_index": int(oi), "amount": float(amount)}
                )

        # 3) All trader stats
        stats_rows = session.execute(
            text("SELECT wallet, pnl, vol, rank, verified_badge FROM polymarket_trader_stats")
        ).fetchall()
        all_stats = {
            r[0]: {
                "pnl": float(r[1]) if r[1] is not None else None,
                "vol": float(r[2]) if r[2] is not None else None,
                "rank": int(r[3]) if r[3] is not None else None,
                "verified_badge": bool(r[4]),
            }
            for r in stats_rows
        }

        bundles = []
        for snap_id_raw, cid, end_date, outcome, snap_time, up_p, down_p, vol in rows:
            snap_id = str(snap_id_raw)
            holders = holders_by_snap.get(snap_id, [])
            wallets = {h["wallet"] for h in holders}
            bundles.append(
                {
                    "snap_id": snap_id,
                    "condition_id": cid,
                    "end_date": end_date,
                    "outcome": int(outcome),
                    "snapshot_time": snap_time,
                    "up_price": float(up_p) if up_p else 0.5,
                    "down_price": float(down_p) if down_p else 0.5,
                    "volume": float(vol) if vol else 0.0,
                    "holders": holders,
                    "trader_stats": {w: all_stats[w] for w in wallets if w in all_stats},
                }
            )
        return bundles
    finally:
        session.close()


def load_funding_data(start: datetime, end: datetime) -> pd.DataFrame:
    """Load BTCUSDT funding rates between start and end."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, funding_rate FROM raw_funding "
                "WHERE symbol = 'BTCUSDT' AND timestamp >= :s AND timestamp <= :e "
                "ORDER BY timestamp ASC"
            ),
            {"s": start - timedelta(days=8), "e": end},
        ).fetchall()
    finally:
        session.close()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "funding_rate"])
    return pd.DataFrame(rows, columns=["timestamp", "funding_rate"])


def load_ls_data(start: datetime, end: datetime) -> pd.DataFrame:
    """Load BTCUSDT top_account L/S ratio between start and end."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, ls_ratio FROM raw_long_short "
                "WHERE symbol = 'BTCUSDT' AND source = 'top_account' "
                "AND timestamp >= :s AND timestamp <= :e ORDER BY timestamp ASC"
            ),
            {"s": start - timedelta(hours=6), "e": end},
        ).fetchall()
    finally:
        session.close()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "long_short_ratio"])
    return pd.DataFrame(rows, columns=["timestamp", "long_short_ratio"])


def load_1h_klines(symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
    """Load 1h klines for a symbol between start and end."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, close, volume FROM raw_klines "
                "WHERE symbol = :sym AND interval = '1h' "
                "AND timestamp >= :s AND timestamp <= :e ORDER BY timestamp ASC"
            ),
            {"sym": symbol, "s": start - timedelta(hours=25), "e": end},
        ).fetchall()
    finally:
        session.close()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "close", "volume"])
    return pd.DataFrame(rows, columns=["timestamp", "close", "volume"])


def load_5m_klines(start: datetime, end: datetime) -> pd.DataFrame:
    """Load BTCUSDT 5m klines for BTC context features."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, close, volume FROM raw_klines "
                "WHERE symbol = 'BTCUSDT' AND interval = '5m' "
                "AND timestamp >= :s AND timestamp <= :e ORDER BY timestamp ASC"
            ),
            {"s": start - timedelta(hours=2), "e": end},
        ).fetchall()
    finally:
        session.close()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "close", "volume"])
    return pd.DataFrame(rows, columns=["timestamp", "close", "volume"])


def build_1h_dataset(
    bundles: list[dict],
    klines_5m: pd.DataFrame,
    feature_names: list[str],
    funding_df: pd.DataFrame | None = None,
    ls_df: pd.DataFrame | None = None,
    spot_1h: pd.DataFrame | None = None,
    perp_1h: pd.DataFrame | None = None,
    eth_1h: pd.DataFrame | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Build X, y from hourly snapshots with requested feature set."""
    x_rows: list[list[float]] = []
    y_vec: list[int] = []
    skipped = 0

    for b in bundles:
        snap_time = b["snapshot_time"]
        feats: dict[str, float | None] = {}

        # Base features (holder + market + BTC context + temporal)
        holders = b["holders"]
        if len(holders) >= MIN_HOLDERS:
            feats.update(compute_holder_features(holders, b["trader_stats"]))
            feats.update(compute_market_features(b["up_price"], b["down_price"], b["volume"]))
        else:
            feats.update(compute_holder_features([], {}))
            feats.update(compute_market_features(b["up_price"], b["down_price"], b["volume"]))

        feats.update(compute_btc_context_features(klines_5m, snap_time))
        feats.update(compute_temporal_features_5m(snap_time))

        if feats.get("sm5_btc_return_5m") is None:
            skipped += 1
            continue

        # Optional new feature groups
        if funding_df is not None:
            feats.update(compute_funding_features(funding_df, snap_time))
        if ls_df is not None:
            feats.update(compute_ls_features(ls_df, snap_time))
        if spot_1h is not None and perp_1h is not None:
            feats.update(compute_basis_1h_features(spot_1h, perp_1h, snap_time))
        if eth_1h is not None and spot_1h is not None:
            feats.update(compute_eth_btc_features(spot_1h, eth_1h, snap_time))

        row = [feats.get(name, 0.0) or 0.0 for name in feature_names]
        x_rows.append(row)
        y_vec.append(b["outcome"])

    if skipped:
        print(f"  Skipped {skipped} snapshots (no BTC klines)")

    if not x_rows:
        return np.empty((0, len(feature_names))), np.empty(0)
    return np.array(x_rows), np.array(y_vec)
