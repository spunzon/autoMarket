#!/usr/bin/env python
"""H-020: Rolling z-score normalization experiment (EXP-014).

AUDIT FINDING: The pipeline already uses log-returns (np.log(current/past))
in price.py:71. The hypothesis assumed simple returns, but they're already
log-returns. This experiment focuses on the NORMALIZATION part:

Current: StandardScaler (global mean/std) for LogReg, nothing for LightGBM.
H-020:   Rolling z-score (168h window) for ALL continuous features, clipped [-5,+5].

Rolling z-score adapts to the current regime: in high-volatility periods it
normalizes by that volatility, in calm periods by the calm volatility.
This should reduce non-stationarity effects.

Setup: Same 18 features as EXP-008, same walk-forward (240h/168h/168h, 49 folds),
same models (LogReg + LightGBM), 365 days of data.

Baseline: EXP-008 (LightGBM: 50.7% acc, 0.513 AUC — LogReg: 50.6%, 0.511 AUC)

Usage: docker compose exec ml-api python /app/apps/ml/scripts/train_h020_log_returns.py
"""

from __future__ import annotations

import json
import sys

import numpy as np
from scipy import stats as scipy_stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics

# Same 18 features as EXP-005/008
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
N_LAGS = 6
ROLLING_WINDOW = 168  # 7 days for z-score
Z_CLIP = 5.0  # clip z-scores to [-5, +5]


