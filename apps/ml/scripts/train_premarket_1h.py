#!/usr/bin/env python
"""Train pre-market 1h model — EXP-021 to EXP-025.

EXP-021: Retrain with ALL snapshots (4252 vs 398)
EXP-022: + funding rate features
EXP-023: + L/S ratio features
EXP-024: + basis 1h features
EXP-025: + ETH/BTC relative features

Walk-forward CV (5 splits, TimeSeriesSplit), then train final.
Saves best model as active.

Usage: docker compose exec ml-api python scripts/train_premarket_1h.py
"""

from __future__ import annotations

import sys
from datetime import timedelta

import numpy as np
from sklearn.model_selection import TimeSeriesSplit

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics
from src.features.premarket_1h import (
    BASE_FEATURE_NAMES,
    BASIS_1H_FEATURES,
    ETH_BTC_FEATURES,
    FUNDING_FEATURES,
    LS_FEATURES,
)
from src.features.premarket_1h_loader import (
    build_1h_dataset,
    load_1h_klines,
    load_5m_klines,
    load_all_hourly_snapshots,
    load_funding_data,
    load_ls_data,
)
from src.models.gradient_boost import GradientBoostPredictor
from src.models.registry import activate_model, save_model

MODEL_NAME = "premarket_1h"
N_SPLITS = 5


def walk_forward_cv(X, y, feature_names, n_splits=N_SPLITS):
    """Walk-forward CV with TimeSeriesSplit."""
    tscv = TimeSeriesSplit(n_splits=n_splits)
    all_true, all_proba = [], []

    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        X_tr, X_te = X[train_idx], X[test_idx]
        y_tr, y_te = y[train_idx], y[test_idx]

        if len(np.unique(y_tr)) < 2:
            print(f"  Fold {fold}: skipped (single class)")
            continue

        model = GradientBoostPredictor(model_name_override=MODEL_NAME)
        model.fit(X_tr, y_tr, feature_names=feature_names)
        y_proba = model.predict_proba(X_te)

        m = compute_all_metrics(y_te, y_proba)
        print(
            f"  Fold {fold}: train={len(y_tr)}, test={len(y_te)}, "
            f"AUC={m.roc_auc:.4f}, Brier={m.brier_score:.4f}"
        )
        all_true.append(y_te)
        all_proba.append(y_proba)

    if not all_true:
        return None
    return compute_all_metrics(np.concatenate(all_true), np.concatenate(all_proba))


def run_experiment(
    exp_id: str,
    bundles: list[dict],
    klines_5m,
    feature_names: list[str],
    label: str,
    **loader_kwargs,
) -> tuple[float, int]:
    """Run one experiment: build dataset, CV, train final, save."""
    print(f"\n{'=' * 60}")
    print(f"{exp_id}: {label}")
    print(f"Features: {len(feature_names)}")
    print("=" * 60)

    X, y = build_1h_dataset(bundles, klines_5m, feature_names, **loader_kwargs)
    print(f"Dataset: {X.shape[0]} x {X.shape[1]}")

    if len(y) < 20:
        print(f"ERROR: Only {len(y)} samples.")
        return 0.5, 0

    n_up = int(y.sum())
    print(f"Target: {n_up} up ({n_up / len(y) * 100:.1f}%) / {len(y) - n_up} down")

    print(f"\nWalk-forward CV ({N_SPLITS} splits):")
    agg = walk_forward_cv(X, y, feature_names)
    if agg is None:
        print("ERROR: No valid folds.")
        return 0.5, 0

    print(f"\nAggregate: AUC={agg.roc_auc:.4f}, Brier={agg.brier_score:.4f}")

    print("\nTraining final model...")
    model = GradientBoostPredictor(model_name_override=MODEL_NAME)
    model.fit(X, y, feature_names=feature_names)

    session = SessionLocal()
    try:
        train_metrics = compute_all_metrics(y, model.predict_proba(X))
        train_brier = train_metrics.brier_score
        train_auc = train_metrics.roc_auc
        print(
            f"Train AUC={train_auc:.4f}, CV AUC={agg.roc_auc:.4f}, gap={train_auc - agg.roc_auc:.4f}"
        )
        entry = save_model(
            session,
            model,
            metrics={
                "experiment": exp_id,
                "cv_auc": agg.roc_auc,
                "cv_brier": agg.brier_score,
                "cv_accuracy": agg.accuracy,
                "cv_logloss": agg.log_loss,
                "train_brier_score": train_brier,
                "val_brier_score": agg.brier_score,
                "n_splits": N_SPLITS,
                "features": len(feature_names),
                "feature_names": feature_names,
                "label": label,
            },
            training_samples=len(y),
        )
        print(f"Saved: {MODEL_NAME} v{entry.version} ({len(y)} samples)")
    finally:
        session.close()

    # Feature importance
    imp = model.get_feature_importance()
    if imp:
        print("\nTop-10 feature importance:")
        for i, (name, val) in enumerate(sorted(imp.items(), key=lambda kv: kv[1], reverse=True)):
            if i >= 10:
                break
            print(f"  {name:<35} {val:>7.2%}")

    return agg.roc_auc, len(y)


