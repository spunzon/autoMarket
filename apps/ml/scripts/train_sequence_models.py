#!/usr/bin/env python
"""Train and evaluate sequence models for H-011 experiment.

Models:
    A) Logistic Regression (baseline linear) — detects linear autocorrelation
    B) LightGBM (tabular) — detects non-linear patterns, no order preservation

Evaluation: Walk-forward validation (720 train / 168 test / 168 step).

Usage (inside ml-api container):
    python scripts/train_sequence_models.py --data-dir data/
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from src.evaluation.metrics import compute_all_metrics

# ---------------------------------------------------------------------------
# Walk-forward validation (standalone, model-agnostic)
# ---------------------------------------------------------------------------


def walk_forward_evaluate(
    X: np.ndarray,
    y: np.ndarray,
    model_name: str,
    train_window: int = 0,
    test_window: int = 0,
    step: int = 0,
    min_train_size: int = 0,
) -> dict:
    """Run walk-forward validation for a given model type.

    Parameters auto-adapt to dataset size if not explicitly set.
    Returns dict with per-fold and aggregate metrics.
    """
    n = len(y)

    # Auto-adapt parameters to dataset size
    if train_window == 0:
        train_window = min(720, n // 3)
    if test_window == 0:
        test_window = min(168, max(48, n // 8))
    if step == 0:
        step = test_window
    if min_train_size == 0:
        min_train_size = min(336, train_window)
    folds = []
    all_y_true = []
    all_y_proba = []

    fold_idx = 0
    test_start = min_train_size

    while test_start + test_window <= n:
        train_start = max(0, test_start - train_window) if train_window > 0 else 0
        train_end = test_start
        test_end = test_start + test_window

        X_train, y_train = X[train_start:train_end], y[train_start:train_end]
        X_test, y_test = X[test_start:test_end], y[test_start:test_end]

        # Need both classes in training data
        if len(np.unique(y_train)) < 2:
            test_start += step
            continue

        # Train and predict based on model type
        y_proba = _train_predict(model_name, X_train, y_train, X_test)

        metrics = compute_all_metrics(y_test, y_proba)
        folds.append(
            {
                "fold": fold_idx,
                "train_size": len(y_train),
                "test_size": len(y_test),
                "accuracy": metrics.accuracy,
                "roc_auc": metrics.roc_auc,
                "brier": metrics.brier_score,
            }
        )
        all_y_true.append(y_test)
        all_y_proba.append(y_proba)

        fold_idx += 1
        test_start += step

    if not folds:
        return {"folds": [], "aggregate": None}

    # Aggregate metrics
    cat_true = np.concatenate(all_y_true)
    cat_proba = np.concatenate(all_y_proba)
    agg = compute_all_metrics(cat_true, cat_proba)

    return {
        "folds": folds,
        "aggregate": {
            "accuracy": agg.accuracy,
            "roc_auc": agg.roc_auc,
            "brier": agg.brier_score,
            "log_loss": agg.log_loss,
        },
        "n_folds": len(folds),
    }


def _train_predict(
    model_name: str, X_train: np.ndarray, y_train: np.ndarray, X_test: np.ndarray
) -> np.ndarray:
    """Train model and return P(up) predictions on test set."""
    if model_name == "logreg":
        scaler = StandardScaler()
        X_tr = scaler.fit_transform(X_train)
        X_te = scaler.transform(X_test)
        model = LogisticRegression(max_iter=1000, random_state=42)
        model.fit(X_tr, y_train)
        return model.predict_proba(X_te)[:, 1]

    elif model_name == "lightgbm":
        import lightgbm as lgb

        model = lgb.LGBMClassifier(
            n_estimators=200,
            learning_rate=0.05,
            num_leaves=31,
            min_child_samples=20,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbose=-1,
        )
        model.fit(X_train, y_train)
        return model.predict_proba(X_test)[:, 1]

    else:
        raise ValueError(f"Unknown model: {model_name}")


# ---------------------------------------------------------------------------
# Feature importance for LightGBM
# ---------------------------------------------------------------------------


def get_lgbm_feature_importance(X: np.ndarray, y: np.ndarray, window: int) -> dict[str, float]:
    """Train LightGBM on full data and return feature importance."""
    import lightgbm as lgb

    feature_names = [f"r_t-{window - i}" for i in range(window)]
    model = lgb.LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=20,
        random_state=42,
        verbose=-1,
    )
    model.fit(X, y)
    importances = model.feature_importances_
    total = importances.sum() or 1.0
    return {name: float(imp / total) for name, imp in zip(feature_names, importances)}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="Train sequence models for H-011")
    parser.add_argument("--data-dir", default="data/", help="Directory with .npz dataset files")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    windows = [6, 12, 24, 48, 72]
    models = ["logreg", "lightgbm"]

    # Collect results for summary table
    all_results: dict[int, dict[str, dict]] = {}
    all_importances: dict[int, dict[str, float]] = {}

    for window in windows:
        npz_path = data_dir / f"sequence_dataset_w{window}.npz"
        if not npz_path.exists():
            print(f"WARNING: {npz_path} not found, skipping window={window}")
            continue

        data = np.load(npz_path)
        X, y = data["X"], data["y"]

        print("=" * 60)
        print(f"Window N={window}: {X.shape[0]} samples × {X.shape[1]} features")
        n_up = int(y.sum())
        print(f"Target: {n_up} up ({n_up / len(y) * 100:.1f}%) / {len(y) - n_up} down")
        print("=" * 60)

        # Calculate adaptive walk-forward parameters for this dataset size
        n = X.shape[0]
        tw = min(720, n // 3)
        tsw = min(168, max(48, n // 8))
        mts = min(336, tw)
        print(
            f"Walk-forward params: train_window={tw}, test_window={tsw}, step={tsw}, min_train={mts}"
        )

        all_results[window] = {}

        for model_name in models:
            print(f"\n--- {model_name.upper()} ---")
            result = walk_forward_evaluate(X, y, model_name)

            if not result["folds"]:
                print("  No folds completed. Not enough data.")
                continue

            # Print per-fold
            for f in result["folds"]:
                print(
                    f"  Fold {f['fold']}: train={f['train_size']}, test={f['test_size']}, "
                    f"acc={f['accuracy']:.3f}, auc={f['roc_auc']:.3f}, brier={f['brier']:.4f}"
                )

            agg = result["aggregate"]
            print(
                f"  AGGREGATE: acc={agg['accuracy']:.3f}, auc={agg['roc_auc']:.3f}, "
                f"brier={agg['brier']:.4f}, logloss={agg['log_loss']:.4f}"
            )

            all_results[window][model_name] = agg

        # Feature importance for LightGBM
        importance = get_lgbm_feature_importance(X, y, window)
        all_importances[window] = importance

        print()

    # -----------------------------------------------------------------------
    # Summary table
    # -----------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("SUMMARY TABLE — H-011 Sequence Returns Experiment")
    print("=" * 70)

    header = f"{'Window':>8}"
    for m in models:
        header += f"  {m + '_acc':>12}  {m + '_auc':>12}  {m + '_brier':>12}"
    print(header)
    print("-" * len(header))

    for window in windows:
        if window not in all_results:
            continue
        row = f"  N={window:>3}"
        for m in models:
            if m in all_results[window]:
                r = all_results[window][m]
                row += f"  {r['accuracy']:>12.3f}  {r['roc_auc']:>12.3f}  {r['brier']:>12.4f}"
            else:
                row += f"  {'N/A':>12}  {'N/A':>12}  {'N/A':>12}"
        print(row)

    # -----------------------------------------------------------------------
    # Feature importance summary (best window for LightGBM)
    # -----------------------------------------------------------------------
    if all_importances:
        print("\n" + "=" * 70)
        print("LIGHTGBM FEATURE IMPORTANCE (top 10 per window)")
        print("=" * 70)

        for window in windows:
            if window not in all_importances:
                continue
            imp = all_importances[window]
            sorted_imp = sorted(imp.items(), key=lambda x: x[1], reverse=True)[:10]
            print(f"\n  Window N={window}:")
            for name, val in sorted_imp:
                bar = "#" * int(val * 100)
                print(f"    {name:<12} {val:>6.3f}  {bar}")

    # -----------------------------------------------------------------------
    # Verdict
    # -----------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("VERDICT")
    print("=" * 70)

    best_acc = 0.0
    best_auc = 0.0
    best_model = ""
    best_window = 0

    for window, model_results in all_results.items():
        for model_name, agg in model_results.items():
            if agg["accuracy"] > best_acc:
                best_acc = agg["accuracy"]
                best_model = model_name
                best_window = window
            if agg["roc_auc"] > best_auc:
                best_auc = agg["roc_auc"]

    print(f"  Best accuracy: {best_acc:.3f} ({best_model}, N={best_window})")
    print(f"  Best AUC:      {best_auc:.3f}")

    if best_acc > 0.52 or best_auc > 0.55:
        print("  => H-011 CONFIRMED: Sequence returns contain predictive signal")
    elif best_acc > 0.51:
        print("  => H-011 INCONCLUSIVE: Marginal signal, needs more data")
    else:
        print("  => H-011 REFUTED: Hourly BTC returns show no autocorrelation signal")

    print()
    print("Note: LSTM model not tested (PyTorch not available in container).")
    print("If LogReg+LightGBM show no signal on flat return vectors,")
    print("LSTM (which adds order awareness) is unlikely to help.")
    print("\nDone.")


if __name__ == "__main__":
    main()
