#!/usr/bin/env python
"""H-009: Feature Selection + Short Training Window experiment.

Part A (EXP-005): Top 12 pipeline features + 6 lagged hourly returns.
Part B (EXP-006): Same features, train_window=240h vs 720h.

Usage: python scripts/train_h009_feature_selection.py  (inside ml-api container)
"""

from __future__ import annotations

import json
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics

# Top 10 from EXP-001 + distance_to_high_24h + regime_transition_prob (EXP-002)
SELECTED_FEATURES = [
    "buy_sell_divergence",
    "trades_per_minute",
    "volume_ratio_4h",
    "distance_to_low_24h",
    "volatility_1h",
    "return_1h",
    "return_12h",
    "volume_ratio_1h",
    "return_4h",
    "buy_sell_ratio",
    "distance_to_high_24h",
    "regime_transition_prob",
]
N_LAGS = 6  # lagged hourly returns from EXP-004


def load_data() -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load selected features + lagged returns from DB."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text("SELECT timestamp, feature_data, target FROM features ORDER BY timestamp ASC")
        ).fetchall()
    finally:
        session.close()

    if not rows:
        print("ERROR: No feature rows found.")
        sys.exit(1)

    labeled = [(r[0], r[1], r[2]) for r in rows if r[2] is not None]
    print(f"Loaded {len(labeled)} labeled rows (of {len(rows)} total)")

    all_feats = [fd if isinstance(fd, dict) else json.loads(fd) for _, fd, _ in labeled]

    # Check which selected features are available
    available = [f for f in SELECTED_FEATURES if f in all_feats[0]]
    missing_f = [f for f in SELECTED_FEATURES if f not in all_feats[0]]
    if missing_f:
        print(f"WARNING: Missing features (skipped): {missing_f}")

    # Extract return_1h for computing lags
    return_1h_vals = [fd.get("return_1h") for fd in all_feats]

    # Build feature matrix: selected features + lagged returns
    lag_names = [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    feature_names = available + lag_names

    x_rows, y_vec = [], []
    skipped = 0

    for i in range(N_LAGS, len(labeled)):
        feat = all_feats[i]
        row = []
        valid = True

        for fn in available:
            v = feat.get(fn)
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                valid = False
                break
            row.append(float(v))

        if not valid:
            skipped += 1
            continue

        lag_valid = True
        for k in range(1, N_LAGS + 1):
            v = return_1h_vals[i - k]
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                lag_valid = False
                break
            row.append(float(v))

        if not lag_valid:
            skipped += 1
            continue

        x_rows.append(row)
        y_vec.append(int(labeled[i][2]))

    if skipped:
        print(f"Skipped {skipped} rows (NaN/missing)")

    x_mat = np.array(x_rows)
    y_arr = np.array(y_vec)
    n_up = int(y_arr.sum())
    pct_up = n_up / len(y_arr) * 100

    print(f"Matrix: {x_mat.shape[0]} samples x {x_mat.shape[1]} features")
    print(f"Target: {n_up} up ({pct_up:.1f}%) / {len(y_arr) - n_up} down")
    print(f"Features: {feature_names}\n")

    return x_mat, y_arr, feature_names


def _train_predict(
    model_name: str, x_train: np.ndarray, y_train: np.ndarray, x_test: np.ndarray
) -> np.ndarray:
    """Train model and return P(up) on test set."""
    if model_name == "logreg":
        scaler = StandardScaler()
        x_tr = scaler.fit_transform(x_train)
        x_te = scaler.transform(x_test)
        model = LogisticRegression(max_iter=1000, random_state=42)
        model.fit(x_tr, y_train)
        return model.predict_proba(x_te)[:, 1]

    if model_name == "lightgbm":
        import lightgbm as lgb

        model = lgb.LGBMClassifier(
            n_estimators=200,
            learning_rate=0.05,
            num_leaves=31,
            max_depth=6,
            min_child_samples=20,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            verbose=-1,
        )
        model.fit(x_train, y_train)
        return model.predict_proba(x_test)[:, 1]

    raise ValueError(f"Unknown model: {model_name}")


def walk_forward(
    x_mat: np.ndarray,
    y_arr: np.ndarray,
    model_name: str,
    train_window: int = 720,
    test_window: int = 168,
    step: int = 168,
    min_train: int = 336,
) -> dict:
    """Walk-forward validation. Returns dict with folds + aggregate."""
    n = len(y_arr)
    folds, all_true, all_proba = [], [], []

    fold_idx = 0
    test_start = min_train

    while test_start + test_window <= n:
        tr_start = max(0, test_start - train_window)
        x_tr = x_mat[tr_start:test_start]
        y_tr = y_arr[tr_start:test_start]
        x_te = x_mat[test_start : test_start + test_window]
        y_te = y_arr[test_start : test_start + test_window]

        if len(np.unique(y_tr)) < 2:
            test_start += step
            continue

        y_proba = _train_predict(model_name, x_tr, y_tr, x_te)
        m = compute_all_metrics(y_te, y_proba)
        folds.append(
            {
                "fold": fold_idx,
                "train": len(y_tr),
                "test": len(y_te),
                "acc": m.accuracy,
                "auc": m.roc_auc,
                "brier": m.brier_score,
            }
        )
        all_true.append(y_te)
        all_proba.append(y_proba)
        fold_idx += 1
        test_start += step

    if not folds:
        return {"folds": [], "agg": None, "n_folds": 0}

    agg_m = compute_all_metrics(np.concatenate(all_true), np.concatenate(all_proba))
    return {
        "folds": folds,
        "n_folds": len(folds),
        "agg": {
            "acc": agg_m.accuracy,
            "auc": agg_m.roc_auc,
            "brier": agg_m.brier_score,
            "logloss": agg_m.log_loss,
        },
    }


def get_feature_importance(
    x_mat: np.ndarray,
    y_arr: np.ndarray,
    names: list[str],
) -> dict[str, float]:
    """LightGBM feature importance on full data."""
    import lightgbm as lgb

    model = lgb.LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=20,
        random_state=42,
        verbose=-1,
    )
    model.fit(x_mat, y_arr)
    imps = model.feature_importances_
    total = imps.sum() or 1.0
    return {n: float(v / total) for n, v in zip(names, imps, strict=True)}


