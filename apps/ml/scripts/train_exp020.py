#!/usr/bin/env python3
"""
EXP-020: Extended signal scan + derived features + alternative architectures.

Trains 3 model variants on the extended feature set (9 new derived features):
1. sm5_logreg_clean v7  — LogReg with new derived features
2. sm5_logreg_poly      — LogReg with PolynomialFeatures(degree=2, interaction_only=True)
3. sm5_lgbm_light       — LightGBM with strong regularization (anti-overfit)

Usage: docker compose exec ml-api python scripts/train_exp020.py
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import TimeSeriesSplit

from src.data.db.session import SessionLocal
from src.features.smart_money_5m_loader import (
    build_feature_matrix,
    load_btc_klines_5m,
    load_oi_data,
    load_perp_klines_5m,
    load_resolved_markets_batch,
)
from src.models.gradient_boost import GradientBoostPredictor
from src.models.logreg import LogRegPredictor
from src.models.logreg_poly import LogRegPolyPredictor
from src.models.registry import activate_model, save_model

PREV_BEST_AUC = 0.5286  # EXP-019 sm5_logreg_clean v6


def train_and_evaluate(model, X, y, feature_names, model_label: str) -> float:
    """Walk-forward CV + final model training. Returns CV AUC."""
    tscv = TimeSeriesSplit(n_splits=5, test_size=288)
    aucs = []
    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        m = model.__class__(model_name_override=model.model_name)
        # Pass constructor args for non-default models
        if isinstance(m, GradientBoostPredictor):
            m = GradientBoostPredictor(
                model_name_override=model.model_name,
                n_estimators=50,
                max_depth=3,
                min_child_samples=100,
                learning_rate=0.05,
                subsample=0.8,
                colsample_bytree=0.8,
            )
        elif isinstance(m, LogRegPolyPredictor):
            m = LogRegPolyPredictor(model_name_override=model.model_name)
        m.fit(X[train_idx], y[train_idx], feature_names)
        probs = m.predict_proba(X[test_idx])
        auc = roc_auc_score(y[test_idx], probs)
        aucs.append(auc)
        print(f"  [{model_label}] Fold {fold}: AUC={auc:.4f}")

    mean_auc = float(np.mean(aucs))
    std_auc = float(np.std(aucs))
    print(f"  [{model_label}] CV AUC: {mean_auc:.4f} ± {std_auc:.4f}")
    print(f"  [{model_label}] Delta vs baseline: {mean_auc - PREV_BEST_AUC:+.4f}")
    return mean_auc


def main():
    print("=" * 80)
    print("EXP-020: Extended signal scan + derived features")
    print("=" * 80)

    # --- Load data ---
    print("\nLoading data...")
    bundles = load_resolved_markets_batch()
    print(f"  {len(bundles)} resolved markets")

    start_dt = bundles[0].end_date - timedelta(hours=6)
    end_dt = bundles[-1].end_date + timedelta(hours=1)
    klines = load_btc_klines_5m(start_dt, end_dt)
    perp_klines = load_perp_klines_5m(start_dt, end_dt)
    oi_data = load_oi_data(start_dt, end_dt)
    print(f"  Klines: {len(klines)}, Perp klines: {len(perp_klines)}, OI rows: {len(oi_data)}")

    X, y, feature_names = build_feature_matrix(bundles, klines, perp_klines, oi_data)
    print(f"  Dataset: {X.shape[0]} × {X.shape[1]} features")
    print(f"  Class balance: Up={int(y.sum())}/{len(y)} ({y.mean():.3f})")
    print(f"  Features: {feature_names}")

    # --- New feature correlation with outcome ---
    print("\n--- New feature correlation with outcome ---")
    new_features = [
        "sm5_taker_imbalance_3c",
        "sm5_taker_imbalance_5c",
        "sm5_taker_imbalance_10c",
        "sm5_vwap_deviation",
        "sm5_oi_change_rate_1h",
        "sm5_oi_change_rate_4h",
        "sm5_holder_velocity_x_btc_return_15m",
        "sm5_btc_basis_x_btc_return_15m",
        "sm5_holder_count_x_btc_return_15m",
    ]
    for fname in new_features:
        if fname in feature_names:
            idx = feature_names.index(fname)
            col = X[:, idx]
            valid = ~np.isnan(col) & (col != 0.0)
            if valid.sum() > 10:
                corr = float(np.corrcoef(col[valid], y[valid])[0, 1])
                print(f"  {fname}: corr={corr:+.4f} (n={valid.sum()})")
            else:
                print(f"  {fname}: insufficient data (n={valid.sum()})")
        else:
            print(f"  {fname}: NOT IN FEATURES")

    # --- Model 1: LogReg (sm5_logreg_clean v7) ---
    print("\n" + "=" * 60)
    print("Model 1: sm5_logreg_clean (LogReg + derived features)")
    print("=" * 60)
    logreg = LogRegPredictor(model_name_override="sm5_logreg_clean")
    auc_logreg = train_and_evaluate(logreg, X, y, feature_names, "logreg")

    # --- Model 2: LogReg + PolynomialFeatures (sm5_logreg_poly) ---
    print("\n" + "=" * 60)
    print("Model 2: sm5_logreg_poly (LogReg + PolynomialFeatures)")
    print("=" * 60)
    logreg_poly = LogRegPolyPredictor(model_name_override="sm5_logreg_poly")
    auc_poly = train_and_evaluate(logreg_poly, X, y, feature_names, "logreg_poly")

    # --- Model 3: LightGBM light (sm5_lgbm_light) ---
    print("\n" + "=" * 60)
    print("Model 3: sm5_lgbm_light (LightGBM, strong regularization)")
    print("=" * 60)
    lgbm = GradientBoostPredictor(
        model_name_override="sm5_lgbm_light",
        n_estimators=50,
        max_depth=3,
        min_child_samples=100,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
    )
    auc_lgbm = train_and_evaluate(lgbm, X, y, feature_names, "lgbm_light")

    # --- Summary ---
    print("\n" + "=" * 80)
    print("RESULTS SUMMARY")
    print("=" * 80)
    print(f"  {'Model':<30} {'CV AUC':>10} {'Delta':>10}")
    print(f"  {'-' * 50}")
    print(f"  {'Baseline (EXP-019 v6)':<30} {PREV_BEST_AUC:>10.4f} {'---':>10}")
    print(f"  {'sm5_logreg_clean v7':<30} {auc_logreg:>10.4f} {auc_logreg - PREV_BEST_AUC:>+10.4f}")
    print(f"  {'sm5_logreg_poly':<30} {auc_poly:>10.4f} {auc_poly - PREV_BEST_AUC:>+10.4f}")
    print(f"  {'sm5_lgbm_light':<30} {auc_lgbm:>10.4f} {auc_lgbm - PREV_BEST_AUC:>+10.4f}")

    # --- Save best model ---
    best_auc = max(auc_logreg, auc_poly, auc_lgbm)
    if best_auc > PREV_BEST_AUC:
        print(f"\n  Best AUC ({best_auc:.4f}) > baseline ({PREV_BEST_AUC:.4f})")
    else:
        print(f"\n  No improvement over baseline ({PREV_BEST_AUC:.4f})")

    # Always train and save final models for comparison
    print("\nTraining final models on all data...")

    # Save logreg_clean
    final_logreg = LogRegPredictor(model_name_override="sm5_logreg_clean")
    final_logreg.fit(X, y, feature_names)
    train_auc_lr = roc_auc_score(y, final_logreg.predict_proba(X))
    print(
        f"  sm5_logreg_clean train AUC: {train_auc_lr:.4f} (gap: {train_auc_lr - auc_logreg:+.4f})"
    )

    # Feature importances
    print("\n--- Feature importances (sm5_logreg_clean) ---")
    if hasattr(final_logreg, "_pipeline") and final_logreg._pipeline is not None:
        coefs = final_logreg._pipeline.named_steps["clf"].coef_[0]
        importance = sorted(zip(feature_names, coefs), key=lambda x: abs(x[1]), reverse=True)
        for fname, coef in importance:
            marker = (
                " <<<"
                if fname in [f.replace("sm5_", "") for f in new_features] or fname in new_features
                else ""
            )
            print(f"  {fname:45s} {coef:+.4f}{marker}")

    # Save logreg_poly
    final_poly = LogRegPolyPredictor(model_name_override="sm5_logreg_poly")
    final_poly.fit(X, y, feature_names)
    train_auc_poly = roc_auc_score(y, final_poly.predict_proba(X))
    print(
        f"\n  sm5_logreg_poly train AUC: {train_auc_poly:.4f} (gap: {train_auc_poly - auc_poly:+.4f})"
    )

    # Save lgbm_light
    final_lgbm = GradientBoostPredictor(
        model_name_override="sm5_lgbm_light",
        n_estimators=50,
        max_depth=3,
        min_child_samples=100,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
    )
    final_lgbm.fit(X, y, feature_names)
    train_auc_lgbm = roc_auc_score(y, final_lgbm.predict_proba(X))
    print(
        f"  sm5_lgbm_light train AUC: {train_auc_lgbm:.4f} (gap: {train_auc_lgbm - auc_lgbm:+.4f})"
    )

    # Persist to registry
    db = SessionLocal()
    try:
        for model_obj, cv_auc, label in [
            (final_logreg, auc_logreg, "sm5_logreg_clean"),
            (final_poly, auc_poly, "sm5_logreg_poly"),
            (final_lgbm, auc_lgbm, "sm5_lgbm_light"),
        ]:
            metrics = {
                "cv_auc": cv_auc,
                "anti_leakage": True,
                "snapshot": "pre_open_T-10m",
                "experiment": "EXP-020",
            }
            entry = save_model(db, model_obj, metrics, training_samples=len(X))
            print(f"\n  Saved {label} v{entry.version} ({len(X)} samples, CV AUC={cv_auc:.4f})")

            # Only activate if it beats baseline
            if cv_auc > PREV_BEST_AUC and label == "sm5_logreg_clean":
                activate_model(db, label, entry.version)
                print(f"  Activated {label} v{entry.version} ✅")
    finally:
        db.close()

    print("\n" + "=" * 80)
    print("EXP-020 complete.")
    print("=" * 80)


if __name__ == "__main__":
    main()
