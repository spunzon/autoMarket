"""Batch data loader for smart money 5-minute features (H-025).

Loads resolved 5m markets, their snapshots, holders, and trader stats
from the DB in efficient batch queries. Builds the feature matrix
by calling the compute functions from smart_money_5m.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.features.smart_money_5m import (
    FEATURE_NAMES,
    compute_basis_features,
    compute_btc_context_features,
    compute_evolution_features,
    compute_holder_features,
    compute_interaction_features,
    compute_market_features,
    compute_oi_change_features,
    compute_rolling_taker_imbalance,
    compute_taker_volume_features,
    compute_temporal_features_5m,
    compute_vwap_deviation,
)

SERIES_ID_5M = "10684"
MIN_HOLDERS = 2


@dataclass
class MarketBundle:
    """All data for one resolved 5m market."""

    condition_id: str
    end_date: datetime
    outcome: int  # 1=Up, 0=Down
    snapshots: list[dict] = field(default_factory=list)
    holders_by_snapshot: dict[str, list[dict]] = field(default_factory=dict)
    trader_stats: dict[str, dict] = field(default_factory=dict)


def load_resolved_markets_batch() -> list[MarketBundle]:
    """Load all resolved 5m markets with snapshots, holders, and trader stats.

    Uses 4 batch queries to avoid N+1 problems.
    Returns list of MarketBundle sorted by end_date ASC.
    """
    session = SessionLocal()
    try:
        return _load_bundles(session)
    finally:
        session.close()


def _load_bundles(session) -> list[MarketBundle]:
    """Inner loader using the provided session."""
    # 1) Resolved markets (distinct condition_ids with outcome)
    markets = session.execute(
        text(
            "SELECT DISTINCT ON (condition_id) "
            "  condition_id, end_date, outcome "
            "FROM polymarket_market_snapshots "
            "WHERE series_id = :sid AND outcome IS NOT NULL "
            "ORDER BY condition_id, end_date"
        ),
        {"sid": SERIES_ID_5M},
    ).fetchall()

    if not markets:
        return []

    cids = [r[0] for r in markets]
    bundles_by_cid: dict[str, MarketBundle] = {}
    for cid, end_date, outcome in markets:
        bundles_by_cid[cid] = MarketBundle(
            condition_id=cid,
            end_date=end_date,
            outcome=int(outcome),
        )

    # 2) All snapshots for these condition_ids
    snapshots = session.execute(
        text(
            "SELECT id, condition_id, snapshot_time, up_price, down_price, volume "
            "FROM polymarket_market_snapshots "
            "WHERE condition_id = ANY(:cids) AND series_id = :sid "
            "ORDER BY condition_id, snapshot_time ASC"
        ),
        {"cids": cids, "sid": SERIES_ID_5M},
    ).fetchall()

    snapshot_ids = []
    for sid, cid, snap_time, up_p, down_p, vol in snapshots:
        snap_id = str(sid)
        snapshot_ids.append(snap_id)
        if cid in bundles_by_cid:
            bundles_by_cid[cid].snapshots.append(
                {
                    "id": snap_id,
                    "snapshot_time": snap_time,
                    "up_price": float(up_p) if up_p else 0.5,
                    "down_price": float(down_p) if down_p else 0.5,
                    "volume": float(vol) if vol else 0.0,
                }
            )

    # 3) All holders for these snapshots
    # Build O(1) lookup: snapshot_id -> condition_id
    snap_to_cid: dict[str, str] = {}
    for bundle in bundles_by_cid.values():
        for snap in bundle.snapshots:
            snap_to_cid[snap["id"]] = bundle.condition_id

    if snapshot_ids:
        holders = session.execute(
            text(
                "SELECT snapshot_id, wallet, outcome_index, amount "
                "FROM polymarket_holder_snapshots "
                "WHERE snapshot_id = ANY(:sids)"
            ),
            {"sids": snapshot_ids},
        ).fetchall()

        for snap_id, wallet, oi, amount in holders:
            snap_key = str(snap_id)
            cid = snap_to_cid.get(snap_key)
            if cid and cid in bundles_by_cid:
                bundles_by_cid[cid].holders_by_snapshot.setdefault(snap_key, []).append(
                    {
                        "wallet": wallet,
                        "outcome_index": int(oi),
                        "amount": float(amount),
                    }
                )

    # 4) All trader stats (load entire table — ~4K rows, small)
    stats_rows = session.execute(
        text("SELECT wallet, pnl, vol, rank, verified_badge FROM polymarket_trader_stats")
    ).fetchall()

    all_stats: dict[str, dict] = {}
    for wallet, pnl, vol, rank, verified in stats_rows:
        all_stats[wallet] = {
            "pnl": float(pnl) if pnl is not None else None,
            "vol": float(vol) if vol is not None else None,
            "rank": int(rank) if rank is not None else None,
            "verified_badge": bool(verified),
        }

    # Assign trader stats to each bundle
    for bundle in bundles_by_cid.values():
        wallets_in_bundle = set()
        for holder_list in bundle.holders_by_snapshot.values():
            for h in holder_list:
                wallets_in_bundle.add(h["wallet"])
        bundle.trader_stats = {w: all_stats[w] for w in wallets_in_bundle if w in all_stats}

    # Sort by end_date ascending
    result = sorted(bundles_by_cid.values(), key=lambda b: b.end_date)
    return result


def load_btc_klines_5m(start: datetime, end: datetime) -> pd.DataFrame:
    """Load 5m BTC klines between start and end."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, close, volume, taker_buy_volume, taker_sell_volume "
                "FROM raw_klines "
                "WHERE symbol = 'BTCUSDT' AND interval = '5m' "
                "  AND timestamp >= :start AND timestamp <= :end "
                "ORDER BY timestamp ASC"
            ),
            {"start": start, "end": end},
        ).fetchall()
    finally:
        session.close()

    cols = ["timestamp", "close", "volume", "taker_buy_volume", "taker_sell_volume"]
    if not rows:
        return pd.DataFrame(columns=cols)

    return pd.DataFrame(rows, columns=cols)


