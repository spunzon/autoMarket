"""Train and activate the smart money 5m LightGBM model.

Usage:
    docker compose exec ml-api python scripts/train_and_activate_5m.py

Loads all resolved 5m markets, trains a LightGBM classifier on full data,
saves it to the model registry, and activates it for paper trading.
"""

from __future__ import annotations

import sys
from datetime import timedelta

import numpy as np
from sklearn.metrics import brier_score_loss, roc_auc_score

from src.data.db.session import SessionLocal
from src.features.smart_money_5m_loader import (
    build_feature_matrix,
    load_btc_klines_5m,
    load_resolved_markets_batch,
)
from src.models.gradient_boost import GradientBoostPredictor
from src.models.registry import activate_model, save_model

MODEL_NAME = "sm5_lightgbm"
MIN_SAMPLES = 50


def main() -> None:
    print("=" * 60)
    print("Smart Money 5m — Train & Activate")
    print("=" * 60)

    # 1) Load data
    print("\n[1/5] Loading resolved 5m markets...")
    bundles = load_resolved_markets_batch()
    print(f"  Found {len(bundles)} resolved markets")

    if len(bundles) < MIN_SAMPLES:
        print(f"  ERROR: Need at least {MIN_SAMPLES} markets, got {len(bundles)}. Aborting.")
        sys.exit(1)

    # 2) Load klines
    print("\n[2/5] Loading BTC 5m klines...")
    start = bundles[0].end_date - timedelta(hours=2)
    end = bundles[-1].end_date
    klines = load_btc_klines_5m(start, end)
    print(f"  Loaded {len(klines)} kline rows")

    # 3) Build feature matrix
    print("\n[3/5] Building feature matrix...")
    X, y, feature_names = build_feature_matrix(bundles, klines)
    print(f"  X shape: {X.shape}, y shape: {y.shape}")
    print(f"  Class balance: Up={int(y.sum())}, Down={len(y) - int(y.sum())}")

    if len(X) < MIN_SAMPLES:
        print(f"  ERROR: Only {len(X)} usable samples (need {MIN_SAMPLES}). Aborting.")
        sys.exit(1)

    # 4) Train on full data
    print("\n[4/5] Training LightGBM...")
    model = GradientBoostPredictor(model_name_override=MODEL_NAME)
    model.fit(X, y, feature_names=feature_names)

    # Compute train metrics (in-sample — for sanity check only)
    proba = model.predict_proba(X)
    train_brier = brier_score_loss(y, proba)
    try:
        train_auc = roc_auc_score(y, proba)
    except ValueError:
        train_auc = None

    train_acc = float(np.mean((proba > 0.5).astype(int) == y))

    print(f"  Train Brier:    {train_brier:.4f}")
    print(f"  Train AUC:      {train_auc:.4f}" if train_auc else "  Train AUC:      N/A")
    print(f"  Train Accuracy: {train_acc:.4f}")

    # Feature importance
    fi = model.get_feature_importance()
    if fi:
        top5 = sorted(fi.items(), key=lambda x: x[1], reverse=True)[:5]
        print("\n  Top 5 features:")
        for name, imp in top5:
            print(f"    {name}: {imp:.4f}")

    # 5) Save and activate
    print("\n[5/5] Saving to registry and activating...")
    metrics = {
        "train_brier_score": train_brier,
        "train_auc": train_auc,
        "train_accuracy": train_acc,
        "n_features": len(feature_names),
        "feature_names": feature_names,
    }

    db = SessionLocal()
    try:
        entry = save_model(db, model, metrics, training_samples=len(X))
        activate_model(db, MODEL_NAME, entry.version)
        print(f"  Saved as {MODEL_NAME} v{entry.version}")
        print(f"  Artifact: {entry.artifact_path}")
        print("  Active: True")
    finally:
        db.close()

    print("\n" + "=" * 60)
    print("Done! Paper trading tick will use this model.")
    print("=" * 60)


if __name__ == "__main__":
    main()
