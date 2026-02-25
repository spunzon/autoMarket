#!/usr/bin/env python
"""H-023: Binance Top Trader Long/Short Ratio (EXP-015).

Tests whether the positioning of Binance's largest futures traders
(long/short ratio) predicts BTC hourly direction.

Key insight: This is NON-PRICE-DERIVED data — it reflects what other
market participants are actually doing, not what the price has done.

Data: ~500 hours from 3 Binance Futures public endpoints.
Features (7):
  - ls_global_ratio: global L/S ratio
  - ls_top_account_ratio: top traders by account count
  - ls_top_position_ratio: top traders by position size (most important)
  - ls_top_vs_global: top_position - global (divergence)
  - ls_top_extreme_long: 1 if top_position > P75
  - ls_top_extreme_short: 1 if top_position < P25
  - ls_top_ratio_change_3h: 3h change in top_position ratio

Walk-forward: 240 train / 60 test / step 60 (~4-5 folds)
Configs: A (7 LS only), B (18 base + 7 LS = 25 features)
Models: LightGBM + LogReg

Success: AUC > 0.55 (higher bar for small dataset)
Reject: AUC < 0.52

Usage: docker compose exec ml-api python scripts/train_h023_long_short.py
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

# Base 18 features (same as EXP-005/008)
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


def load_ls_data() -> dict[str, dict[str, float]]:
    """Load long/short ratio data from raw_long_short, keyed by timestamp."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, source, long_ratio, short_ratio, ls_ratio "
                "FROM raw_long_short "
                "WHERE symbol = 'BTCUSDT' "
                "ORDER BY timestamp ASC"
            )
        ).fetchall()
    finally:
        session.close()

    # Organize by timestamp -> source -> values
    ts_data: dict[str, dict] = {}
    for ts, source, long_r, short_r, ls_r in rows:
        ts_key = str(ts)
        if ts_key not in ts_data:
            ts_data[ts_key] = {}
        ts_data[ts_key][source] = {
            "long_ratio": float(long_r),
            "short_ratio": float(short_r),
            "ls_ratio": float(ls_r),
        }

    print(f"Loaded L/S data: {len(ts_data)} unique timestamps")
    return ts_data


