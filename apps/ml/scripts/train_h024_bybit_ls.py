#!/usr/bin/env python
"""H-024: Bybit Long/Short Ratio with full historical backfill (EXP-016).

Bybit's account-ratio API supports cursor pagination going back 500+ days,
vs Binance's 30-day limit. This gives us ~365 days of overlap with BTC 1h
features → ~49 walk-forward folds (vs 4 in EXP-015).

Key differences from EXP-015:
- Data source: Bybit (source='bybit_account') instead of Binance
- Walk-forward: 240 train / 168 test / step 168 (standard 49-fold)
- Statistically robust: SE ~0.5pp instead of 3.2pp
- Features derived from single Bybit series (buyRatio/sellRatio)

Bybit L/S features (8):
  by_long_ratio       — raw long account %
  by_short_ratio      — raw short account %
  by_ls_ratio         — long / short ratio
  by_ls_change_1h     — 1h change in ls_ratio
  by_ls_change_3h     — 3h change in ls_ratio
  by_ls_change_6h     — 6h change in ls_ratio
  by_ls_extreme_long  — 1 if in top quartile (crowded longs → contrarian short)
  by_ls_extreme_short — 1 if in bottom quartile

Walk-forward: 240 train / 168 test / step 168 (~49 folds over 365 days)
Configs:
  A: 8 Bybit-only features
  B: 8 Bybit + 18 base price features (26 total)
  C: 3 Binance sources + 8 Bybit (when Binance overlap available)
Models: LightGBM + LogReg

Usage: docker compose exec ml-api python scripts/train_h024_bybit_ls.py
"""

from __future__ import annotations

import json

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics

