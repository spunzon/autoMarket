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

    X, y, feature_names = build_feature_matrix(bundles, klines)
    print(f"  Dataset: {len(X)} × {X.shape[1]} features")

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
    print(f"  CV AUC medio: {mean_auc:.4f}")

    # Modelo final sobre todos los datos
    print("Entrenando modelo final...")
    model = LogRegPredictor(model_name_override=MODEL_NAME)
    model.fit(X, y, feature_names)

    train_probs = model.predict_proba(X)
    train_brier = float(np.mean((train_probs - y) ** 2))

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
