#!/usr/bin/env python3
"""
train_and_save_clean_logreg.py
Entrena y guarda el modelo limpio C_full + LogReg (sin leakage de PnL ni end_date).
Model name: sm5_logreg_clean

Uso: docker compose exec ml-api python scripts/train_and_save_clean_logreg.py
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
    load_perp_klines_5m,
    load_resolved_markets_batch,
)
from src.models.logreg import LogRegPredictor
from src.models.registry import activate_model, save_model

MODEL_NAME = "sm5_logreg_clean"


def main():
    print("Cargando datos...")
    bundles = load_resolved_markets_batch()
    print(f"  {len(bundles)} mercados resueltos")

    start_dt = bundles[0].end_date - timedelta(hours=2)
    end_dt = bundles[-1].end_date + timedelta(hours=1)
    klines = load_btc_klines_5m(start_dt, end_dt)
    perp_klines = load_perp_klines_5m(start_dt, end_dt)
    print(f"  Perp klines: {len(perp_klines)} rows")

    X, y, feature_names = build_feature_matrix(bundles, klines, perp_klines)
    print(f"  Dataset: {len(X)} × {X.shape[1]} features")
    print(f"  Class balance: Up={int(y.sum())}/{len(y)} ({y.mean():.3f})")

    # Step 6: Feature correlation with outcome
    print("\n--- Feature correlation with outcome ---")
    basis_features = ["sm5_btc_basis", "sm5_btc_basis_change_15m", "sm5_btc_funding_premium"]
    for fname in basis_features:
        if fname in feature_names:
            idx = feature_names.index(fname)
            col = X[:, idx]
            valid = ~np.isnan(col) & (col != 0.0)
            if valid.sum() > 10:
                corr = float(np.corrcoef(col[valid], y[valid])[0, 1])
                print(f"  {fname}: corr={corr:.4f} (n={valid.sum()})")
            else:
                print(f"  {fname}: insufficient non-null data (n={valid.sum()})")

    PREV_BEST_AUC = 0.5007
    print(f"\n  Previous best clean AUC (sm5_logreg_clean v2): {PREV_BEST_AUC}")

    # Walk-forward CV
    tscv = TimeSeriesSplit(n_splits=5, test_size=288)
    aucs = []
    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        m = LogRegPredictor(model_name_override=MODEL_NAME)
        m.fit(X[train_idx], y[train_idx], feature_names)
        probs = m.predict_proba(X[test_idx])
        auc = roc_auc_score(y[test_idx], probs)
        aucs.append(auc)
        print(f"  Fold {fold}: AUC={auc:.4f}")

    mean_auc = float(np.mean(aucs))
    print(f"\n  CV AUC medio: {mean_auc:.4f}")
    delta = mean_auc - PREV_BEST_AUC
    print(f"  Delta vs previous: {delta:+.4f}")

    # Modelo final sobre todos los datos
    print("Entrenando modelo final...")
    model = LogRegPredictor(model_name_override=MODEL_NAME)
    model.fit(X, y, feature_names)

    train_probs = model.predict_proba(X)
    train_auc = roc_auc_score(y, train_probs)
    train_brier = float(np.mean((train_probs - y) ** 2))
    print(f"  Train AUC: {train_auc:.4f}  (gap vs CV: {train_auc - mean_auc:+.4f})")
    if train_auc - mean_auc > 0.05:
        print("  ⚠ WARNING: train-CV gap > 0.05 — possible overfitting")

    # Feature importances (LogReg coefficients)
    print("\n--- Feature importances (|coef|) ---")
    if hasattr(model, "_pipeline") and model._pipeline is not None:
        coefs = model._pipeline.named_steps["clf"].coef_[0]
        importance = sorted(zip(feature_names, coefs), key=lambda x: abs(x[1]), reverse=True)
        for fname, coef in importance:
            marker = " <<<" if fname in basis_features else ""
            print(f"  {fname:35s} {coef:+.4f}{marker}")

    db = SessionLocal()
    try:
        metrics = {
            "cv_auc": mean_auc,
            "train_brier_score": train_brier,
            "anti_leakage": True,
            "snapshot": "pre_open_T-10m",
        }
        entry = save_model(db, model, metrics, training_samples=len(X))
        activate_model(db, MODEL_NAME, entry.version)
        print(f"Guardado: {MODEL_NAME} v{entry.version} ({len(X)} samples, CV AUC={mean_auc:.4f})")
        print("Activado ✅")
    finally:
        db.close()


if __name__ == "__main__":
    main()
