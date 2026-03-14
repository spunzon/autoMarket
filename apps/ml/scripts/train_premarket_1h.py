#!/usr/bin/env python
"""Train pre-market 1h model from resolved Polymarket hourly markets.

Same approach as premarket_5m but for hourly BTC markets (series 10114):
  - Features: 18 pre-market (holders + market + BTC + temporal)
  - Label: actual Polymarket outcome (1=Up, 0=Down)
  - Pre-open snapshot: taken before end_date - 60min (= before market opens)

Hourly markets have more volume and more holders than 5m markets,
so holder features may carry more predictive signal.

Walk-forward CV (3 splits — small dataset), then train final.

Usage: docker compose exec ml-api python scripts/train_premarket_1h.py
"""

from __future__ import annotations

import sys
from datetime import timedelta

import numpy as np
from sklearn.model_selection import TimeSeriesSplit

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics
from src.features.premarket_5m import PREMARKET_FEATURE_NAMES
from src.features.smart_money_5m import (
    compute_btc_context_features,
    compute_holder_features,
    compute_market_features,
    compute_temporal_features_5m,
)
from src.features.smart_money_5m_loader import load_btc_klines_5m
from src.models.gradient_boost import GradientBoostPredictor
from src.models.registry import activate_model, save_model

MODEL_NAME = "premarket_1h"
SERIES_ID = "10114"
MARKET_DURATION_MIN = 60
N_SPLITS = 3  # fewer splits — only ~61 samples
MIN_HOLDERS = 2


def load_preopen_bundles():
    """Load resolved hourly markets with their pre-open snapshot data."""
    from sqlalchemy import text

    session = SessionLocal()
    try:
        rows = session.execute(
            text("""
            SELECT DISTINCT ON (s.condition_id)
                s.condition_id, s.end_date, s.outcome,
                pre.id as snap_id, pre.up_price, pre.down_price, pre.volume
            FROM polymarket_market_snapshots s
            JOIN polymarket_market_snapshots pre
                ON pre.condition_id = s.condition_id
                AND pre.series_id = :sid
                AND pre.snapshot_time < s.end_date - interval '60 minutes'
            WHERE s.series_id = :sid AND s.outcome IS NOT NULL
            ORDER BY s.condition_id, pre.snapshot_time DESC
        """),
            {"sid": SERIES_ID},
        ).fetchall()

        if not rows:
            return []

        snap_ids = [r[3] for r in rows]
        holder_rows = session.execute(
            text(
                "SELECT snapshot_id, wallet, outcome_index, amount "
                "FROM polymarket_holder_snapshots WHERE snapshot_id = ANY(:sids)"
            ),
            {"sids": snap_ids},
        ).fetchall()

        holders_by_snap: dict[str, list[dict]] = {}
        for sid, wallet, oi, amount in holder_rows:
            holders_by_snap.setdefault(str(sid), []).append(
                {"wallet": wallet, "outcome_index": int(oi), "amount": float(amount)}
            )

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
        for cid, end_date, outcome, snap_id, up_p, down_p, vol in rows:
            snap_key = str(snap_id)
            holders = holders_by_snap.get(snap_key, [])
            wallets_in = {h["wallet"] for h in holders}
            bundles.append(
                {
                    "condition_id": cid,
                    "end_date": end_date,
                    "outcome": int(outcome),
                    "up_price": float(up_p) if up_p else 0.5,
                    "down_price": float(down_p) if down_p else 0.5,
                    "volume": float(vol) if vol else 0.0,
                    "holders": holders,
                    "trader_stats": {w: all_stats[w] for w in wallets_in if w in all_stats},
                }
            )

        bundles.sort(key=lambda b: b["end_date"])
        return bundles
    finally:
        session.close()


def build_premarket_dataset(bundles, klines):
    """Build X, y from resolved hourly markets with pre-open snapshot data."""
    x_rows: list[list[float]] = []
    y_vec: list[int] = []
    skipped = 0

    for b in bundles:
        if len(b["holders"]) < MIN_HOLDERS:
            skipped += 1
            continue

        market_open = b["end_date"] - timedelta(minutes=MARKET_DURATION_MIN)
        feats: dict[str, float | None] = {}

        feats.update(compute_holder_features(b["holders"], b["trader_stats"]))
        feats.update(compute_market_features(b["up_price"], b["down_price"], b["volume"]))

        mask = klines["timestamp"] < market_open
        prior = klines.loc[mask]
        feats.update(
            compute_btc_context_features(prior, market_open)
            if len(prior) >= 2
            else {f"sm5_btc_return_{x}": None for x in ["5m", "15m", "1h"]}
            | {"sm5_btc_volatility_5m": None, "sm5_btc_volume_ratio": None}
        )

        feats.update(compute_temporal_features_5m(market_open))

        if feats.get("sm5_btc_return_5m") is None:
            skipped += 1
            continue

        row = [feats.get(name) or 0.0 for name in PREMARKET_FEATURE_NAMES]
        x_rows.append(row)
        y_vec.append(b["outcome"])

    if skipped:
        print(f"  Skipped {skipped} markets (< {MIN_HOLDERS} holders or no klines)")

    if not x_rows:
        return np.empty((0, len(PREMARKET_FEATURE_NAMES))), np.empty(0)
    return np.array(x_rows), np.array(y_vec)