def load_oi_data(start: datetime, end: datetime) -> pd.DataFrame:
    """Load open interest data between start and end."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, open_interest "
                "FROM raw_open_interest "
                "WHERE symbol = 'BTCUSDT' "
                "  AND timestamp >= :start AND timestamp <= :end "
                "ORDER BY timestamp ASC"
            ),
            {"start": start, "end": end},
        ).fetchall()
    finally:
        session.close()

    if not rows:
        return pd.DataFrame(columns=["timestamp", "open_interest"])

    return pd.DataFrame(rows, columns=["timestamp", "open_interest"])


def load_perp_klines_5m(start: datetime, end: datetime) -> pd.DataFrame:
    """Load 5m BTCUSDT_PERP klines between start and end."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, close, volume "
                "FROM raw_klines "
                "WHERE symbol = 'BTCUSDT_PERP' AND interval = '5m' "
                "  AND timestamp >= :start AND timestamp <= :end "
                "ORDER BY timestamp ASC"
            ),
            {"start": start, "end": end},
        ).fetchall()
    finally:
        session.close()

    if not rows:
        return pd.DataFrame(columns=["timestamp", "close", "volume"])

    return pd.DataFrame(rows, columns=["timestamp", "close", "volume"])


def build_feature_matrix(
    bundles: list[MarketBundle],
    klines: pd.DataFrame,
    perp_klines: pd.DataFrame | None = None,
    oi_data: pd.DataFrame | None = None,
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Build X, y matrices from market bundles.

    FIX (anti-leakage):
    - Uses the FIRST snapshot (T-10m before close = pre-market, before open)
      instead of the last (T-1m = during market).
    - Passes snapshot_time to BTC context features, NOT end_date.
      Using end_date caused btc_return_5m ≈ outcome (direct leakage).
    - PnL features (pnl_weighted_lean, avg_pnl_up/down, pnl_divergence)
      are EXCLUDED: polymarket_trader_stats has no temporal cutoff so
      future PnL leaks into past folds. Drop until historical PnL is available.
    Skips markets with < MIN_HOLDERS in the pre-open snapshot.

    Returns: (X, y, feature_names)
    """
    x_rows: list[list[float]] = []
    y_vec: list[int] = []
    skipped = 0

    # Features excluded due to temporal leakage in trader PnL stats
    pnl_features = {
        "sm5_pnl_weighted_lean",
        "sm5_avg_pnl_up",
        "sm5_avg_pnl_down",
        "sm5_pnl_divergence",
    }
    clean_feature_names = [f for f in FEATURE_NAMES if f not in pnl_features]

    for bundle in bundles:
        if not bundle.snapshots:
            skipped += 1
            continue

        # Use FIRST snapshot (pre-market, T-10m before close)
        pre_snap = bundle.snapshots[0]
        pre_holders = bundle.holders_by_snapshot.get(pre_snap["id"], [])

        if len(pre_holders) < MIN_HOLDERS:
            skipped += 1
            continue

        # Compute all feature groups
        feats: dict[str, float | None] = {}

        feats.update(compute_holder_features(pre_holders, bundle.trader_stats))
        feats.update(
            compute_market_features(
                pre_snap["up_price"],
                pre_snap["down_price"],
                pre_snap["volume"],
            )
        )

        # Evolution features: use only the first 2 snapshots (pre-open window)
        # Using first→last would leak future price movement (price jumps to 0/1 at close)
        evo_snaps = _enrich_snapshots_for_evolution(bundle)
        feats.update(compute_evolution_features(evo_snaps[:2]))

        # FIX: use pre-market snapshot_time, NOT end_date
        feats.update(compute_btc_context_features(klines, pre_snap["snapshot_time"]))
        feats.update(compute_basis_features(klines, perp_klines, pre_snap["snapshot_time"]))
        feats.update(compute_taker_volume_features(klines, pre_snap["snapshot_time"]))
        feats.update(compute_rolling_taker_imbalance(klines, pre_snap["snapshot_time"]))
        feats.update(compute_vwap_deviation(klines, pre_snap["snapshot_time"]))
        feats.update(compute_oi_change_features(oi_data, pre_snap["snapshot_time"]))
        feats.update(compute_interaction_features(feats))
        feats.update(compute_temporal_features_5m(pre_snap["snapshot_time"]))

        # Build row using only clean (non-leaky) features.
        # WARNING: missing features default to 0.0.
        # Only include features in clean_feature_names if they have real historical
        # coverage for the full training period (>80% non-null).
        # Features without sufficient history (e.g. orderbook, deribit, liquidations)
        # must be excluded until 30+ days of real data exist — see postmortem #11.
        row = [feats.get(name, 0.0) or 0.0 for name in clean_feature_names]
        x_rows.append(row)
        y_vec.append(bundle.outcome)

    if skipped:
        print(f"  Skipped {skipped} markets (no snapshots or < {MIN_HOLDERS} holders)")

    if not x_rows:
        return np.empty((0, len(clean_feature_names))), np.empty(0), clean_feature_names

    return np.array(x_rows), np.array(y_vec), clean_feature_names


def _enrich_snapshots_for_evolution(bundle: MarketBundle) -> list[dict]:
    """Add holder_count and up_concentration to each snapshot for evolution."""
    enriched = []
    for snap in bundle.snapshots:
        holders = bundle.holders_by_snapshot.get(snap["id"], [])
        n = len(holders)
        n_up = sum(1 for h in holders if h["outcome_index"] == 0)
        enriched.append(
            {
                "up_price": snap["up_price"],
                "holder_count": float(n),
                "up_concentration": (n_up / n) if n > 0 else 0.5,
            }
        )
    return enriched