def load_features_and_ls() -> tuple[
    np.ndarray, np.ndarray, list[str], np.ndarray, np.ndarray, list[str]
]:
    """Load feature data merged with L/S ratios.

    Returns:
        x_ls: matrix of 7 LS features only
        x_combined: matrix of 18 base + 7 LS = 25 features
        y: target array
        ls_names: names of 7 LS features
        combined_names: names of 25 combined features
    """
    # Load L/S data
    ls_data = load_ls_data()

    # Load features from DB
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
    all_feats = [fd if isinstance(fd, dict) else json.loads(fd) for _, fd, _ in labeled]
    return_1h_vals = [fd.get("return_1h") for fd in all_feats]

    # Check available base features
    available = [f for f in SELECTED_FEATURES if f in all_feats[0]]
    missing_f = [f for f in SELECTED_FEATURES if f not in all_feats[0]]
    if missing_f:
        print(f"WARNING: Missing features (skipped): {missing_f}")

    lag_names = [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    base_names = available + lag_names

    ls_feature_names = [
        "ls_global_ratio",
        "ls_top_account_ratio",
        "ls_top_position_ratio",
        "ls_top_vs_global",
        "ls_top_extreme_long",
        "ls_top_extreme_short",
        "ls_top_ratio_change_3h",
    ]
    combined_names = base_names + ls_feature_names

    # First pass: collect all top_position ratios for percentile computation
    all_top_position = []
    for i in range(N_LAGS, len(labeled)):
        ts_key = str(labeled[i][0])
        if ts_key in ls_data and "top_position" in ls_data[ts_key]:
            all_top_position.append(ls_data[ts_key]["top_position"]["ls_ratio"])

    if not all_top_position:
        print("ERROR: No overlapping timestamps between features and L/S data.")
        sys.exit(1)

    p25 = np.percentile(all_top_position, 25)
    p75 = np.percentile(all_top_position, 75)
    print(
        f"Top position L/S ratio: P25={p25:.4f}, P75={p75:.4f}, "
        f"mean={np.mean(all_top_position):.4f}"
    )

    # Build a lookup for top_position ls_ratio by index for 3h change
    idx_to_top_pos: dict[int, float] = {}
    for i in range(len(labeled)):
        ts_key = str(labeled[i][0])
        if ts_key in ls_data and "top_position" in ls_data[ts_key]:
            idx_to_top_pos[i] = ls_data[ts_key]["top_position"]["ls_ratio"]

    # Second pass: build matrices
    x_ls_rows, x_base_rows, y_vec = [], [], []
    skipped_no_ls = 0
    skipped_nan = 0

    for i in range(N_LAGS, len(labeled)):
        ts_key = str(labeled[i][0])

        # Skip if no L/S data for this timestamp
        if ts_key not in ls_data:
            skipped_no_ls += 1
            continue

        ls_ts = ls_data[ts_key]
        if "global" not in ls_ts or "top_account" not in ls_ts or "top_position" not in ls_ts:
            skipped_no_ls += 1
            continue

        # Build base features
        feat = all_feats[i]
        base_row = []
        valid = True

        for fn in available:
            v = feat.get(fn)
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                valid = False
                break
            base_row.append(float(v))

        if not valid:
            skipped_nan += 1
            continue

        # Add lagged returns
        lag_valid = True
        for k in range(1, N_LAGS + 1):
            v = return_1h_vals[i - k]
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                lag_valid = False
                break
            base_row.append(float(v))

        if not lag_valid:
            skipped_nan += 1
            continue

        # Build LS features
        global_ratio = ls_ts["global"]["ls_ratio"]
        top_account_ratio = ls_ts["top_account"]["ls_ratio"]
        top_position_ratio = ls_ts["top_position"]["ls_ratio"]
        top_vs_global = top_position_ratio - global_ratio
        extreme_long = 1.0 if top_position_ratio > p75 else 0.0
        extreme_short = 1.0 if top_position_ratio < p25 else 0.0

        # 3h change in top_position ratio
        change_3h = 0.0
        if (i - 3) in idx_to_top_pos:
            change_3h = top_position_ratio - idx_to_top_pos[i - 3]

        ls_row = [
            global_ratio,
            top_account_ratio,
            top_position_ratio,
            top_vs_global,
            extreme_long,
            extreme_short,
            change_3h,
        ]

        x_base_rows.append(base_row)
        x_ls_rows.append(ls_row)
        y_vec.append(int(labeled[i][2]))

    print(f"\nSkipped: {skipped_no_ls} (no L/S data), {skipped_nan} (NaN/missing)")

    x_base = np.array(x_base_rows)
    x_ls = np.array(x_ls_rows)
    x_combined = np.hstack([x_base, x_ls])
    y_arr = np.array(y_vec)

    n_up = int(y_arr.sum())
    pct_up = n_up / len(y_arr) * 100

    print(f"Dataset: {len(y_arr)} samples")
    print(f"Target: {n_up} up ({pct_up:.1f}%) / {len(y_arr) - n_up} down")
    print(f"Base features: {len(base_names)}, LS features: {len(ls_feature_names)}")
    print(f"Combined: {len(combined_names)} features\n")

    return x_ls, x_combined, y_arr, ls_feature_names, combined_names, base_names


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
    test_window: int = 60,
    step: int = 60,
    min_train: int = 240,
) -> dict:
    """Walk-forward validation adapted for small dataset."""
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
            f"  Fold {f['fold']:>2}: train={f['train']}, test={f['test']}, "
            f"acc={f['acc']:.3f}, auc={f['auc']:.3f}, brier={f['brier']:.4f}"
        )
    a = result["agg"]
    print(
        f"  AGG: acc={a['acc']:.3f}, auc={a['auc']:.3f}, "
        f"brier={a['brier']:.4f}, logloss={a['logloss']:.4f} "
        f"({result['n_folds']} folds)"
    )


def print_ls_statistics(x_ls: np.ndarray, ls_names: list[str]) -> None:
    """Print statistics of LS features."""
    print("\n" + "=" * 70)
    print("LONG/SHORT RATIO FEATURE STATISTICS")
    print("=" * 70)
    print(f"{'Feature':<25} {'Mean':>8} {'Std':>8} {'Min':>8} {'Max':>8} {'P25':>8} {'P75':>8}")
    print("-" * 74)

    for j, name in enumerate(ls_names):
        col = x_ls[:, j]
        print(
            f"{name:<25} {col.mean():>8.4f} {col.std():>8.4f} "
            f"{col.min():>8.4f} {col.max():>8.4f} "
            f"{np.percentile(col, 25):>8.4f} {np.percentile(col, 75):>8.4f}"
        )


