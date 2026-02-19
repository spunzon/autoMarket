#!/usr/bin/env python
"""Train LightGBM with walk-forward validation on stored features.

Usage (inside ml-api container):
    python scripts/train_and_evaluate.py
"""

from __future__ import annotations

import json
import sys

import numpy as np
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.walk_forward import walk_forward_validate
from src.models.gradient_boost import GradientBoostPredictor


def load_features_from_db():
    """Load feature rows ordered by timestamp, return X, y, feature_names."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text("SELECT timestamp, feature_data, target FROM features ORDER BY timestamp ASC")
        ).fetchall()
    finally:
        session.close()

    if not rows:
        print("ERROR: No feature rows found in database.")
        sys.exit(1)

    # Filter rows that have a target
    labeled = [(r[0], r[1], r[2]) for r in rows if r[2] is not None]

    if not labeled:
        print(f"ERROR: {len(rows)} feature rows found but none have a target label.")
        sys.exit(1)

    print(f"Loaded {len(labeled)} labeled feature rows (of {len(rows)} total)")

    # Parse feature_data — drop features that are None in >50% of rows
    all_feats = [fd if isinstance(fd, dict) else json.loads(fd) for _, fd, _ in labeled]
    all_keys = sorted(all_feats[0].keys())

    # Find usable features (non-null in >50% of rows)
    feature_names = []
    dropped = []
    for k in all_keys:
        null_count = sum(1 for f in all_feats if f.get(k) is None)
        if null_count / len(all_feats) <= 0.5:
            feature_names.append(k)
        else:
            dropped.append(k)

    if dropped:
        print(f"Dropped {len(dropped)} mostly-null features: {dropped}")

    X = []
    y = []
    skipped = 0
    for i, (ts, fd, target) in enumerate(labeled):
        feat = all_feats[i]
        row = []
        valid = True
        for fn in feature_names:
            v = feat.get(fn)
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                valid = False
                break
            row.append(float(v))
        if valid:
            X.append(row)
            y.append(int(target))
        else:
            skipped += 1

    if skipped:
        print(f"Skipped {skipped} rows with NaN/missing in usable features")

    X = np.array(X)
    y = np.array(y)

    print(f"Feature matrix: {X.shape[0]} samples × {X.shape[1]} features")
    print(f"Target distribution: {np.sum(y==1)} up ({np.mean(y)*100:.1f}%) / {np.sum(y==0)} down ({(1-np.mean(y))*100:.1f}%)")
    print(f"Features: {feature_names}")
    print()

    return X, y, feature_names


def main():
    X, y, feature_names = load_features_from_db()

    if len(X) < 500:
        print(f"WARNING: Only {len(X)} samples. Results will be noisy.\n")

    # Walk-forward validation
    print("=" * 60)
    print("Walk-Forward Validation (LightGBM)")
    print("=" * 60)

    result = walk_forward_validate(
        model_class=GradientBoostPredictor,
        X=X,
        y=y,
        feature_names=feature_names,
        train_window=720,   # ~30 days of hourly data
        test_window=168,    # ~1 week
        step=168,           # non-overlapping test windows
        min_train_size=336, # ~2 weeks minimum
    )

    if not result.folds:
        print("ERROR: No folds completed. Not enough data?")
        sys.exit(1)

    # Per-fold results
    print(f"\nCompleted {result.n_folds} folds:\n")
    print(f"{'Fold':>4} {'Train':>6} {'Test':>5} {'Acc':>7} {'Brier':>7} {'ROC-AUC':>8}")
    print("-" * 45)
    for f in result.folds:
        roc = f.metrics.roc_auc if f.metrics.roc_auc is not None else 0
        print(f"{f.fold_idx:>4} {f.train_size:>6} {f.test_size:>5} {f.metrics.accuracy:>7.3f} {f.metrics.brier_score:>7.4f} {roc:>8.3f}")

    # Aggregate
    agg = result.aggregate_metrics
    if agg:
        print("-" * 45)
        roc = agg.roc_auc if agg.roc_auc is not None else 0
        print(f" AGG {'':>6} {'':>5} {agg.accuracy:>7.3f} {agg.brier_score:>7.4f} {roc:>8.3f}")
        print()
        for attr in ["precision", "recall", "f1"]:
            val = getattr(agg, attr, None)
            if val is not None:
                print(f"{attr.capitalize():>10}: {val:.3f}")
        print(f"  Log Loss: {agg.log_loss:.4f}")

    # Feature importance (train on full data for this)
    print()
    print("=" * 60)
    print("Feature Importance (full-data fit)")
    print("=" * 60)

    full_model = GradientBoostPredictor()
    full_model.fit(X, y, feature_names=feature_names)
    importance = full_model.get_feature_importance()

    if importance:
        sorted_imp = sorted(importance.items(), key=lambda x: x[1], reverse=True)
        print(f"\n{'Feature':<30} {'Importance':>10}")
        print("-" * 42)
        for name, imp in sorted_imp:
            bar = "█" * int(imp / max(importance.values()) * 20) if max(importance.values()) > 0 else ""
            print(f"{name:<30} {imp:>10.1f}  {bar}")

    print("\nDone.")


if __name__ == "__main__":
    main()