def walk_forward_cv(X, y):
    """Walk-forward CV with TimeSeriesSplit."""
    tscv = TimeSeriesSplit(n_splits=N_SPLITS)
    all_true, all_proba = [], []

    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        X_tr, X_te = X[train_idx], X[test_idx]
        y_tr, y_te = y[train_idx], y[test_idx]

        if len(np.unique(y_tr)) < 2:
            print(f"  Fold {fold}: skipped (single class)")
            continue

        model = GradientBoostPredictor(model_name_override=MODEL_NAME)
        model.fit(X_tr, y_tr, feature_names=PREMARKET_FEATURE_NAMES)
        y_proba = model.predict_proba(X_te)

        m = compute_all_metrics(y_te, y_proba)
        print(
            f"  Fold {fold}: train={len(y_tr)}, test={len(y_te)}, "
            f"AUC={m.roc_auc:.3f}, Brier={m.brier_score:.4f}"
        )
        all_true.append(y_te)
        all_proba.append(y_proba)

    if not all_true:
        return None
    return compute_all_metrics(np.concatenate(all_true), np.concatenate(all_proba))


def main() -> None:
    print("=" * 60)
    print("Pre-market 1h: Train with holder + BTC features")
    print(f"Features: {len(PREMARKET_FEATURE_NAMES)} (holders + market + BTC + temporal)")
    print(f"Series: {SERIES_ID} (hourly BTC markets)")
    print("=" * 60)

    print("\nLoading resolved hourly markets with pre-open snapshots...")
    bundles = load_preopen_bundles()
    print(f"Loaded {len(bundles)} markets with pre-open data")

    if len(bundles) < 20:
        print(f"\nERROR: Only {len(bundles)} markets — need at least 20.")
        sys.exit(1)

    first_dt = bundles[0]["end_date"]
    last_dt = bundles[-1]["end_date"]
    days = (last_dt - first_dt).total_seconds() / 86400
    print(f"Range: {first_dt:%Y-%m-%d %H:%M} -> {last_dt:%Y-%m-%d %H:%M} ({days:.1f} days)")

    avg_holders = sum(len(b["holders"]) for b in bundles) / len(bundles)
    print(f"Avg holders per market: {avg_holders:.1f}")

    print("\nLoading BTC 5m klines...")
    klines = load_btc_klines_5m(first_dt - timedelta(hours=2), last_dt)
    print(f"Loaded {len(klines)} klines")

    print("\nBuilding dataset...")
    X, y = build_premarket_dataset(bundles, klines)
    print(f"Dataset: {X.shape[0]} x {X.shape[1]}")

    if len(y) < 20:
        print(f"\nERROR: Only {len(y)} samples.")
        sys.exit(1)

    n_up = int(y.sum())
    print(f"Target: {n_up} up ({n_up / len(y) * 100:.1f}%) / {len(y) - n_up} down")

    print(f"\nWalk-forward CV ({N_SPLITS} splits):")
    agg = walk_forward_cv(X, y)
    if agg is None:
        print("ERROR: No valid folds.")
        sys.exit(1)

    print(f"\nAggregate: AUC={agg.roc_auc:.3f}, Brier={agg.brier_score:.4f}")

    print("\nTraining final model...")
    model = GradientBoostPredictor(model_name_override=MODEL_NAME)
    model.fit(X, y, feature_names=PREMARKET_FEATURE_NAMES)

    session = SessionLocal()
    try:
        train_brier = compute_all_metrics(y, model.predict_proba(X)).brier_score
        entry = save_model(
            session,
            model,
            metrics={
                "cv_auc": agg.roc_auc,
                "cv_brier": agg.brier_score,
                "cv_accuracy": agg.accuracy,
                "cv_logloss": agg.log_loss,
                "train_brier_score": train_brier,
                "val_brier_score": agg.brier_score,
                "n_splits": N_SPLITS,
                "features": len(PREMARKET_FEATURE_NAMES),
                "training_data": "resolved_hourly_markets_preopen_snapshots",
                "series_id": SERIES_ID,
            },
            training_samples=len(y),
        )
        activate_model(session, MODEL_NAME, int(entry.version))
        print(f"\nSaved: {MODEL_NAME} v{entry.version} ({len(y)} samples)")
        print(f"  CV AUC={agg.roc_auc:.3f}, Brier={agg.brier_score:.4f}")
    finally:
        session.close()

    imp = model.get_feature_importance()
    if imp:
        print("\nFeature importance:")
        for name, val in sorted(imp.items(), key=lambda kv: kv[1], reverse=True):
            print(f"  {name:<28} {val:>7.1%}")

    print("\nDone.")


if __name__ == "__main__":
    main()
