#!/usr/bin/env python
"""H-013: Hurst exponent experiment (EXP-010).

Configs:
  A: 18 base features + 6 Hurst = 24 features
  B: 6 Hurst features only (pure signal test)
  C: hurst_momentum_signal + hurst_regime only (distilled signal)

Baseline: EXP-008 — 50.7% acc, 0.513 AUC (LightGBM 240h, 49 folds, 365d)

Usage: docker compose exec ml-api python /app/apps/ml/scripts/train_h013_hurst.py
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
from src.features.hurst import HURST_FEATURES, compute_hurst_features_rolling

PIPELINE_FEATURES = [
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


def load_data():
    """Load features from DB, compute Hurst rolling, build configs."""
    session = SessionLocal()
    try:
        rows = session.execute(
            text("SELECT timestamp, feature_data, target FROM features ORDER BY timestamp ASC")
        ).fetchall()
    finally:
        session.close()

    if not rows:
        print("ERROR: No rows.")
        sys.exit(1)

    all_fd = [r[1] if isinstance(r[1], dict) else json.loads(r[1]) for r in rows]
    targets = [r[2] for r in rows]
    print(f"Loaded {len(rows)} rows")

    # Extract return_1h for Hurst calculation
    ret = np.array([float(fd.get("return_1h") or 0) for fd in all_fd])
    print(f"Returns: mean={ret.mean():.5f}, std={ret.std():.5f}")

    # Compute Hurst features
    t0 = time.time()
    print("Computing Hurst features (rolling R/S, windows 168/336/720h)...")
    hurst_df = compute_hurst_features_rolling(ret)
    print(f"Done in {time.time() - t0:.1f}s")

    # --- Hurst statistics ---
    print_hurst_statistics(hurst_df)

    # Build feature matrices for each config
    avail = [f for f in PIPELINE_FEATURES if f in all_fd[0]]
    lag_names = [f"r_lag_{i}" for i in range(1, N_LAGS + 1)]
    hurst_names = list(HURST_FEATURES)

    names_a = avail + lag_names + hurst_names  # 18 base + 6 Hurst = 24
    names_b = hurst_names  # 6 Hurst only
    names_c = ["hurst_momentum_signal", "hurst_regime"]  # distilled

    rows_a, rows_b, rows_c, y_vec = [], [], [], []
    skip = 0
    start_idx = max(N_LAGS, 720)  # Hurst needs 720h warmup

    for i in range(start_idx, len(rows)):
        if targets[i] is None:
            skip += 1
            continue

        # Hurst values
        hv = [hurst_df.iloc[i][f] for f in hurst_names]
        if any(np.isnan(v) for v in hv):
            skip += 1
            continue

        # Pipeline features
        fd = all_fd[i]
        bv, valid = [], True
        for fn in avail:
            v = fd.get(fn)
            if v is None or (isinstance(v, float) and not np.isfinite(v)):
                valid = False
                break
            bv.append(float(v))
        if not valid:
            skip += 1
            continue

        # Lagged returns
        lv = []
        for k in range(1, N_LAGS + 1):
            v = all_fd[i - k].get("return_1h")
            if v is None or (isinstance(v, float) and not np.isfinite(v)):
                valid = False
                break
            lv.append(float(v))
        if not valid:
            skip += 1
            continue

        rows_a.append(bv + lv + hv)
        rows_b.append(hv)
        rows_c.append(
            [hv[hurst_names.index("hurst_momentum_signal")], hv[hurst_names.index("hurst_regime")]]
        )
        y_vec.append(int(targets[i]))

    y = np.array(y_vec)
    n_up = int(y.sum())
    print(f"\nSkipped {skip}. Usable: {len(y)} ({n_up} up = {n_up / len(y) * 100:.1f}%)")
    print(f"Configs: A={len(names_a)}f, B={len(names_b)}f, C={len(names_c)}f\n")

    return (
        {
            "A": (np.array(rows_a), y, names_a),
            "B": (np.array(rows_b), y, names_b),
            "C": (np.array(rows_c), y, names_c),
        },
        hurst_df,
        ret,
    )


def print_hurst_statistics(hurst_df: pd.DataFrame) -> None:
    """Print descriptive statistics of the computed Hurst exponent."""
    print("\n" + "=" * 60)
    print("HURST EXPONENT STATISTICS")
    print("=" * 60)

    for col in ["hurst_168h", "hurst_336h", "hurst_720h"]:
        valid = hurst_df[col].dropna()
        if len(valid) == 0:
            print(f"  {col}: NO VALID VALUES")
            continue
        print(
            f"  {col}: N={len(valid)}, mean={valid.mean():.4f}, "
            f"std={valid.std():.4f}, min={valid.min():.4f}, "
            f"max={valid.max():.4f}"
        )

    # Regime distribution
    regime = hurst_df["hurst_regime"].dropna()
    if len(regime) > 0:
        print(f"\n  Regime distribution (N={len(regime)}):")
        for r, label in [
            (0, "Mean-reversion (H<0.47)"),
            (1, "Random walk (0.47-0.53)"),
            (2, "Momentum (H>0.53)"),
        ]:
            cnt = int((regime == r).sum())
            pct = cnt / len(regime) * 100
            print(f"    {r} ({label}): {cnt} ({pct:.1f}%)")

    # Trend
    trend = hurst_df["hurst_trend"].dropna()
    if len(trend) > 0:
        print(f"\n  hurst_trend: mean={trend.mean():.4f}, std={trend.std():.4f}")

    # Variability check
    h168 = hurst_df["hurst_168h"].dropna()
    if len(h168) > 0:
        cv = h168.std() / h168.mean() if h168.mean() != 0 else 0
        print(f"\n  Variability check (hurst_168h): CV={cv:.4f}")
        if h168.std() < 0.02:
            print("  WARNING: Very low variance — Hurst is nearly constant!")
            print("  This suggests the market is consistently random walk.")
        elif h168.std() < 0.05:
            print("  MODERATE variance — some regime variation detected.")
        else:
            print("  GOOD variance — clear regime variation.")
    print()


def _train_predict(name, xtr, ytr, xte):
    if name == "logreg":
        sc = StandardScaler()
        m = LogisticRegression(max_iter=1000, random_state=42)
        m.fit(sc.fit_transform(xtr), ytr)
        return m.predict_proba(sc.transform(xte))[:, 1]
    import lightgbm as lgb

    m = lgb.LGBMClassifier(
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
    m.fit(xtr, ytr)
    return m.predict_proba(xte)[:, 1]


def walk_forward(x, y, model, tw=240, test=168, step=168, mt=336):
    n = len(y)
    folds, at, ap = [], [], []
    fi, ts = 0, mt
    while ts + test <= n:
        s = max(0, ts - tw)
        xtr, ytr = x[s:ts], y[s:ts]
        xte, yte = x[ts : ts + test], y[ts : ts + test]
        if len(np.unique(ytr)) < 2:
            ts += step
            continue
        yp = _train_predict(model, xtr, ytr, xte)
        m = compute_all_metrics(yte, yp)
        folds.append(
            {
                "fold": fi,
                "train": len(ytr),
                "test": len(yte),
                "acc": m.accuracy,
                "auc": m.roc_auc,
                "brier": m.brier_score,
            }
        )
        at.append(yte)
        ap.append(yp)
        fi += 1
        ts += step
    if not folds:
        return {"folds": [], "agg": None, "n_folds": 0}
    agg = compute_all_metrics(np.concatenate(at), np.concatenate(ap))
    return {
        "folds": folds,
        "n_folds": len(folds),
        "agg": {
            "acc": agg.accuracy,
            "auc": agg.roc_auc,
            "brier": agg.brier_score,
            "logloss": agg.log_loss,
        },
    }


def main():
    configs, hurst_df, returns = load_data()

    # === Walk-forward evaluation ===
    results = {}
    for ck in ["A", "B", "C"]:
        results[ck] = {}
        x, y, names = configs[ck]
        print(f"\n{'#' * 60}")
        print(f"# Config {ck}: {len(names)} features")
        print(f"# {names}")
        print("#" * 60)
        for mn in ["logreg", "lightgbm"]:
            r = walk_forward(x, y, mn)
            results[ck][mn] = r
            print(f"\n  --- {mn.upper()} ---")
            if r["folds"]:
                for f in r["folds"]:
                    print(
                        f"  Fold {f['fold']:>2}: train={f['train']}, "
                        f"acc={f['acc']:.3f}, auc={f['auc']:.3f}"
                    )
                a = r["agg"]
                print(
                    f"  AGG: acc={a['acc']:.3f}, auc={a['auc']:.3f}, "
                    f"brier={a['brier']:.4f}, logloss={a['logloss']:.4f} "
                    f"({r['n_folds']} folds)"
                )
            else:
                print("  No folds completed.")

    # === Feature importance ===
    print(f"\n{'=' * 60}")
    print("FEATURE IMPORTANCE (LightGBM, full data)")
    print("=" * 60)
    import lightgbm as lgb

    for ck in ["A", "B"]:
        x, y, names = configs[ck]
        m = lgb.LGBMClassifier(
            n_estimators=200,
            learning_rate=0.05,
            num_leaves=31,
            min_child_samples=20,
            random_state=42,
            verbose=-1,
        )
        m.fit(x, y)
        imp = m.feature_importances_
        total = imp.sum() or 1.0
        si = sorted(zip(names, imp), key=lambda kv: kv[1], reverse=True)
        print(f"\n  Config {ck} ({len(names)} features):")
        for name, val in si:
            pct = val / total
            bar = "#" * int(pct * 100)
            print(f"    {name:<30} {pct:>6.3f}  {bar}")

    # === Summary ===
    print(f"\n\n{'=' * 70}")
    print("SUMMARY — H-013 (EXP-010)")
    print("=" * 70)
    print(f"\n  {'Cfg':<5} {'Model':<10} {'Acc':>7} {'AUC':>7} {'Brier':>7} {'Folds':>5}")
    print(f"  {'-' * 45}")
    best_auc, best_lbl = 0.0, ""
    for ck in ["A", "B", "C"]:
        for mn in ["logreg", "lightgbm"]:
            a = results[ck][mn].get("agg")
            if a:
                nf = results[ck][mn]["n_folds"]
                print(
                    f"  {ck:<5} {mn:<10} {a['acc']:>7.3f} {a['auc']:>7.3f} "
                    f"{a['brier']:>7.4f} {nf:>5}"
                )
                if a["auc"] > best_auc:
                    best_auc = a["auc"]
                    best_lbl = f"{ck}+{mn}"

    print("\n  Baseline: EXP-008 -> 50.7% acc, 0.513 AUC (49 folds)")
    print(f"  Best: {best_lbl} -> AUC {best_auc:.3f}")
    if best_auc > 0.53:
        print("  => SUCCESS: H-013 confirmed (AUC > 0.53)")
    elif best_auc > 0.52:
        print("  => MARGINAL: Weak signal (AUC 0.52-0.53)")
    else:
        print("  => REJECTED: H-013 refuted (AUC < 0.52)")
    print("\nDone.")


if __name__ == "__main__":
    main()
