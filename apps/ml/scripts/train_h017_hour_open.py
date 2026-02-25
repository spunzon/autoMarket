#!/usr/bin/env python
"""H-017: Specialized hour-open model (EXP-013).

Derived from H-016 (EXP-012). EXP-012 found that AUC degrades within
the hour: :00 → 0.534, :15 → 0.529, :30 → 0.521, :45 → 0.511.

H-017 trains EXCLUSIVELY on :00 position data (first candle of each hour)
to maximize the signal from freshly-updated hourly context.

Configs:
  A: Block A only (18 hourly features) — is all signal from 1h context?
  B: Block A + micro 15m = 24 features (full model, no intra_hour_position/ret)
  C: Only ret_15m lags 1-4 (4 features, pure 15m autocorrelation)

Models: LightGBM + LogReg
Walk-forward: 240 train / 168 test / 168 step (~25 folds)

Usage (inside ml-api container):
    python scripts/train_h017_hour_open.py
"""

from __future__ import annotations

import json
import sys
import time
import warnings

warnings.filterwarnings("ignore", category=UserWarning)

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics

# 18 base features from EXP-005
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

# Walk-forward params (adapted to :00-only data — 1 sample per hour)
TRAIN_WINDOW = 240  # 240 hours ≈ 10 days
TEST_WINDOW = 168  # 168 hours ≈ 7 days
STEP = 168  # non-overlapping test windows
MIN_TRAIN = 240


def load_15m_klines() -> pd.DataFrame:
    """Load 15m klines from DB."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text(
                "SELECT timestamp, open, high, low, close, volume, "
                "taker_buy_volume "
                "FROM raw_klines "
                "WHERE symbol='BTCUSDT' AND interval='15m' "
                "ORDER BY timestamp ASC"
            )
        ).fetchall()
    finally:
        session.close()

    df = pd.DataFrame(
        rows,
        columns=[
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "taker_buy_volume",
        ],
    )
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df.set_index("timestamp").sort_index()
    print(f"Loaded {len(df)} 15m klines ({df.index.min()} to {df.index.max()})")
    return df


def load_hourly_features() -> pd.DataFrame:
    """Load hourly feature data with the 18 selected features + 6 lags."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text("SELECT timestamp, feature_data FROM features ORDER BY timestamp ASC")
        ).fetchall()
    finally:
        session.close()

    if not rows:
        print("ERROR: No feature rows found.")
        sys.exit(1)

    records = []
    for ts, fd in rows:
        d = fd if isinstance(fd, dict) else json.loads(fd)
        ts_val = pd.Timestamp(ts)
        if ts_val.tzinfo is None:
            ts_val = ts_val.tz_localize("UTC")
        else:
            ts_val = ts_val.tz_convert("UTC")
        record = {"timestamp": ts_val}
        for f in SELECTED_FEATURES:
            record[f] = d.get(f)
        record["return_1h"] = d.get("return_1h")
        records.append(record)

    df = pd.DataFrame(records).set_index("timestamp").sort_index()

    # Add lagged returns
    for lag in range(1, N_LAGS + 1):
        df[f"r_lag_{lag}"] = df["return_1h"].shift(lag)

    print(f"Loaded {len(df)} hourly feature rows ({df.index.min()} to {df.index.max()})")
    return df