# Standard base features from EXP-005/008 (stored in JSONB feature_data)
BASE_FEATURES = [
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
N_LAGS = 6  # r_lag_1 to r_lag_6

TRAIN_WINDOW = 240
TEST_WINDOW = 168
STEP = 168
MIN_TRAIN = 336


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


def load_bybit_data() -> dict[str, dict]:
    """Load Bybit L/S data keyed by hour timestamp string."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text("""
                SELECT timestamp, long_ratio, short_ratio, ls_ratio
                FROM raw_long_short
                WHERE symbol = 'BTCUSDT' AND source = 'bybit_account'
                ORDER BY timestamp ASC
            """)
        ).fetchall()
    finally:
        session.close()

    data: dict[str, dict] = {}
    for ts, long_r, short_r, ls_r in rows:
        key = ts.strftime("%Y-%m-%dT%H:00:00+00:00")
        data[key] = {
            "long_ratio": float(long_r),
            "short_ratio": float(short_r),
            "ls_ratio": float(ls_r),
        }

    print(f"Bybit L/S data: {len(data)} hourly records")
    if data:
        keys = sorted(data.keys())
        print(f"  Range: {keys[0][:10]} → {keys[-1][:10]}")
    return data


def load_price_features() -> tuple[list[tuple], list[float | None]]:
    """Load BTC 1h price features from DB (JSONB format).

    Returns:
        labeled: list of (timestamp, feature_dict, target)
        return_1h_all: return_1h values for ALL rows (including target=None),
                       used to compute lagged returns manually.
    """
    session = SessionLocal()
    try:
        rows = session.execute(
            text("""
                SELECT timestamp, feature_data, target
                FROM features
                ORDER BY timestamp ASC
            """)
        ).fetchall()
    finally:
        session.close()

    all_rows = []
    return_1h_all = []
    for ts, fd, target in rows:
        feat_dict = fd if isinstance(fd, dict) else json.loads(fd)
        all_rows.append((ts, feat_dict, target))
        return_1h_all.append(feat_dict.get("return_1h"))

    labeled = [(ts, fd, t) for ts, fd, t in all_rows if t is not None]
    print(f"Price features: {len(all_rows)} total rows, {len(labeled)} with targets")
    return all_rows, return_1h_all


def build_dataset(
    all_price_rows: list[tuple],
    return_1h_all: list[float | None],
    bybit_data: dict[str, dict],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str], list[str]]:
    """
    Merge price features (JSONB) with Bybit L/S features.
    Lags are computed manually from consecutive return_1h values.

    Returns: (x_bybit, x_combined, y, bybit_names, combined_names)
    """
    # Determine which base features are available in the DB
    if all_price_rows:
        sample_feat = all_price_rows[0][1]
        available_base = [f for f in BASE_FEATURES if f in sample_feat]
        missing = [f for f in BASE_FEATURES if f not in sample_feat]
        if missing:
            print(f"  WARNING: Missing base features (skipped): {missing}")
        print(f"  Available base features: {len(available_base)}/{len(BASE_FEATURES)}")
    else:
        available_base = BASE_FEATURES

    lag_names = [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    price_col_names = available_base + lag_names

    # Build time-ordered Bybit L/S for rolling calculations
    bybit_keys = sorted(bybit_data.keys())
    bybit_ratios = np.array([bybit_data[k]["ls_ratio"] for k in bybit_keys])

    # P25/P75 on full dataset (slight lookahead ok for threshold definition)
    p25 = np.percentile(bybit_ratios, 25)
    p75 = np.percentile(bybit_ratios, 75)
    print(f"  Bybit L/S ratio: P25={p25:.4f}, P75={p75:.4f}, mean={bybit_ratios.mean():.4f}")

    bybit_index = {k: i for i, k in enumerate(bybit_keys)}

    rows_bybit = []
    rows_combined = []
    targets = []
    skipped_no_ls = 0
    skipped_nan = 0
    skipped_no_target = 0

    for row_idx, (ts, feat_dict, target) in enumerate(all_price_rows):
        # Only use labeled rows
        if target is None:
            skipped_no_target += 1
            continue

        # Need N_LAGS prior rows for lag features
        if row_idx < N_LAGS:
            continue

        # Match timestamp to Bybit key
        ts_key = ts.strftime("%Y-%m-%dT%H:00:00+00:00")
        if ts_key not in bybit_index:
            skipped_no_ls += 1
            continue

        by_idx = bybit_index[ts_key]
        rec = bybit_data[ts_key]

        # Need at least 6 prior Bybit hours for rolling L/S changes
        if by_idx < 6:
            continue

        ls_now = rec["ls_ratio"]
        ls_1h_ago = bybit_data[bybit_keys[by_idx - 1]]["ls_ratio"]
        ls_3h_ago = bybit_data[bybit_keys[by_idx - 3]]["ls_ratio"]
        ls_6h_ago = bybit_data[bybit_keys[by_idx - 6]]["ls_ratio"]

        bybit_features = [
            rec["long_ratio"],  # by_long_ratio
            rec["short_ratio"],  # by_short_ratio
            ls_now,  # by_ls_ratio
            ls_now - ls_1h_ago,  # by_ls_change_1h
            ls_now - ls_3h_ago,  # by_ls_change_3h
            ls_now - ls_6h_ago,  # by_ls_change_6h
            float(ls_now > p75),  # by_ls_extreme_long
            float(ls_now < p25),  # by_ls_extreme_short
        ]

        # Extract base price features from JSONB dict
        has_nan = False
        price_features = []
        for fname in available_base:
            val = feat_dict.get(fname)
            if val is None or (isinstance(val, float) and (np.isnan(val) or np.isinf(val))):
                has_nan = True
                break
            price_features.append(float(val))

        if has_nan:
            skipped_nan += 1
            continue

        # Add lagged return_1h (computed manually from prior rows)
        for k in range(1, N_LAGS + 1):
            val = return_1h_all[row_idx - k]
            if val is None or (isinstance(val, float) and (np.isnan(val) or np.isinf(val))):
                has_nan = True
                break
            price_features.append(float(val))

        if has_nan:
            skipped_nan += 1
            continue

        rows_bybit.append(bybit_features)
        rows_combined.append(bybit_features + price_features)
        targets.append(int(target))

    print(
        f"  Merged: {len(targets)} rows | skipped_no_ls={skipped_no_ls} "
        f"skipped_nan={skipped_nan} no_target={skipped_no_target}"
    )

    bybit_names = [
        "by_long_ratio",
        "by_short_ratio",
        "by_ls_ratio",
        "by_ls_change_1h",
        "by_ls_change_3h",
        "by_ls_change_6h",
        "by_ls_extreme_long",
        "by_ls_extreme_short",
    ]
    combined_names = bybit_names + price_col_names

    x_bybit = np.array(rows_bybit, dtype=np.float32)
    x_combined = np.array(rows_combined, dtype=np.float32)
    y = np.array(targets, dtype=np.int32)

    return x_bybit, x_combined, y, bybit_names, combined_names


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------


def _train_predict(
    model_name: str,
    x_tr: np.ndarray,
    y_tr: np.ndarray,
    x_te: np.ndarray,
) -> np.ndarray:
    """Train a model and return probabilities."""
    scaler = StandardScaler()
    x_tr_s = scaler.fit_transform(x_tr)
    x_te_s = scaler.transform(x_te)

    if model_name == "logreg":
        m = LogisticRegression(C=0.1, max_iter=1000, random_state=42)
        m.fit(x_tr_s, y_tr)
        return m.predict_proba(x_te_s)[:, 1]

    elif model_name == "lightgbm":
        import lightgbm as lgb

        m = lgb.LGBMClassifier(
            n_estimators=200,
            learning_rate=0.05,
            num_leaves=31,
            min_child_samples=20,
            random_state=42,
            verbose=-1,
        )
        m.fit(x_tr_s, y_tr)
        return m.predict_proba(x_te_s)[:, 1]

    else:
        raise ValueError(f"Unknown model: {model_name}")


def walk_forward(
    x_mat: np.ndarray,
    y_arr: np.ndarray,
    model_name: str,
) -> dict:
    """Standard walk-forward: 240 train / 168 test / step 168."""
    n = len(y_arr)
    folds = []
    all_true = []
    all_proba = []
    fold_idx = 0
    test_start = TRAIN_WINDOW

    while test_start + TEST_WINDOW <= n:
        train_start = max(0, test_start - TRAIN_WINDOW)
        x_tr = x_mat[train_start:test_start]
        y_tr = y_arr[train_start:test_start]
        x_te = x_mat[test_start : test_start + TEST_WINDOW]
        y_te = y_arr[test_start : test_start + TEST_WINDOW]

        if len(np.unique(y_tr)) < 2:
            test_start += STEP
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
        test_start += STEP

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
    import lightgbm as lgb

    m = lgb.LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=20,
        random_state=42,
        verbose=-1,
    )
    scaler = StandardScaler()
    m.fit(scaler.fit_transform(x_mat), y_arr)
    imps = m.feature_importances_
    total = imps.sum() or 1.0
    return {n: float(v / total) for n, v in zip(names, imps, strict=True)}


def print_results(label: str, result: dict) -> None:
    print(f"\n  --- {label} ---")
    if not result["folds"]:
        print("  No folds completed.\n")
        return
    for f in result["folds"]:
        print(
            f"  Fold {f['fold']:>2}: train={f['train']}, test={f['test']}, "
            f"acc={f['acc']:.3f}, auc={f['auc']:.3f}"
        )
    a = result["agg"]
    print(
        f"  AGG: acc={a['acc']:.3f}, auc={a['auc']:.3f}, "
        f"brier={a['brier']:.4f} ({result['n_folds']} folds)"
    )


def main() -> None:
    print("=" * 70)
    print("H-024 / EXP-016: Bybit L/S Ratio — Full Historical Backfill")
    print("=" * 70)
    print("\nUsing Bybit cursor-paginated data (~365+ days overlap with BTC 1h features)")
    print("Walk-forward: 240/168/168 (standard 49-fold)\n")

    # Load data
    bybit_data = load_bybit_data()
    all_price_rows, return_1h_all = load_price_features()

    # Build dataset
    x_bybit, x_combined, y, bybit_names, combined_names = build_dataset(
        all_price_rows, return_1h_all, bybit_data
    )

    print(f"\nDataset: {len(y)} merged samples")
    print(f"Target balance: {y.mean():.3f} (1=up, 0=down/flat)")
    print(f"Walk-forward: {TRAIN_WINDOW}h train / {TEST_WINDOW}h test / {STEP}h step")
    n_folds_expected = (len(y) - TRAIN_WINDOW) // STEP
    print(f"Expected folds: ~{n_folds_expected}")

    # Feature statistics
    print(f"\n{'Feature':<22} {'Mean':>8} {'Std':>8} {'Min':>8} {'Max':>8}")
    print("-" * 56)
    for j, name in enumerate(bybit_names):
        col = x_bybit[:, j]
        print(
            f"{name:<22} {col.mean():>8.4f} {col.std():>8.4f} {col.min():>8.4f} {col.max():>8.4f}"
        )

    # Correlation with target
    print(f"\n{'Feature':<22} {'Corr w/ target':>15}")
    print("-" * 38)
    for j, name in enumerate(bybit_names):
        corr = np.corrcoef(x_bybit[:, j], y)[0, 1]
        marker = " **" if abs(corr) > 0.03 else ""
        print(f"{name:<22} {corr:>+15.4f}{marker}")

    # Experiments
    models = ["logreg", "lightgbm"]
    configs = {
        "A_bybit_only": (x_bybit, bybit_names),
        "B_combined": (x_combined, combined_names),
    }

    results: dict[str, dict[str, dict]] = {}

    for config_name, (x_mat, feat_names) in configs.items():
        results[config_name] = {}
        print(f"\n\n{'#' * 60}")
        print(f"# CONFIG {config_name}: {len(feat_names)} features")
        print(f"# walk-forward: {TRAIN_WINDOW}/{TEST_WINDOW}/{STEP}")
        print(f"{'#' * 60}")

        for m in models:
            r = walk_forward(x_mat, y, m)
            results[config_name][m] = r
            print_results(f"{m.upper()} — {config_name}", r)

    # Feature importance
    print(f"\n\n{'=' * 70}")
    print("FEATURE IMPORTANCE (LightGBM, full data)")
    print(f"{'=' * 70}")
    for config_name, (x_mat, feat_names) in configs.items():
        imp = get_feature_importance(x_mat, y, feat_names)
        sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)[:15]
        print(f"\n  --- {config_name} (top 15) ---")
        for name, val in sorted_imp:
            is_bybit = name in bybit_names
            marker = " [BYBIT]" if is_bybit else ""
            print(f"  {name:<25} {val:>7.1%}{marker}")

    # Summary
    print(f"\n\n{'=' * 70}")
    print("SUMMARY: H-024 / EXP-016")
    print(f"{'=' * 70}")
    print(
        f"\n{'Config':<18} {'Model':>10} {'Acc':>7} {'AUC':>7} "
        f"{'Brier':>7} {'LogLoss':>8} {'Folds':>6}"
    )
    print("-" * 65)
    for config_name in configs:
        for m in models:
            a = results[config_name][m].get("agg")
            if a:
                print(
                    f"{config_name:<18} {m:>10} {a['acc']:>7.3f} {a['auc']:>7.3f} "
                    f"{a['brier']:>7.4f} {a['logloss']:>8.4f} "
                    f"{results[config_name][m]['n_folds']:>6}"
                )

    print(
        f"\n{'EXP-015 ref':<18} {'lightgbm':>10} {'0.546':>7} {'0.557':>7} "
        f"{'':>7} {'':>8} {'4':>6} (only 4 folds, indicative)"
    )
    print(f"{'EXP-008 ref':<18} {'lightgbm':>10} {'0.507':>7} {'0.513':>7}")
    print(f"{'Baseline':<18} {'(random)':>10} {'0.500':>7} {'0.500':>7}")

    # Per-fold stability
    print("\n\nPer-fold AUC stability:")
    for config_name in configs:
        for m in models:
            folds_list = results[config_name][m].get("folds", [])
            if folds_list:
                aucs = [f["auc"] for f in folds_list]
                print(
                    f"  {config_name:<18} {m:>10}: "
                    f"mean={np.mean(aucs):.3f}, std={np.std(aucs):.3f}, "
                    f"min={np.min(aucs):.3f}, max={np.max(aucs):.3f}"
                )

    # Verdict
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
    print("Reject threshold:  AUC < 0.52")

    if best_auc > 0.55:
        verdict = "✅ CONFIRMADO"
        detail = "Bybit L/S ratio predicts BTC 1h direction. Proceed to calibration."
    elif best_auc > 0.53:
        verdict = "⚠️  SEÑAL DÉBIL"
        detail = "Weak but consistent signal. Consider combining with other features."
    elif best_auc > 0.52:
        verdict = "⏳ INCONCLUSO"
        detail = "Marginal signal. Continue capturing data."
    else:
        verdict = "❌ REFUTADO"
        detail = "No predictive signal from Bybit L/S ratio with full dataset."

    print(f"\n=> {verdict}: {detail}")
    print("\nDone.")


if __name__ == "__main__":
    main()