def print_results(label: str, result: dict) -> None:
    """Print formatted walk-forward results."""
    print(f"\n  --- {label} ---")
    if not result["folds"]:
        print("  No folds completed.\n")
        return
    for f in result["folds"]:
        print(
            f"  Fold {f['fold']:>2}: train={f['train']}, "
            f"acc={f['acc']:.3f}, auc={f['auc']:.3f}, brier={f['brier']:.4f}"
        )
    a = result["agg"]
    print(
        f"  AGG: acc={a['acc']:.3f}, auc={a['auc']:.3f}, "
        f"brier={a['brier']:.4f}, logloss={a['logloss']:.4f} "
        f"({result['n_folds']} folds)"
    )


def main() -> None:
    x_mat, y_arr, feature_names = load_data()

    models = ["logreg", "lightgbm"]
    results_a: dict[str, dict] = {}
    results_b: dict[str, dict[str, dict]] = {}

    # === PART A: Feature selection, train_window=720 ===
    print("\n" + "#" * 60)
    print("# PART A (EXP-005): Feature Selection - train_window=720")
    print("#" * 60)

    for m in models:
        r = walk_forward(x_mat, y_arr, m, train_window=720)
        results_a[m] = r
        print_results(f"{m.upper()} - 720h window", r)

    # Feature importance
    imp = get_feature_importance(x_mat, y_arr, feature_names)
    sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)
    print(f"\n{'=' * 60}")
    print("  Feature Importance (LightGBM, full data)")
    print(f"{'=' * 60}")
    for name, val in sorted_imp:
        bar = "#" * int(val * 100)
        print(f"  {name:<25} {val:>6.3f}  {bar}")

    # === PART B: Short window comparison ===
    print("\n\n" + "#" * 60)
    print("# PART B (EXP-006): Short Training Window (240h vs 720h)")
    print("#" * 60)

    for tw in [240, 720]:
        results_b[tw] = {}
        for m in models:
            r = walk_forward(x_mat, y_arr, m, train_window=tw)
            results_b[tw][m] = r
            print_results(f"{m.upper()} - {tw}h window", r)

    # === SUMMARY ===
    print("\n\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print("\nPart A - Baseline: EXP-003 acc=0.488, auc=0.500 (68 features)")
    for m in models:
        a = results_a[m].get("agg")
        if a:
            print(f"  {m:>8}: acc={a['acc']:.3f}, auc={a['auc']:.3f}, brier={a['brier']:.4f}")

    print(f"\nPart B - {'Model':<10} {'Window':>6} {'Acc':>7} {'AUC':>7} {'Brier':>7}")
    for tw in [240, 720]:
        for m in models:
            a = results_b[tw][m].get("agg")
            if a:
                print(
                    f"          {m:<10} {tw:>4}h {a['acc']:>7.3f} "
                    f"{a['auc']:>7.3f} {a['brier']:>7.4f}"
                )

    all_results = [*results_a.values()]
    for tw_results in results_b.values():
        all_results.extend(tw_results.values())
    all_aggs = [r.get("agg") for r in all_results if r.get("agg")]
    best_acc = max((a.get("acc", 0) for a in all_aggs), default=0)
    best_auc = max((a.get("auc", 0) for a in all_aggs), default=0)
    print(f"\nBest overall: acc={best_acc:.3f}, auc={best_auc:.3f}")
    if best_auc > 0.55 or best_acc > 0.53:
        print("=> PROMISING: Exceeds threshold.")
    elif best_auc > 0.52 or best_acc > 0.51:
        print("=> MARGINAL: Slight improvement. Feature selection helps.")
    else:
        print("=> NO IMPROVEMENT: Feature selection alone insufficient.")
    print("\nDone.")


if __name__ == "__main__":
    main()
