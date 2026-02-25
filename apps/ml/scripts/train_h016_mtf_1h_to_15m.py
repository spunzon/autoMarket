#!/usr/bin/env python
"""H-016: 1h features → 15m direction prediction (EXP-012).

Changes the prediction TARGET from 1h to 15 minutes.
Uses hourly context features (Block A) + 15m microstructure (Block B)
to predict whether BTC will go up or down in the NEXT 15 minutes.

Motivation: Polymarket offers 15-minute prediction markets for BTC.
If we find edge here, there are 4 trading opportunities per hour
in potentially less efficient markets.

Configs:
  A: Block B only (8 micro 15m features)
  B: Block A + Block B (18 hourly + 8 micro = 26 features)
  C: Only ret_15m lags 1-4 (4 features, distilled signal)

Models: LightGBM + LogReg
Walk-forward: 960 train / 672 test / 672 step (adapted to 15m)

Usage (inside ml-api container):
    python scripts/train_h016_mtf_1h_to_15m.py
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

# Walk-forward params (adapted to 15m)
TRAIN_WINDOW = 960  # 960 × 15m = 240h = 10 days
TEST_WINDOW = 672  # 672 × 15m = 168h = 7 days
STEP = 672  # non-overlapping test windows
MIN_TRAIN = 960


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
    """Build the 15m prediction dataset.

    For each 15m timestamp t:
      Target: 1 if close[t] > close[t-1], 0 otherwise
      Block A: 18 hourly features forward-filled to 15m
      Block B: 8 micro 15m features
    """
    # --- Target ---
    df_15m = df_15m.copy()
    df_15m["target"] = (df_15m["close"] > df_15m["close"].shift(1)).astype(int)

    # --- Block B: Micro 15m features ---
    # IMPORTANT: All features must use data from candle t-1 and earlier
    # to avoid data leakage (we're predicting candle t's direction).
    close = df_15m["close"].values
    prev_close = df_15m["close"].shift(1).values
    ret_15m = (close - prev_close) / np.where(np.abs(prev_close) > 0, prev_close, 1e-10)
    # ret_15m[t] is the return of candle t. We need lags of COMPLETED
    # candles, so lag1 = ret of candle t-1 (shift 1 from ret_15m).
    ret_series = pd.Series(ret_15m, index=df_15m.index)
    df_15m["ret_15m_lag1"] = ret_series.shift(1)
    df_15m["ret_15m_lag2"] = ret_series.shift(2)
    df_15m["ret_15m_lag3"] = ret_series.shift(3)
    df_15m["ret_15m_lag4"] = ret_series.shift(4)

    # Volume ratio: use PREVIOUS candle's volume (shift by 1)
    vol_shifted = df_15m["volume"].shift(1)
    vol_ma8 = vol_shifted.rolling(8, min_periods=1).mean()
    df_15m["vol_15m_ratio"] = vol_shifted / vol_ma8.where(vol_ma8 > 0, 1e-10)

    # Taker ratio: use PREVIOUS candle's taker ratio (shift by 1)
    tbv_shifted = df_15m["taker_buy_volume"].shift(1)
    df_15m["taker_ratio_15m"] = tbv_shifted / vol_shifted.where(vol_shifted > 0, 1e-10)

    # Intra-hour position: 0.0, 0.25, 0.5, 0.75 (known before candle)
    df_15m["intra_hour_position"] = df_15m.index.minute / 60.0

    # Intra-hour return: use close[t-1] (last completed candle),
    # not close[t] which is the outcome we're predicting.
    df_15m["hour_group"] = df_15m.index.floor("h")
    hour_open = df_15m.groupby("hour_group")["open"].transform("first")
    prev_close_series = df_15m["close"].shift(1)
    df_15m["intra_hour_ret"] = (prev_close_series - hour_open) / hour_open.where(
        hour_open > 0, 1e-10
    )
    df_15m.drop(columns=["hour_group"], inplace=True)

    # --- Block A: Forward-fill hourly features to 15m ---
    hourly_cols = list(SELECTED_FEATURES) + [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    # Reindex hourly to 15m timestamps using forward-fill
    df_hourly_15m = df_hourly[hourly_cols].reindex(df_15m.index, method="ffill")

    # Merge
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
    positions: np.ndarray | None = None,
) -> dict:
    """Walk-forward validation for 15m predictions.

    If positions is provided, also tracks accuracy per intra-hour position.
    """
    n = len(y_arr)
    folds, all_true, all_proba = [], [], []
    all_positions: list[np.ndarray] = []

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
        if positions is not None:
            all_positions.append(positions[test_start : test_start + test_window])
        fold_idx += 1
        test_start += step

    if not folds:
        return {"folds": [], "agg": None, "n_folds": 0}

    agg_m = compute_all_metrics(np.concatenate(all_true), np.concatenate(all_proba))

    result = {
        "folds": folds,
        "n_folds": len(folds),
        "agg": {
            "acc": agg_m.accuracy,
            "auc": agg_m.roc_auc,
            "brier": agg_m.brier_score,
            "logloss": agg_m.log_loss,
        },
    }

    # Per-position accuracy analysis
    if positions is not None and all_positions:
        pos_arr = np.concatenate(all_positions)
        true_arr = np.concatenate(all_true)
        proba_arr = np.concatenate(all_proba)
        pred_arr = (proba_arr > 0.5).astype(int)

        pos_stats = {}
        for pos_val in sorted(np.unique(pos_arr)):
            mask = pos_arr == pos_val
            if mask.sum() < 10:
                continue
            pos_acc = float(np.mean(true_arr[mask] == pred_arr[mask]))
            pos_auc = compute_all_metrics(true_arr[mask], proba_arr[mask]).roc_auc
            pos_stats[float(pos_val)] = {
                "acc": pos_acc,
                "auc": pos_auc,
                "n": int(mask.sum()),
            }
        result["position_stats"] = pos_stats

    return result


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

    # Print position stats if available
    if "position_stats" in result:
        print("\n  Accuracy by intra-hour position:")
        for pos, stats in sorted(result["position_stats"].items()):
            minute = int(pos * 60)
            print(
                f"    :{minute:02d} → acc={stats['acc']:.3f}, "
                f"auc={stats['auc']:.3f} (n={stats['n']})"
            )


def main() -> None:
    t0 = time.monotonic()

    # --- Load data ---
    df_15m = load_15m_klines()
    df_hourly = load_hourly_features()

    # --- Build dataset ---
    print("\nBuilding 15m prediction dataset...")
    df = build_15m_dataset(df_15m, df_hourly)

    # Define feature blocks
    block_b_cols = [
        "ret_15m_lag1",
        "ret_15m_lag2",
        "ret_15m_lag3",
        "ret_15m_lag4",
        "vol_15m_ratio",
        "taker_ratio_15m",
        "intra_hour_position",
        "intra_hour_ret",
    ]
    block_a_cols = list(SELECTED_FEATURES) + [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    block_c_cols = [
        "ret_15m_lag1",
        "ret_15m_lag2",
        "ret_15m_lag3",
        "ret_15m_lag4",
    ]

    # Drop rows with NaN in any feature or target
    all_cols = list(set(block_a_cols + block_b_cols))
    df_clean = df.dropna(subset=all_cols + ["target"]).copy()

    print(
        f"\nDataset: {len(df_clean)} samples "
        f"(from {len(df)} total, {len(df) - len(df_clean)} dropped)"
    )
    n_up = int(df_clean["target"].sum())
    n_total = len(df_clean)
    print(
        f"Target: {n_up} up ({n_up / n_total * 100:.1f}%) / "
        f"{n_total - n_up} down ({(n_total - n_up) / n_total * 100:.1f}%)"
    )

    # Extract arrays
    y = df_clean["target"].values
    positions = df_clean["intra_hour_position"].values

    configs = {
        "A_block_b_only": (block_b_cols, "Block B only (8 micro 15m)"),
        "B_block_a_plus_b": (
            block_a_cols + block_b_cols,
            "Block A + B (18 hourly + 8 micro = 26)",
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
        print(f"  Features: {len(cols)}")
        print("=" * 70)

        x = df_clean[cols].values

        for model_name in models:
            key = f"{config_name}_{model_name}"
            result = walk_forward(
                x,
                y,
                model_name,
                positions=positions,
            )
            all_results[key] = result
            print_results(f"{config_name} - {model_name.upper()}", result)

            if result["agg"] and result["agg"]["auc"] > best_auc:
                best_auc = result["agg"]["auc"]
                best_key = key

    # === Feature Importance Analysis ===
    print(f"\n\n{'#' * 70}")
    print("# FEATURE IMPORTANCE ANALYSIS")
    print("#" * 70)

    for config_name, (cols, desc) in configs.items():
        x = df_clean[cols].values
        imp = get_feature_importance(x, y, cols)
        print(f"\n  {config_name} ({desc}):")
        sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)
        for fname, fval in sorted_imp:
            bar = "#" * int(fval * 200)
            print(f"    {fname:<28}: {fval:.3f}  {bar}")

    # === Hourly vs 15m feature dominance ===
    print(f"\n\n{'#' * 70}")
    print("# HOURLY vs 15m FEATURE DOMINANCE (Config B)")
    print("#" * 70)

    cols_b = block_a_cols + block_b_cols
    x_b = df_clean[cols_b].values
    imp_b = get_feature_importance(x_b, y, cols_b)

    hourly_total = sum(imp_b.get(c, 0) for c in block_a_cols)
    micro_total = sum(imp_b.get(c, 0) for c in block_b_cols)
    print(
        f"\n  Hourly features (Block A, {len(block_a_cols)}f): "
        f"{hourly_total:.3f} ({hourly_total * 100:.1f}%)"
    )
    print(
        f"  Micro 15m features (Block B, {len(block_b_cols)}f): "
        f"{micro_total:.3f} ({micro_total * 100:.1f}%)"
    )

    # === Correlation analysis ===
    print(f"\n\n{'#' * 70}")
    print("# CORRELATION: intra_hour_position vs accuracy")
    print("#" * 70)

    # Check if position has any pattern with target
    for pos_val in sorted(df_clean["intra_hour_position"].unique()):
        mask = df_clean["intra_hour_position"] == pos_val
        pos_target_mean = df_clean.loc[mask, "target"].mean()
        minute = int(pos_val * 60)
        print(f"  :{minute:02d} → target_mean={pos_target_mean:.4f} (n={mask.sum()})")

    # === SUMMARY ===
    print(f"\n\n{'=' * 70}")
    print("SUMMARY — H-016 1h Features → 15m Direction (EXP-012)")
    print("=" * 70)
    print("\nBaseline: 50% (random — this is a different problem than 1h)")
    print("Success threshold: AUC > 0.53")
    print(f"\n{'Key':<35} {'Acc':>7} {'AUC':>7} {'Brier':>7} {'Folds':>5}")
    print("-" * 70)

    for key in sorted(all_results.keys()):
        r = all_results[key]
        if not r["agg"]:
            continue
        a = r["agg"]
        marker = " <<<" if key == best_key else ""
        print(
            f"{key:<35} {a['acc']:>7.3f} {a['auc']:>7.3f} "
            f"{a['brier']:>7.4f} {r['n_folds']:>5}{marker}"
        )

    # Best result assessment
    if best_key and all_results[best_key]["agg"]:
        best_r = all_results[best_key]["agg"]
        print(f"\nBest: {best_key}")
        print(f"  acc={best_r['acc']:.3f}, auc={best_r['auc']:.3f}, brier={best_r['brier']:.4f}")

        if best_r["auc"] > 0.53:
            print("=> SUCCESS: Exceeds 0.53 AUC threshold!")
        elif best_r["auc"] > 0.52:
            print("=> MARGINAL: Above 0.52 AUC but below 0.53.")
        else:
            print("=> NO IMPROVEMENT: Below 0.52 AUC threshold.")

    elapsed = time.monotonic() - t0
    print(f"\nTotal time: {elapsed:.1f}s")
    print("Done.")


if __name__ == "__main__":
    main()