def build_15m_dataset(
    df_15m: pd.DataFrame,
    df_hourly: pd.DataFrame,
) -> pd.DataFrame:
    """Build the 15m prediction dataset (same as H-016)."""
    df_15m = df_15m.copy()
    df_15m["target"] = (df_15m["close"] > df_15m["close"].shift(1)).astype(int)

    # --- Block B: Micro 15m features ---
    close = df_15m["close"].values
    prev_close = df_15m["close"].shift(1).values
    ret_15m = (close - prev_close) / np.where(np.abs(prev_close) > 0, prev_close, 1e-10)
    ret_series = pd.Series(ret_15m, index=df_15m.index)
    df_15m["ret_15m_lag1"] = ret_series.shift(1)
    df_15m["ret_15m_lag2"] = ret_series.shift(2)
    df_15m["ret_15m_lag3"] = ret_series.shift(3)
    df_15m["ret_15m_lag4"] = ret_series.shift(4)

    vol_shifted = df_15m["volume"].shift(1)
    vol_ma8 = vol_shifted.rolling(8, min_periods=1).mean()
    df_15m["vol_15m_ratio"] = vol_shifted / vol_ma8.where(vol_ma8 > 0, 1e-10)

    tbv_shifted = df_15m["taker_buy_volume"].shift(1)
    df_15m["taker_ratio_15m"] = tbv_shifted / vol_shifted.where(vol_shifted > 0, 1e-10)

    df_15m["intra_hour_position"] = df_15m.index.minute / 60.0

    df_15m["hour_group"] = df_15m.index.floor("h")
    hour_open = df_15m.groupby("hour_group")["open"].transform("first")
    prev_close_series = df_15m["close"].shift(1)
    df_15m["intra_hour_ret"] = (prev_close_series - hour_open) / hour_open.where(
        hour_open > 0, 1e-10
    )
    df_15m.drop(columns=["hour_group"], inplace=True)

    # --- Block A: Forward-fill hourly features to 15m ---
    hourly_cols = list(SELECTED_FEATURES) + [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    df_hourly_15m = df_hourly[hourly_cols].reindex(df_15m.index, method="ffill")
    for col in hourly_cols:
        df_15m[col] = df_hourly_15m[col].values

    return df_15m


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
    train_window: int = TRAIN_WINDOW,
    test_window: int = TEST_WINDOW,
    step: int = STEP,
    min_train: int = MIN_TRAIN,
) -> dict:
    """Walk-forward validation for :00 predictions."""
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

    all_true_arr = np.concatenate(all_true)
    all_proba_arr = np.concatenate(all_proba)
    agg_m = compute_all_metrics(all_true_arr, all_proba_arr)

    return {
        "folds": folds,
        "n_folds": len(folds),
        "agg": {
            "acc": agg_m.accuracy,
            "auc": agg_m.roc_auc,
            "brier": agg_m.brier_score,
            "logloss": agg_m.log_loss,
        },
        "all_true": all_true_arr,
        "all_proba": all_proba_arr,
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


def calibration_analysis(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    n_bins: int = 10,
) -> list[dict]:
    """Compute calibration curve: bin predictions, compare mean pred vs
    actual rate."""
    bins = np.linspace(0, 1, n_bins + 1)
    results = []
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (y_proba >= lo) & (y_proba < hi)
        if i == n_bins - 1:
            mask = (y_proba >= lo) & (y_proba <= hi)
        n = mask.sum()
        if n == 0:
            continue
        mean_pred = float(y_proba[mask].mean())
        actual_rate = float(y_true[mask].mean())
        results.append(
            {
                "bin": f"[{lo:.2f}, {hi:.2f})",
                "n": int(n),
                "mean_pred": mean_pred,
                "actual_rate": actual_rate,
                "gap": abs(mean_pred - actual_rate),
            }
        )
    return results


def probability_distribution_analysis(
    y_proba: np.ndarray,
) -> dict:
    """Analyze the distribution of predicted probabilities."""
    stats = {
        "min": float(y_proba.min()),
        "max": float(y_proba.max()),
        "mean": float(y_proba.mean()),
        "std": float(y_proba.std()),
        "median": float(np.median(y_proba)),
        "p5": float(np.percentile(y_proba, 5)),
        "p95": float(np.percentile(y_proba, 95)),
    }

    # Threshold analysis
    for thr_pct in [55, 60, 65]:
        threshold = thr_pct / 100.0
        above = (y_proba > threshold).sum()
        below = (y_proba < (1 - threshold)).sum()
        total_actionable = above + below
        stats[f"n_above_{thr_pct}pct"] = int(above)
        stats[f"n_below_{100 - thr_pct}pct"] = int(below)
        stats[f"n_actionable_{thr_pct}pct"] = int(total_actionable)

    return stats


def print_results(label: str, result: dict) -> None:
    """Print formatted walk-forward results."""
    print(f"\n  --- {label} ---")
    if not result["folds"]:
        print("  No folds completed.\n")
        return
    for f in result["folds"][:5]:
        print(f"  Fold {f['fold']:>2}: train={f['train']}, acc={f['acc']:.3f}, auc={f['auc']:.3f}")
    if len(result["folds"]) > 5:
        print(f"  ... ({len(result['folds']) - 5} more folds)")
    a = result["agg"]
    print(
        f"  AGG: acc={a['acc']:.3f}, auc={a['auc']:.3f}, "
        f"brier={a['brier']:.4f}, logloss={a['logloss']:.4f} "
        f"({result['n_folds']} folds)"
    )


def main() -> None:
    t0 = time.monotonic()

    # --- Load data ---
    df_15m = load_15m_klines()
    df_hourly = load_hourly_features()

    # --- Build full 15m dataset (same as H-016) ---
    print("\nBuilding 15m prediction dataset...")
    df = build_15m_dataset(df_15m, df_hourly)

    # --- Filter to :00 position only ---
    df_00 = df[df["intra_hour_position"] == 0.0].copy()
    print(f"\nFiltered to :00 position: {len(df_00)} samples (from {len(df)} total)")

    # Define feature blocks for H-017
    # Block A: 18 hourly features (from EXP-005)
    block_a_cols = list(SELECTED_FEATURES) + [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    # Block B micro (no intra_hour_position, no intra_hour_ret):
    block_b_micro = [
        "ret_15m_lag1",
        "ret_15m_lag2",
        "ret_15m_lag3",
        "ret_15m_lag4",
        "vol_15m_ratio",
        "taker_ratio_15m",
    ]
    # Config C: just the 4 ret lags
    block_c_cols = [
        "ret_15m_lag1",
        "ret_15m_lag2",
        "ret_15m_lag3",
        "ret_15m_lag4",
    ]

    # Drop NaN rows
    all_feature_cols = list(set(block_a_cols + block_b_micro))
    df_clean = df_00.dropna(subset=all_feature_cols + ["target"]).copy()

    print(
        f"\nDataset after NaN drop: {len(df_clean)} samples ({len(df_00) - len(df_clean)} dropped)"
    )
    n_up = int(df_clean["target"].sum())
    n_total = len(df_clean)
    print(
        f"Target: {n_up} up ({n_up / n_total * 100:.1f}%) / "
        f"{n_total - n_up} down "
        f"({(n_total - n_up) / n_total * 100:.1f}%)"
    )

    y = df_clean["target"].values

    configs = {
        "A_hourly_only": (
            block_a_cols,
            "Block A only (18 hourly features)",
        ),
        "B_hourly_plus_micro": (
            block_a_cols + block_b_micro,
            "Block A + micro 15m (24 features)",
        ),
        "C_ret_lags_only": (
            block_c_cols,
            "Ret 15m lags 1-4 only (4 features)",
        ),
    }
    models = ["logreg", "lightgbm"]

    all_results: dict[str, dict] = {}
    best_key = None
    best_auc = 0.0

    for config_name, (cols, desc) in configs.items():
        print(f"\n{'=' * 70}")
        print(f"CONFIG {config_name}: {desc}")
        print(f"  Features ({len(cols)}): {cols}")
        print("=" * 70)

        x = df_clean[cols].values

        for model_name in models:
            key = f"{config_name}_{model_name}"
            result = walk_forward(x, y, model_name)
            all_results[key] = result
            print_results(f"{config_name} - {model_name.upper()}", result)

            if result["agg"] and result["agg"]["auc"] > best_auc:
                best_auc = result["agg"]["auc"]
                best_key = key

    # === Feature Importance Analysis (top 10) ===
    print(f"\n\n{'#' * 70}")
    print("# FEATURE IMPORTANCE ANALYSIS (LightGBM, top 10)")
    print("#" * 70)

    for config_name, (cols, desc) in configs.items():
        x = df_clean[cols].values
        imp = get_feature_importance(x, y, cols)
        print(f"\n  {config_name} ({desc}):")
        sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)
        for rank, (fname, fval) in enumerate(sorted_imp[:10], 1):
            bar = "#" * int(fval * 200)
            print(f"    #{rank:>2} {fname:<28}: {fval:.3f} ({fval * 100:.1f}%)  {bar}")

    # === Calibration & Probability Distribution Analysis ===
    print(f"\n\n{'#' * 70}")
    print("# CALIBRATION & PROBABILITY DISTRIBUTION ANALYSIS")
    print("#" * 70)

    for key in sorted(all_results.keys()):
        r = all_results[key]
        if r.get("all_proba") is None:
            continue
        if len(r["all_proba"]) == 0:
            continue

        print(f"\n  --- {key} ---")

        # Calibration curve
        cal = calibration_analysis(r["all_true"], r["all_proba"])
        print("  Calibration (10 bins):")
        print(f"    {'Bin':<18} {'N':>6} {'Mean Pred':>10} {'Actual':>8} {'Gap':>6}")
        for c in cal:
            print(
                f"    {c['bin']:<18} {c['n']:>6} "
                f"{c['mean_pred']:>10.4f} "
                f"{c['actual_rate']:>8.4f} {c['gap']:>6.4f}"
            )

        # Probability distribution
        pd_stats = probability_distribution_analysis(r["all_proba"])
        print("\n  Probability distribution:")
        print(
            f"    min={pd_stats['min']:.4f}, max={pd_stats['max']:.4f}, "
            f"mean={pd_stats['mean']:.4f}, std={pd_stats['std']:.4f}"
        )
        print(
            f"    median={pd_stats['median']:.4f}, "
            f"p5={pd_stats['p5']:.4f}, p95={pd_stats['p95']:.4f}"
        )

        for threshold in [55, 60, 65]:
            n_above = pd_stats[f"n_above_{threshold}pct"]
            n_below = pd_stats[f"n_below_{100 - threshold}pct"]
            n_act = pd_stats[f"n_actionable_{threshold}pct"]
            total = len(r["all_proba"])
            # Estimate predictions per day: total test samples / days
            # Each test sample is 1 hour at :00 position
            total_days = total / 24.0
            per_day = n_act / total_days if total_days > 0 else 0
            print(
                f"    P>{threshold}%: {n_above} predictions "
                f"| P<{100 - threshold}%: {n_below} "
                f"| Total actionable: {n_act} "
                f"({n_act / total * 100:.1f}%) "
                f"| ~{per_day:.1f}/day"
            )

    # === Hourly vs 15m Feature Dominance (Config B) ===
    print(f"\n\n{'#' * 70}")
    print("# HOURLY vs MICRO 15m FEATURE DOMINANCE (Config B)")
    print("#" * 70)

    cols_b = block_a_cols + block_b_micro
    x_b = df_clean[cols_b].values
    imp_b = get_feature_importance(x_b, y, cols_b)

    hourly_total = sum(imp_b.get(c, 0) for c in block_a_cols)
    micro_total = sum(imp_b.get(c, 0) for c in block_b_micro)
    print(
        f"\n  Hourly features (Block A, {len(block_a_cols)}f): "
        f"{hourly_total:.3f} ({hourly_total * 100:.1f}%)"
    )
    print(
        f"  Micro 15m features (micro, {len(block_b_micro)}f): "
        f"{micro_total:.3f} ({micro_total * 100:.1f}%)"
    )

    # === SUMMARY ===
    print(f"\n\n{'=' * 70}")
    print("SUMMARY — H-017 Specialized Hour-Open Model (EXP-013)")
    print("=" * 70)
    print("\nBaseline comparison: H-016 position :00 = AUC 0.534")
    print("Success criterion: AUC > 0.55")
    print("Notable result: AUC > 0.53")
    print(f"\n{'Key':<40} {'Acc':>7} {'AUC':>7} {'Brier':>7} {'Folds':>5}")
    print("-" * 70)

    for key in sorted(all_results.keys()):
        r = all_results[key]
        if not r["agg"]:
            continue
        a = r["agg"]
        marker = " <<<" if key == best_key else ""
        print(
            f"{key:<40} {a['acc']:>7.3f} {a['auc']:>7.3f} "
            f"{a['brier']:>7.4f} {r['n_folds']:>5}{marker}"
        )

    # Best result assessment
    if best_key and all_results[best_key]["agg"]:
        best_r = all_results[best_key]["agg"]
        print(f"\nBest: {best_key}")
        print(f"  acc={best_r['acc']:.3f}, auc={best_r['auc']:.3f}, brier={best_r['brier']:.4f}")

        if best_r["auc"] > 0.55:
            print("=> SUCCESS: Exceeds 0.55 AUC threshold!")
        elif best_r["auc"] > 0.53:
            print("=> NOTABLE: Above 0.53 AUC. Signal present but below 0.55 success threshold.")
        elif best_r["auc"] > 0.52:
            print("=> MARGINAL: Above 0.52 AUC but below 0.53.")
        else:
            print("=> NO IMPROVEMENT: Below 0.52 AUC threshold.")

        print("\n  vs H-016 position :00 baseline (AUC 0.534):")
        delta = best_r["auc"] - 0.534
        if delta > 0:
            print(f"  => IMPROVEMENT: +{delta:.3f} AUC over H-016 :00")
        else:
            print(f"  => NO IMPROVEMENT: {delta:+.3f} AUC vs H-016 :00")

    elapsed = time.monotonic() - t0
    print(f"\nTotal time: {elapsed:.1f}s")
    print("Done.")


if __name__ == "__main__":
    main()