def load_data() -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load selected features + lagged returns from DB (raw, no normalization)."""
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

    available = [f for f in SELECTED_FEATURES if f in all_feats[0]]
    missing_f = [f for f in SELECTED_FEATURES if f not in all_feats[0]]
    if missing_f:
        print(f"WARNING: Missing features (skipped): {missing_f}")

    return_1h_vals = [fd.get("return_1h") for fd in all_feats]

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


def apply_rolling_zscore(
    x_mat: np.ndarray,
    window: int = ROLLING_WINDOW,
    clip: float = Z_CLIP,
) -> np.ndarray:
    """Apply rolling z-score normalization to all features.

    For each feature f at sample t:
        z = (f_t - mean(f_{t-window:t})) / std(f_{t-window:t})

    Uses only PAST data (no look-ahead). First `window` samples use
    expanding window (all available past data).
    Clips to [-clip, +clip] to avoid extreme outliers.
    """
    n_samples, n_features = x_mat.shape
    z_mat = np.zeros_like(x_mat)

    for j in range(n_features):
        col = x_mat[:, j]
        for i in range(n_samples):
            # Use expanding window for early samples, rolling for the rest
            start = max(0, i - window)
            past = col[start : i + 1]  # include current sample in the window

            if len(past) < 2:
                z_mat[i, j] = 0.0
                continue

            mu = past.mean()
            sigma = past.std(ddof=0)

            if sigma < 1e-10:
                z_mat[i, j] = 0.0
            else:
                z_mat[i, j] = (col[i] - mu) / sigma

    # Clip to avoid extreme outliers
    z_mat = np.clip(z_mat, -clip, clip)
    return z_mat


def feature_distribution_stats(
    x_raw: np.ndarray,
    x_zscore: np.ndarray,
    names: list[str],
) -> None:
    """Print distribution comparison: raw vs rolling z-score."""
    print("\n" + "=" * 80)
    print("FEATURE DISTRIBUTION COMPARISON: Raw vs Rolling Z-score")
    print("=" * 80)
    print(
        f"{'Feature':<25} {'Raw mean':>10} {'Raw std':>10} {'Raw skew':>10} "
        f"{'Z mean':>10} {'Z std':>10} {'Z skew':>10}"
    )
    print("-" * 95)

    for j, name in enumerate(names):
        raw_col = x_raw[:, j]
        z_col = x_zscore[:, j]
        print(
            f"{name:<25} "
            f"{raw_col.mean():>10.4f} {raw_col.std():>10.4f} "
            f"{scipy_stats.skew(raw_col):>10.4f} "
            f"{z_col.mean():>10.4f} {z_col.std():>10.4f} "
            f"{scipy_stats.skew(z_col):>10.4f}"
        )


def _train_predict(
    model_name: str,
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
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
    train_window: int = 240,
    test_window: int = 168,
    step: int = 168,
    min_train: int = 336,
) -> dict:
    """Walk-forward validation."""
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
    print("=" * 70)
    print("H-020 / EXP-014: Rolling Z-score Normalization")
    print("=" * 70)

    # ---- Audit note ----
    print("\n[AUDIT] Returns in the pipeline are ALREADY log-returns:")
    print("  price.py:71 → result[name] = float(np.log(current / past))")
    print("  r_lag_1..6 derived from return_1h → also log-returns")
    print("  H-020 hypothesis assumed simple returns — INCORRECT.")
    print("  This experiment tests ROLLING Z-SCORE normalization only.\n")

    x_raw, y_arr, feature_names = load_data()

    # ---- Apply rolling z-score ----
    print(f"Applying rolling z-score (window={ROLLING_WINDOW}h, clip=±{Z_CLIP})...")
    x_zscore = apply_rolling_zscore(x_raw, window=ROLLING_WINDOW, clip=Z_CLIP)
    print("Done.\n")

    # ---- Distribution comparison ----
    feature_distribution_stats(x_raw, x_zscore, feature_names)

    # ---- Experiment configs ----
    models = ["logreg", "lightgbm"]
    configs = {
        "raw_baseline": x_raw,
        "rolling_zscore": x_zscore,
    }

    results: dict[str, dict[str, dict]] = {}

    for config_name, x_mat in configs.items():
        results[config_name] = {}
        print(f"\n\n{'#' * 60}")
        print(f"# CONFIG: {config_name.upper()} (train_window=240h)")
        print(f"{'#' * 60}")

        for m in models:
            r = walk_forward(x_mat, y_arr, m, train_window=240)
            results[config_name][m] = r
            print_results(f"{m.upper()} - {config_name}", r)

    # ---- Feature importance comparison ----
    print(f"\n\n{'=' * 70}")
    print("FEATURE IMPORTANCE COMPARISON (LightGBM, full data)")
    print(f"{'=' * 70}")

    imp_raw = get_feature_importance(x_raw, y_arr, feature_names)
    imp_zscore = get_feature_importance(x_zscore, y_arr, feature_names)

    sorted_raw = sorted(imp_raw.items(), key=lambda kv: kv[1], reverse=True)
    print(f"\n{'Feature':<25} {'Raw imp':>8} {'Z-score imp':>12} {'Delta':>8}")
    print("-" * 55)
    for name, raw_val in sorted_raw:
        z_val = imp_zscore.get(name, 0.0)
        delta = z_val - raw_val
        marker = " *" if abs(delta) > 0.01 else ""
        print(f"{name:<25} {raw_val:>8.3f} {z_val:>12.3f} {delta:>+8.3f}{marker}")

    # ---- Summary ----
    print(f"\n\n{'=' * 70}")
    print("SUMMARY: H-020 / EXP-014")
    print(f"{'=' * 70}")
    print(
        f"\n{'Config':<20} {'Model':>10} {'Acc':>7} {'AUC':>7} "
        f"{'Brier':>7} {'LogLoss':>8} {'Folds':>6}"
    )
    print("-" * 68)

    baseline_exp008 = {"logreg": (0.508, 0.511), "lightgbm": (0.507, 0.513)}

    for config_name in configs:
        for m in models:
            a = results[config_name][m].get("agg")
            if a:
                print(
                    f"{config_name:<20} {m:>10} {a['acc']:>7.3f} {a['auc']:>7.3f} "
                    f"{a['brier']:>7.4f} {a['logloss']:>8.4f} "
                    f"{results[config_name][m]['n_folds']:>6}"
                )

    print(f"\n{'EXP-008 baseline':<20} {'logreg':>10} {0.508:>7.3f} {0.511:>7.3f}")
    print(f"{'EXP-008 baseline':<20} {'lightgbm':>10} {0.507:>7.3f} {0.513:>7.3f}")

    # ---- Delta analysis ----
    print("\n\nDelta vs raw_baseline:")
    for m in models:
        raw_a = results["raw_baseline"][m].get("agg")
        z_a = results["rolling_zscore"][m].get("agg")
        if raw_a and z_a:
            d_acc = z_a["acc"] - raw_a["acc"]
            d_auc = z_a["auc"] - raw_a["auc"]
            d_brier = z_a["brier"] - raw_a["brier"]
            print(f"  {m:>10}: acc {d_acc:>+.3f}, auc {d_auc:>+.3f}, brier {d_brier:>+.4f}")
            if d_auc > 0.005:
                print(f"             -> Rolling z-score IMPROVED AUC by {d_auc:.3f}")
            elif d_auc < -0.005:
                print(f"             -> Rolling z-score WORSENED AUC by {d_auc:.3f}")
            else:
                print("             -> No meaningful change")

    # ---- Per-fold stability analysis ----
    print("\n\nPer-fold stability (AUC std):")
    for config_name in configs:
        for m in models:
            folds = results[config_name][m].get("folds", [])
            if folds:
                aucs = [f["auc"] for f in folds]
                print(
                    f"  {config_name:<20} {m:>10}: "
                    f"mean={np.mean(aucs):.3f}, std={np.std(aucs):.3f}, "
                    f"min={np.min(aucs):.3f}, max={np.max(aucs):.3f}"
                )

    # ---- Final verdict ----
    best_z_auc = max(
        results["rolling_zscore"][m]["agg"]["auc"]
        for m in models
        if results["rolling_zscore"][m].get("agg")
    )
    best_raw_auc = max(
        results["raw_baseline"][m]["agg"]["auc"]
        for m in models
        if results["raw_baseline"][m].get("agg")
    )

    print(f"\n\nBest AUC: raw={best_raw_auc:.3f}, rolling_zscore={best_z_auc:.3f}")
    print(f"Delta: {best_z_auc - best_raw_auc:+.3f}")

    if best_z_auc > 0.53:
        print("\n=> SUCCESS: Rolling z-score exceeds 0.53 AUC threshold!")
    elif best_z_auc > best_raw_auc + 0.005:
        print("\n=> INTERESTING: Rolling z-score improves over raw baseline")
    elif abs(best_z_auc - best_raw_auc) <= 0.005:
        print("\n=> NO CHANGE: Rolling z-score does not improve the model")
    else:
        print("\n=> WORSE: Rolling z-score hurts performance")

    print("\nDone.")


if __name__ == "__main__":
    main()