def main() -> None:
    print("Loading ALL hourly snapshots...")
    bundles = load_all_hourly_snapshots()
    print(f"Loaded {len(bundles)} snapshots")

    if len(bundles) < 20:
        print(f"ERROR: Only {len(bundles)} snapshots.")
        sys.exit(1)

    first_time = bundles[0]["snapshot_time"]
    last_time = bundles[-1]["snapshot_time"]
    days = (last_time - first_time).total_seconds() / 86400
    print(f"Range: {first_time:%Y-%m-%d %H:%M} -> {last_time:%Y-%m-%d %H:%M} ({days:.1f}d)")

    n_markets = len({b["condition_id"] for b in bundles})
    print(f"Distinct markets: {n_markets}")

    print("\nLoading BTC 5m klines...")
    klines_5m = load_5m_klines(first_time - timedelta(hours=2), last_time)
    print(f"  {len(klines_5m)} rows")

    print("Loading funding data...")
    funding = load_funding_data(first_time, last_time)
    print(f"  {len(funding)} rows")

    print("Loading L/S data...")
    ls = load_ls_data(first_time, last_time)
    print(f"  {len(ls)} rows")

    print("Loading 1h klines (spot, perp, ETH)...")
    spot_1h = load_1h_klines("BTCUSDT", first_time, last_time)
    perp_1h = load_1h_klines("BTCUSDT_PERP", first_time, last_time)
    eth_1h = load_1h_klines("ETHUSDT", first_time, last_time)
    print(f"  spot={len(spot_1h)}, perp={len(perp_1h)}, eth={len(eth_1h)}")

    results: list[tuple[str, float, int, str]] = []

    # EXP-021: base features, all snapshots
    auc, n = run_experiment(
        "EXP-021", bundles, klines_5m, BASE_FEATURE_NAMES, "all data (base 14 features)"
    )
    results.append(("EXP-021 (v3)", auc, n, "more data"))

    # EXP-022: + funding
    feat_022 = BASE_FEATURE_NAMES + FUNDING_FEATURES
    auc, n = run_experiment(
        "EXP-022",
        bundles,
        klines_5m,
        feat_022,
        "+ funding rate",
        funding_df=funding,
    )
    results.append(("EXP-022 (v4)", auc, n, "+ funding"))

    # EXP-023: + L/S
    feat_023 = feat_022 + LS_FEATURES
    auc, n = run_experiment(
        "EXP-023",
        bundles,
        klines_5m,
        feat_023,
        "+ L/S ratio",
        funding_df=funding,
        ls_df=ls,
    )
    results.append(("EXP-023 (v5)", auc, n, "+ L/S"))

    # EXP-024: + basis 1h
    feat_024 = feat_023 + BASIS_1H_FEATURES
    auc, n = run_experiment(
        "EXP-024",
        bundles,
        klines_5m,
        feat_024,
        "+ basis 1h",
        funding_df=funding,
        ls_df=ls,
        spot_1h=spot_1h,
        perp_1h=perp_1h,
    )
    results.append(("EXP-024 (v6)", auc, n, "+ basis 1h"))

    # EXP-025: + ETH/BTC
    feat_025 = feat_024 + ETH_BTC_FEATURES
    auc, n = run_experiment(
        "EXP-025",
        bundles,
        klines_5m,
        feat_025,
        "+ ETH/BTC spread",
        funding_df=funding,
        ls_df=ls,
        spot_1h=spot_1h,
        perp_1h=perp_1h,
        eth_1h=eth_1h,
    )
    results.append(("EXP-025 (v7)", auc, n, "+ ETH/BTC"))

    # Final comparison table
    print("\n" + "=" * 60)
    print("FINAL COMPARISON")
    print("=" * 60)
    print(f"{'Model':<22} {'AUC':>7} {'n':>6} {'Features added'}")
    print("-" * 60)
    print(f"{'premarket_1h v2 (old)':<22} {'0.516':>7} {'398':>6} base")
    for label, auc_val, n_val, desc in results:
        print(f"{label:<22} {auc_val:>7.4f} {n_val:>6} {desc}")

    # Activate best model
    best = max(results, key=lambda r: r[1])
    best_label, best_auc = best[0], best[1]
    session = SessionLocal()
    try:
        from src.data.db.models import ModelRegistry

        entries = (
            session.query(ModelRegistry)
            .filter(ModelRegistry.model_name == MODEL_NAME)
            .order_by(ModelRegistry.version.desc())
            .limit(5)
            .all()
        )
        actual_versions = {e.config.get("experiment"): e.version for e in entries}
        best_exp = best_label.split(" ")[0]
        best_version = actual_versions.get(best_exp)
        if best_version:
            activate_model(session, MODEL_NAME, int(best_version))
            print(f"\nActivated: {MODEL_NAME} v{best_version} (AUC={best_auc:.4f})")
        else:
            print(f"\nWARNING: Could not find version for {best_label}")
    finally:
        session.close()

    print("\nDone.")


if __name__ == "__main__":
    main()