def main() -> None:
    print("=" * 70)
    print("H-023 / EXP-015: Binance Top Trader Long/Short Ratio")
    print("=" * 70)
    print("\nThis experiment tests whether the positioning of Binance's")
    print("largest futures traders predicts BTC hourly direction.")
    print("Dataset: ~500h (~21 days), walk-forward 240/60/60 (~4-5 folds)")
    print("NOTE: Small dataset → results are INDICATIVE, not conclusive.\n")

    # ---- Load data ----
    x_ls, x_combined, y_arr, ls_names, combined_names, base_names = load_features_and_ls()

    # ---- LS Feature statistics ----
    print_ls_statistics(x_ls, ls_names)

    # ---- Correlation: LS features vs target ----
    print(f"\n{'Feature':<25} {'Corr w/ target':>15}")
    print("-" * 42)
    for j, name in enumerate(ls_names):
        corr = np.corrcoef(x_ls[:, j], y_arr)[0, 1]
        marker = " **" if abs(corr) > 0.05 else ""
        print(f"{name:<25} {corr:>+15.4f}{marker}")

    # ---- Experiment configs ----
    models = ["logreg", "lightgbm"]
    configs = {
        "A_ls_only": (x_ls, ls_names),
        "B_combined": (x_combined, combined_names),
    }

    results: dict[str, dict[str, dict]] = {}

    for config_name, (x_mat, feat_names) in configs.items():
        results[config_name] = {}
        print(f"\n\n{'#' * 60}")
        print(f"# CONFIG {config_name}: {len(feat_names)} features")
        print("# walk-forward: 240 train / 60 test / step 60")
        print(f"{'#' * 60}")

        for m in models:
            r = walk_forward(x_mat, y_arr, m, train_window=240, test_window=60, step=60)
            results[config_name][m] = r
            print_results(f"{m.upper()} - {config_name}", r)

    # ---- Feature importance ----
    print(f"\n\n{'=' * 70}")
    print("FEATURE IMPORTANCE (LightGBM, full data)")
    print(f"{'=' * 70}")

    for config_name, (x_mat, feat_names) in configs.items():
        imp = get_feature_importance(x_mat, y_arr, feat_names)
        sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)
        print(f"\n  --- {config_name} ({len(feat_names)} features) ---")
        for name, val in sorted_imp:
            is_ls = name in ls_names
            marker = " [LS]" if is_ls else ""
            print(f"  {name:<25} {val:>7.1%}{marker}")

    # ---- Summary ----
    print(f"\n\n{'=' * 70}")
    print("SUMMARY: H-023 / EXP-015")
    print(f"{'=' * 70}")
    print(
        f"\n{'Config':<15} {'Model':>10} {'Acc':>7} {'AUC':>7} "
        f"{'Brier':>7} {'LogLoss':>8} {'Folds':>6}"
    )
    print("-" * 62)

    for config_name in configs:
        for m in models:
            a = results[config_name][m].get("agg")
            if a:
                print(
                    f"{config_name:<15} {m:>10} {a['acc']:>7.3f} {a['auc']:>7.3f} "
                    f"{a['brier']:>7.4f} {a['logloss']:>8.4f} "
                    f"{results[config_name][m]['n_folds']:>6}"
                )

    print(f"\n{'EXP-008 ref':<15} {'lightgbm':>10} {'0.507':>7} {'0.513':>7}")
    print(f"{'Baseline':<15} {'(random)':>10} {'0.500':>7} {'0.500':>7}")

    # ---- Per-fold stability ----
    print("\n\nPer-fold AUC stability:")
    for config_name in configs:
        for m in models:
            folds = results[config_name][m].get("folds", [])
            if folds:
                aucs = [f["auc"] for f in folds]
                print(
                    f"  {config_name:<15} {m:>10}: "
                    f"mean={np.mean(aucs):.3f}, std={np.std(aucs):.3f}, "
                    f"min={np.min(aucs):.3f}, max={np.max(aucs):.3f}"
                )

    # ---- Verdict ----
    best_auc = 0.0
    best_config = ""
    best_model = ""
    for config_name in configs:
        for m in models:
            a = results[config_name][m].get("agg")
            if a and a["auc"] > best_auc:
                best_auc = a["auc"]
                best_config = config_name
                best_model = m

    print(f"\n\nBest AUC: {best_auc:.3f} ({best_config} + {best_model})")
    print("Success threshold: AUC > 0.55")
    print("Reject threshold: AUC < 0.52")

    if best_auc > 0.55:
        print("\n=> SUCCESS: Long/Short ratio shows promising signal!")
        print("   Recommend: continue capturing data, re-evaluate in 30-60 days")
    elif best_auc > 0.52:
        print("\n=> INCONCLUSIVE: Weak signal detected but below threshold")
        print("   Recommend: continue capturing data for more robust evaluation")
    else:
        print("\n=> REFUTED: No predictive signal from Long/Short ratio")
        print("   The positioning data does not predict BTC 1h direction")

    print("\n** IMPORTANT: Only ~4-5 folds with ~500 samples. **")
    print("** These results are INDICATIVE, not conclusive.  **")
    print("** Need 30-60 more days of data for robust validation. **")

    print("\nDone.")


if __name__ == "__main__":
    main()
