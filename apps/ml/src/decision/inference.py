"""Real-time feature computation for a single 5m market."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.features.smart_money_5m import (
    FEATURE_NAMES,
    compute_basis_features,
    compute_btc_context_features,
    compute_evolution_features,
    compute_holder_features,
    compute_market_features,
    compute_temporal_features_5m,
)

logger = logging.getLogger(__name__)

SERIES_ID_5M = "10684"
MIN_HOLDERS = 2

# Features excluded due to temporal leakage in trader PnL stats
# (polymarket_trader_stats has no temporal cutoff — future PnL leaks)
PNL_FEATURES = {
    "sm5_pnl_weighted_lean",
    "sm5_avg_pnl_up",
    "sm5_avg_pnl_down",
    "sm5_pnl_divergence",
}
CLEAN_FEATURES = [f for f in FEATURE_NAMES if f not in PNL_FEATURES]


def compute_features_for_market(
    condition_id: str,
    end_date: datetime,
    session: Session,
) -> dict[str, float] | None:
    """Compute clean features for a single active market.

    Returns dict of feature_name -> value (CLEAN_FEATURES only), or None if
    insufficient data.

    Anti-leakage:
    - Uses latest snapshot_time (NOT end_date) as time reference for BTC features
    - Evolution features limited to first 2 snapshots (pre-open window)
    - PnL features excluded (no temporal cutoff in trader stats)
    """
    # 1) All snapshots for this condition_id
    snapshots = session.execute(
        text(
            "SELECT id, snapshot_time, up_price, down_price, volume "
            "FROM polymarket_market_snapshots "
            "WHERE condition_id = :cid AND series_id = :sid "
            "ORDER BY snapshot_time ASC"
        ),
        {"cid": condition_id, "sid": SERIES_ID_5M},
    ).fetchall()

    if not snapshots:
        logger.debug("No snapshots for %s", condition_id)
        return None

    # 2) Holders for the last snapshot
    last_snap_id = str(snapshots[-1][0])
    last_snap_time = snapshots[-1][1]
    last_up_price = float(snapshots[-1][2]) if snapshots[-1][2] else 0.5
    last_down_price = float(snapshots[-1][3]) if snapshots[-1][3] else 0.5
    last_volume = float(snapshots[-1][4]) if snapshots[-1][4] else 0.0

    holders_rows = session.execute(
        text(
            "SELECT wallet, outcome_index, amount "
            "FROM polymarket_holder_snapshots "
            "WHERE snapshot_id = :sid"
        ),
        {"sid": last_snap_id},
    ).fetchall()

    holders = [
        {"wallet": r[0], "outcome_index": int(r[1]), "amount": float(r[2])} for r in holders_rows
    ]

    if len(holders) < MIN_HOLDERS:
        logger.debug("Only %d holders for %s (need %d)", len(holders), condition_id, MIN_HOLDERS)
        return None

    # 3) Trader stats for holder wallets
    wallets = [h["wallet"] for h in holders]
    stats_rows = session.execute(
        text(
            "SELECT wallet, pnl, vol, rank, verified_badge "
            "FROM polymarket_trader_stats "
            "WHERE wallet = ANY(:wallets)"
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

    # 4) BTC 5m klines — use snapshot_time as upper bound (NOT end_date)
    kline_start = last_snap_time - timedelta(hours=2)
    kline_rows = session.execute(
        text(
            "SELECT timestamp, close, volume "
            "FROM raw_klines "
            "WHERE symbol = 'BTCUSDT' AND interval = '5m' "
            "  AND timestamp >= :start AND timestamp <= :end "
            "ORDER BY timestamp ASC"
        ),
        {"start": kline_start, "end": last_snap_time},
    ).fetchall()

    klines_df = (
        pd.DataFrame(kline_rows, columns=["timestamp", "close", "volume"])
        if kline_rows
        else pd.DataFrame(columns=["timestamp", "close", "volume"])
    )

    # 4b) Perp klines for basis features
    perp_rows = session.execute(
        text(
            "SELECT timestamp, close, volume "
            "FROM raw_klines "
            "WHERE symbol = 'BTCUSDT_PERP' AND interval = '5m' "
            "  AND timestamp >= :start AND timestamp <= :end "
            "ORDER BY timestamp ASC"
        ),
        {"start": kline_start, "end": last_snap_time},
    ).fetchall()

    perp_klines_df = (
        pd.DataFrame(perp_rows, columns=["timestamp", "close", "volume"])
        if perp_rows
        else pd.DataFrame(columns=["timestamp", "close", "volume"])
    )

    # 5) Compute all feature groups
    feats: dict[str, float | None] = {}
    feats.update(compute_holder_features(holders, trader_stats))
    feats.update(compute_market_features(last_up_price, last_down_price, last_volume))

    # Evolution features: only first 2 snapshots (pre-open window)
    # Using first→last would leak future price movement (price jumps to 0/1 at close)
    evo_snaps = _enrich_snapshots(list(snapshots), session)
    feats.update(compute_evolution_features(evo_snaps[:2]))

    # BTC context: use snapshot_time (NOT end_date) to avoid future data leakage
    feats.update(compute_btc_context_features(klines_df, last_snap_time))
    feats.update(compute_basis_features(klines_df, perp_klines_df, last_snap_time))
    feats.update(compute_temporal_features_5m(last_snap_time))

    # 6) Replace None → 0.0, return only clean (non-leaky) features
    return {name: feats.get(name) or 0.0 for name in CLEAN_FEATURES}


def _enrich_snapshots(snapshots: list, session: Session) -> list[dict]:
    """Add holder_count and up_concentration to snapshots for evolution."""
    enriched = []
    for snap in snapshots:
        snap_id = str(snap[0])
        up_price = float(snap[2]) if snap[2] else 0.5

        holder_rows = session.execute(
            text("SELECT outcome_index FROM polymarket_holder_snapshots WHERE snapshot_id = :sid"),
            {"sid": snap_id},
        ).fetchall()

        n = len(holder_rows)
        n_up = sum(1 for r in holder_rows if int(r[0]) == 0)
        enriched.append(
            {
                "up_price": up_price,
                "holder_count": float(n),
                "up_concentration": (n_up / n) if n > 0 else 0.5,
            }
        )
    return enriched
