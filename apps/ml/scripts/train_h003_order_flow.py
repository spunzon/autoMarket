#!/usr/bin/env python
"""H-003: Order Flow Imbalance experiment (EXP-007).

Computes OFI features from 5m klines (taker_buy_volume) and evaluates them
both combined with the 18 selected features from EXP-005 and in isolation.

Walk-forward: 240h train / 168h test / step 168h (best config from EXP-006).

Usage: python scripts/train_h003_order_flow.py  (inside ml-api container)
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sqlalchemy import text

from src.data.db.session import SessionLocal
from src.evaluation.metrics import compute_all_metrics

# --- The 18 selected features from EXP-005/006 ---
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

# --- OFI feature names ---
OFI_FEATURES = [
    "ofi_5m",
    "ofi_15m",
    "ofi_30m",
    "ofi_60m",
    "ofi_momentum",
    "ofi_extreme",
    "volume_spike",
]


def load_5m_klines(session) -> dict:
    """Load all 5m klines into a dict keyed by timestamp for fast lookup.

    Returns dict: timestamp_str -> {volume, taker_buy_volume}
    """
    rows = session.execute(
        text(
            "SELECT timestamp, volume, taker_buy_volume "
            "FROM raw_klines "
            "WHERE symbol='BTCUSDT' AND interval='5m' "
            "ORDER BY timestamp ASC"
        )
    ).fetchall()

    klines = {}
    for r in rows:
        klines[r[0]] = {"volume": float(r[1]), "taker_buy": float(r[2])}

    print(f"Loaded {len(klines)} 5m klines")
    return klines


def compute_ofi_features(hourly_ts, klines_5m: dict) -> dict | None:
    """Compute OFI features for an hourly timestamp.

    hourly_ts: the feature timestamp (start of the hour being predicted).
    We use 5m klines BEFORE this timestamp (no look-ahead).

    The 12 klines covering the previous hour are at:
      [ts - 60min, ts - 55min, ..., ts - 5min]
    """
    slots = []
    for i in range(12, 0, -1):
        slot_ts = hourly_ts - timedelta(minutes=i * 5)
        if slot_ts not in klines_5m:
            return None
        slots.append(klines_5m[slot_ts])

    # slots[0] = ts-60min, slots[11] = ts-5min (most recent)

    def buy_ratio(candles):
        total_vol = sum(c["volume"] for c in candles)
        if total_vol == 0:
            return 0.5
        total_buy = sum(c["taker_buy"] for c in candles)
        return total_buy / total_vol

    ofi_5m = buy_ratio(slots[-1:])  # last 1 candle (5 min)
    ofi_15m = buy_ratio(slots[-3:])  # last 3 candles (15 min)
    ofi_30m = buy_ratio(slots[-6:])  # last 6 candles (30 min)
    ofi_60m = buy_ratio(slots)  # all 12 candles (60 min)
    ofi_momentum = ofi_15m - ofi_60m  # recent vs full hour

    ofi_extreme = 1.0 if (ofi_5m > 0.7 or ofi_5m < 0.3) else 0.0

    # volume_spike: last 5m candle volume / mean volume of 12 candles
    mean_vol = np.mean([c["volume"] for c in slots])
    if mean_vol > 0:
        volume_spike = slots[-1]["volume"] / mean_vol
    else:
        volume_spike = 1.0

    return {
        "ofi_5m": ofi_5m,
        "ofi_15m": ofi_15m,
        "ofi_30m": ofi_30m,
        "ofi_60m": ofi_60m,
        "ofi_momentum": ofi_momentum,
        "ofi_extreme": ofi_extreme,
        "volume_spike": volume_spike,
    }


def load_data():
    """Load features + OFI from DB. Returns multiple datasets."""
    session = SessionLocal()
    try:
        # Load hourly features
        rows = session.execute(
            text("SELECT timestamp, feature_data, target FROM features ORDER BY timestamp ASC")
        ).fetchall()

        # Load 5m klines
        klines_5m = load_5m_klines(session)
    finally:
        session.close()

    if not rows:
        print("ERROR: No feature rows found.")
        sys.exit(1)

    labeled = [(r[0], r[1], r[2]) for r in rows if r[2] is not None]
    print(f"Loaded {len(labeled)} labeled feature rows")

    all_feats = [fd if isinstance(fd, dict) else json.loads(fd) for _, fd, _ in labeled]

    # Check available pipeline features
    available = [f for f in SELECTED_FEATURES if f in all_feats[0]]
    missing_f = [f for f in SELECTED_FEATURES if f not in all_feats[0]]
    if missing_f:
        print(f"WARNING: Missing pipeline features: {missing_f}")

    # Extract return_1h for lags
    return_1h_vals = [fd.get("return_1h") for fd in all_feats]

    # Build datasets
    pipeline_names = available + [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    combined_names = pipeline_names + OFI_FEATURES
    ofi_only_names = OFI_FEATURES[:]

    x_combined, x_pipeline, x_ofi, y_vec = [], [], [], []
    timestamps = []
    skipped_pipeline = 0
    skipped_ofi = 0

    for i in range(N_LAGS, len(labeled)):
        feat = all_feats[i]
        ts = labeled[i][0]

        # --- Pipeline features (18) ---
        pipeline_row = []
        valid = True
        for fn in available:
            v = feat.get(fn)
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                valid = False
                break
            pipeline_row.append(float(v))

        if not valid:
            skipped_pipeline += 1
            continue

        # Lagged returns
        lag_valid = True
        for k in range(1, N_LAGS + 1):
            v = return_1h_vals[i - k]
            if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
                lag_valid = False
                break
            pipeline_row.append(float(v))

        if not lag_valid:
            skipped_pipeline += 1
            continue

        # --- OFI features (7) ---
        ofi = compute_ofi_features(ts, klines_5m)
        if ofi is None:
            skipped_ofi += 1
            continue

        ofi_row = [ofi[f] for f in OFI_FEATURES]

        x_combined.append(pipeline_row + ofi_row)
        x_pipeline.append(pipeline_row)
        x_ofi.append(ofi_row)
        y_vec.append(int(labeled[i][2]))
        timestamps.append(ts)

    if skipped_pipeline:
        print(f"Skipped {skipped_pipeline} rows (pipeline NaN/missing)")
    if skipped_ofi:
        print(f"Skipped {skipped_ofi} rows (5m kline gaps)")

    x_combined = np.array(x_combined)
    x_pipeline = np.array(x_pipeline)
    x_ofi = np.array(x_ofi)
    y_arr = np.array(y_vec)

    n_up = int(y_arr.sum())
    pct = n_up / len(y_arr) * 100

    print(f"\nDataset: {len(y_arr)} samples")
    print(f"Target: {n_up} up ({pct:.1f}%) / {len(y_arr) - n_up} down")
    print(
        f"Combined features: {x_combined.shape[1]} ({len(pipeline_names)} pipeline + {len(OFI_FEATURES)} OFI)"
    )
    print(f"Timestamps: {timestamps[0]} → {timestamps[-1]}\n")

    return {
        "combined": (x_combined, y_arr, combined_names),
        "pipeline": (x_pipeline, y_arr, pipeline_names),
        "ofi_only": (x_ofi, y_arr, ofi_only_names),
    }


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
    datasets = load_data()
    models = ["logreg", "lightgbm"]

    results = {}

    # ============================================================
    # TEST 1: Pipeline only (18 features, 240h) — reproduce EXP-006 baseline
    # ============================================================
    print("\n" + "#" * 70)
    print("# TEST 1: Pipeline 18 features (EXP-006 baseline reproduction)")
    print("#" * 70)

    x, y, names = datasets["pipeline"]
    for m in models:
        r = walk_forward(x, y, m, train_window=240)
        results[f"pipeline_{m}"] = r
        print_results(f"Pipeline {m.upper()} 240h", r)

    # ============================================================
    # TEST 2: Combined (18 pipeline + 7 OFI = 25 features, 240h)
    # ============================================================
    print("\n\n" + "#" * 70)
    print("# TEST 2: Combined 25 features (18 pipeline + 7 OFI)")
    print("#" * 70)

    x, y, names = datasets["combined"]
    for m in models:
        r = walk_forward(x, y, m, train_window=240)
        results[f"combined_{m}"] = r
        print_results(f"Combined {m.upper()} 240h", r)

    # Feature importance for combined
    imp = get_feature_importance(x, y, names)
    sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)
    print(f"\n{'=' * 60}")
    print("  Feature Importance (Combined, LightGBM)")
    print(f"{'=' * 60}")
    for name, val in sorted_imp:
        marker = " <-- OFI" if name in OFI_FEATURES else ""
        bar = "#" * int(val * 100)
        print(f"  {name:<25} {val:>6.3f}  {bar}{marker}")

    # ============================================================
    # TEST 3: OFI only (7 features, 240h) — isolate signal
    # ============================================================
    print("\n\n" + "#" * 70)
    print("# TEST 3: OFI only (7 features) — isolated signal")
    print("#" * 70)

    x, y, names = datasets["ofi_only"]
    for m in models:
        r = walk_forward(x, y, m, train_window=240)
        results[f"ofi_{m}"] = r
        print_results(f"OFI-only {m.upper()} 240h", r)

    # Feature importance for OFI-only
    imp_ofi = get_feature_importance(x, y, names)
    sorted_ofi = sorted(imp_ofi.items(), key=lambda kv: kv[1], reverse=True)
    print(f"\n{'=' * 60}")
    print("  Feature Importance (OFI-only, LightGBM)")
    print(f"{'=' * 60}")
    for name, val in sorted_ofi:
        bar = "#" * int(val * 100)
        print(f"  {name:<25} {val:>6.3f}  {bar}")

    # ============================================================
    # OFI feature statistics
    # ============================================================
    x_ofi, _, _ = datasets["ofi_only"]
    print(f"\n{'=' * 60}")
    print("  OFI Feature Statistics")
    print(f"{'=' * 60}")
    for i, name in enumerate(OFI_FEATURES):
        vals = x_ofi[:, i]
        print(
            f"  {name:<18} mean={vals.mean():.4f}  std={vals.std():.4f}  "
            f"min={vals.min():.4f}  max={vals.max():.4f}"
        )

    # ============================================================
    # SUMMARY
    # ============================================================
    print("\n\n" + "=" * 70)
    print("SUMMARY — EXP-007 (H-003: Order Flow Imbalance)")
    print("=" * 70)
    print("\nBaseline (EXP-006 best): LightGBM 240h → acc=0.527, auc=0.528\n")

    print(f"  {'Config':<30} {'Model':<10} {'Acc':>7} {'AUC':>7} {'Brier':>7} {'vs baseline':>12}")
    print("  " + "-" * 78)

    baseline_acc = 0.527
    for key, r in results.items():
        a = r.get("agg")
        if not a:
            continue
        parts = key.split("_", 1)
        config = parts[0].capitalize()
        model = parts[1].upper()
        delta = a["acc"] - baseline_acc
        sign = "+" if delta >= 0 else ""
        print(
            f"  {config + ' (' + model + ')':<30} {model:<10} "
            f"{a['acc']:>7.3f} {a['auc']:>7.3f} {a['brier']:>7.4f} "
            f"{sign}{delta:>+.3f}"
        )

    # Determine verdict
    combined_lgb = results.get("combined_lightgbm", {}).get("agg", {})
    ofi_lgb = results.get("ofi_lightgbm", {}).get("agg", {})

    print("\n" + "=" * 70)
    if combined_lgb and combined_lgb.get("auc", 0) > 0.55:
        print("=> PROMISING: OFI features push AUC above 0.55!")
    elif combined_lgb and combined_lgb.get("acc", 0) > baseline_acc:
        print("=> MARGINAL IMPROVEMENT: OFI adds some signal.")
    else:
        print("=> NO IMPROVEMENT: OFI features do not improve the model.")

    if ofi_lgb:
        if ofi_lgb.get("auc", 0) > 0.52:
            print("=> OFI-ONLY has standalone signal (AUC > 0.52).")
        else:
            print("=> OFI-ONLY has NO standalone signal.")

    print("\nDone.")


if __name__ == "__main__":
    main()
