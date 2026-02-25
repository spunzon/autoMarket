#!/usr/bin/env python
"""H-015: Multi-timeframe 15m → 1h direction prediction (EXP-011).

Uses sequences of 15-minute candles as input to predict hourly BTC direction.
Tests N=4,8,16,32 candle windows with LightGBM + LogReg.

Config A: sequence 15m only (N×7 features)
Config B: 18 base features + sequence 15m (18 + N×7 features)

Usage (inside ml-api container):
    python scripts/train_h015_mtf_15m.py
"""

from __future__ import annotations

import json
import sys
import time

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics
from src.features.mtf_15m import build_sequence_features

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

CANDLE_WINDOWS = [4, 8, 16, 32]
MODELS = ["logreg", "lightgbm"]


def load_15m_klines() -> pd.DataFrame:
    """Load 15m klines from DB as DataFrame."""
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
    df = df.set_index("timestamp")
    print(f"Loaded {len(df)} 15m klines ({df.index.min()} to {df.index.max()})")
    return df


def load_hourly_data() -> tuple[np.ndarray, np.ndarray, list[str], list]:
    """Load 18 base features + 6 lags from the features table.

    Returns (X_base, y, feature_names, timestamps).
    """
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
    print(f"Loaded {len(labeled)} labeled hourly rows")

    all_feats = [fd if isinstance(fd, dict) else json.loads(fd) for _, fd, _ in labeled]

    available = [f for f in SELECTED_FEATURES if f in all_feats[0]]
    return_1h_vals = [fd.get("return_1h") for fd in all_feats]

    lag_names = [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    feature_names = available + lag_names

    x_rows, y_vec, ts_vec = [], [], []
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
        ts_vec.append(labeled[i][0])

    if skipped:
        print(f"Skipped {skipped} rows (NaN/missing)")

    return np.array(x_rows), np.array(y_vec), feature_names, ts_vec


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


def analyze_position_importance(
    x_seq: np.ndarray,
    y: np.ndarray,
    n_candles: int,
    seq_names: list[str],
) -> None:
    """Analyze which candle positions have most importance."""
    imp = get_feature_importance(x_seq, y, seq_names)

    # Aggregate importance by candle position
    from src.features.mtf_15m import (
        FEATURE_SUFFIXES,
    )

    pos_imp = {}
    for i in range(n_candles):
        total = 0.0
        for j, suffix in enumerate(FEATURE_SUFFIXES):
            name = f"vela_{i}_{suffix}"
            total += imp.get(name, 0.0)
        pos_imp[i] = total

    print("\n  Importance by candle position (0=most recent):")
    for pos in sorted(pos_imp.keys()):
        bar = "#" * int(pos_imp[pos] * 200)
        print(f"    vela_{pos}: {pos_imp[pos]:.3f}  {bar}")

    # Aggregate by feature type
    type_imp = {}
    for suffix in FEATURE_SUFFIXES:
        total = 0.0
        for i in range(n_candles):
            name = f"vela_{i}_{suffix}"
            total += imp.get(name, 0.0)
        type_imp[suffix] = total

    print("\n  Importance by feature type:")
    for suffix in sorted(type_imp, key=type_imp.get, reverse=True):
        bar = "#" * int(type_imp[suffix] * 100)
        print(f"    {suffix:<16}: {type_imp[suffix]:.3f}  {bar}")


def analyze_correlations(
    x_seq: np.ndarray,
    y: np.ndarray,
    n_candles: int,
) -> None:
    """Correlate each candle position's ret with the target."""
    from src.features.mtf_15m import FEATURES_PER_CANDLE

    print("\n  Correlation of vela_i_ret with target:")
    for i in range(n_candles):
        col_idx = i * FEATURES_PER_CANDLE  # ret is the first feature
        valid = ~np.isnan(x_seq[:, col_idx])
        if valid.sum() < 10:
            continue
        corr = np.corrcoef(x_seq[valid, col_idx], y[valid])[0, 1]
        bar_len = int(abs(corr) * 500)
        sign = "+" if corr > 0 else "-"
        bar = sign * bar_len
        print(f"    vela_{i:>2}_ret: {corr:+.4f}  {bar}")


def main() -> None:
    t0 = time.monotonic()

    # Load data
    df_15m = load_15m_klines()
    x_base, y_base, base_names, hourly_ts = load_hourly_data()

    print(f"\nBase dataset: {x_base.shape[0]} samples, {x_base.shape[1]} features")
    n_up = int(y_base.sum())
    print(f"Target: {n_up} up ({n_up / len(y_base) * 100:.1f}%) / {len(y_base) - n_up} down")

    # Build sequence features for each window
    all_results: dict[str, dict] = {}
    best_window = None
    best_auc = 0.0

    for n_candles in CANDLE_WINDOWS:
        print(f"\n{'=' * 70}")
        print(
            f"WINDOW N={n_candles} ({n_candles * 15}min = "
            f"{n_candles * 15 / 60:.0f}h lookback, "
            f"{n_candles * 7} features)"
        )
        print("=" * 70)

        x_seq, seq_names = build_sequence_features(
            df_15m,
            hourly_ts,
            n_candles=n_candles,
        )

        # Align: keep only rows where both base and seq are valid
        valid_mask = ~np.isnan(x_seq).any(axis=1)
        n_valid = valid_mask.sum()
        print(f"Valid samples with {n_candles} candles: {n_valid}/{len(x_seq)}")

        if n_valid < 1000:
            print(f"  SKIP: insufficient valid samples ({n_valid})")
            continue

        x_seq_valid = x_seq[valid_mask]
        x_base_valid = x_base[valid_mask]
        y_valid = y_base[valid_mask]

        # Config A: sequence only
        print(f"\n  CONFIG A: Sequence 15m only ({n_candles * 7} features)")
        for m in MODELS:
            r = walk_forward(x_seq_valid, y_valid, m)
            key = f"N={n_candles}_A_{m}"
            all_results[key] = r
            print_results(f"Config A - {m.upper()}", r)
            if r["agg"] and r["agg"]["auc"] > best_auc:
                best_auc = r["agg"]["auc"]
                best_window = n_candles

        # Config B: base + sequence
        x_combined = np.hstack([x_base_valid, x_seq_valid])
        combined_names = base_names + seq_names
        print(f"\n  CONFIG B: Base 18 + Sequence 15m ({len(combined_names)} features)")
        for m in MODELS:
            r = walk_forward(x_combined, y_valid, m)
            key = f"N={n_candles}_B_{m}"
            all_results[key] = r
            print_results(f"Config B - {m.upper()}", r)
            if r["agg"] and r["agg"]["auc"] > best_auc:
                best_auc = r["agg"]["auc"]
                best_window = n_candles

    # === Analysis for best window ===
    if best_window:
        print(f"\n\n{'#' * 70}")
        print(f"# ANALYSIS: Best window N={best_window} (AUC={best_auc:.3f})")
        print("#" * 70)

        x_seq_best, seq_names_best = build_sequence_features(
            df_15m,
            hourly_ts,
            n_candles=best_window,
        )
        valid = ~np.isnan(x_seq_best).any(axis=1)
        x_seq_v = x_seq_best[valid]
        y_v = y_base[valid]

        analyze_position_importance(
            x_seq_v,
            y_v,
            best_window,
            seq_names_best,
        )
        analyze_correlations(x_seq_v, y_v, best_window)

    # === SUMMARY ===
    print(f"\n\n{'=' * 70}")
    print("SUMMARY — H-015 Multi-Timeframe 15m → 1h")
    print("=" * 70)
    print("\nBaseline (EXP-008): acc=0.507, auc=0.513")
    print(f"\n{'Config':<30} {'Model':<10} {'Acc':>7} {'AUC':>7} {'Brier':>7} {'Folds':>5}")
    print("-" * 70)

    for key in sorted(all_results.keys()):
        r = all_results[key]
        if not r["agg"]:
            continue
        a = r["agg"]
        print(
            f"{key:<30} {'':>10} {a['acc']:>7.3f} "
            f"{a['auc']:>7.3f} {a['brier']:>7.4f} "
            f"{r['n_folds']:>5}"
        )

    # Best result
    if all_results:
        best_key = max(
            all_results,
            key=lambda k: (all_results[k]["agg"] or {}).get("auc", 0),
        )
        best_r = all_results[best_key]["agg"]
        print(f"\nBest: {best_key} → acc={best_r['acc']:.3f}, auc={best_r['auc']:.3f}")

        if best_r["auc"] > 0.53:
            print("=> SUCCESS: Exceeds 0.53 AUC threshold!")
        elif best_r["auc"] > 0.52:
            print("=> MARGINAL: Above 0.52 AUC, slight improvement.")
        else:
            print("=> NO IMPROVEMENT: Below 0.52 AUC threshold.")

    elapsed = time.monotonic() - t0
    print(f"\nTotal time: {elapsed:.1f}s")
    print("Done.")


if __name__ == "__main__":
    main()
