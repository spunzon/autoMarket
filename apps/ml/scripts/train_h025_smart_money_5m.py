#!/usr/bin/env python
"""H-025: Smart Money 5m Polymarket BTC Prediction (EXP-017).

Tests whether the positioning of holders in Polymarket 5-minute BTC
markets, weighted by their historical PnL, predicts the market outcome
(Up/Down).

Key insight: This is MARKET PARTICIPANT POSITIONING data — it reflects
what real-money traders are betting on, not derived from price action.

Data: ~288 resolved 5m markets/day (series_id=10684).
Features (21):
  Holder (8): count, up_concentration, whale_lean, pnl_weighted_lean,
              verified_lean, avg_pnl_up/down, pnl_divergence
  Market (3): up_price, spread, volume
  Evolution (3): price_momentum, conviction_change, holder_velocity
  BTC context (5): btc_return_5m/15m/1h, volatility_5m, volume_ratio
  Temporal (2): hour_sin, hour_cos

Walk-forward: 864 train (~3d) / 288 test (~1d) / step 288
  With 7 days → ~4 folds. With 14 days → ~11 folds.

Configs:
  A: Smart money only (holder + market)       → 11 features
  B: A + BTC context                          → 16 features
  C: B + evolution + temporal (full model)    → 21 features

Models: LightGBM + LogReg

Success: AUC > 0.55
Marginal: AUC 0.52-0.55
Reject: AUC < 0.52

Usage: docker compose exec ml-api python scripts/train_h025_smart_money_5m.py
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from src.evaluation.metrics import compute_all_metrics
from src.features.smart_money_5m import FEATURE_NAMES
from src.features.smart_money_5m_loader import (
    build_feature_matrix,
    load_btc_klines_5m,
    load_resolved_markets_batch,
)

# Feature subsets by config
_HOLDER_MARKET = [n for n in FEATURE_NAMES if n.startswith(("sm5_holder", "sm5_up_", "sm5_whale",
    "sm5_pnl_", "sm5_verified", "sm5_avg_pnl", "sm5_spread", "sm5_volume"))]  # fmt: skip
_BTC_CONTEXT = [n for n in FEATURE_NAMES if "btc_" in n]
_EVOLUTION = [n for n in FEATURE_NAMES if n in (
    "sm5_price_momentum", "sm5_conviction_change", "sm5_holder_velocity")]  # fmt: skip
_TEMPORAL = [n for n in FEATURE_NAMES if n in ("sm5_hour_sin", "sm5_hour_cos")]

CONFIG_A = _HOLDER_MARKET
CONFIG_B = CONFIG_A + _BTC_CONTEXT
CONFIG_C = CONFIG_B + _EVOLUTION + _TEMPORAL


def _get_feature_indices(names: list[str], actual_names: list[str]) -> list[int]:
    """Map feature names to column indices in the actual matrix (may differ from FEATURE_NAMES)."""
    return [actual_names.index(n) for n in names if n in actual_names]


def _train_predict(
    model_name: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
) -> np.ndarray:
    """Train model and return P(up) on test set."""
    if model_name == "logreg":
        scaler = StandardScaler()
        xtr = scaler.fit_transform(X_train)
        xte = scaler.transform(X_test)
        model = LogisticRegression(max_iter=1000, random_state=42)
        model.fit(xtr, y_train)
        return model.predict_proba(xte)[:, 1]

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
        model.fit(X_train, y_train)
        return model.predict_proba(X_test)[:, 1]

    msg = f"Unknown model: {model_name}"
    raise ValueError(msg)


def walk_forward(
    X: np.ndarray,
    y: np.ndarray,
    model_name: str,
    train_window: int = 864,
    test_window: int = 288,
    step: int = 288,
    min_train: int = 864,
) -> dict:
    """Walk-forward validation for 5m markets."""
    n = len(y)
    folds, all_true, all_proba = [], [], []
    fold_idx = 0
    test_start = min_train

    while test_start + test_window <= n:
        tr_start = max(0, test_start - train_window)
        xtr = X[tr_start:test_start]
        ytr = y[tr_start:test_start]
        xte = X[test_start : test_start + test_window]
        yte = y[test_start : test_start + test_window]

        if len(np.unique(ytr)) < 2:
            test_start += step
            continue

        y_proba = _train_predict(model_name, xtr, ytr, xte)
        m = compute_all_metrics(yte, y_proba)
        folds.append(
            {
                "fold": fold_idx,
                "train": len(ytr),
                "test": len(yte),
                "acc": m.accuracy,
                "auc": m.roc_auc,
                "brier": m.brier_score,
            }
        )
        all_true.append(yte)
        all_proba.append(y_proba)
        fold_idx += 1
        test_start += step

    if not folds:
        return {"folds": [], "agg": None, "n_folds": 0}

    agg = compute_all_metrics(np.concatenate(all_true), np.concatenate(all_proba))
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


def get_feature_importance(
    X: np.ndarray,
    y: np.ndarray,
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
    model.fit(X, y)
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


def print_feature_statistics(X: np.ndarray, names: list[str]) -> None:
    """Print descriptive statistics of features."""
    print(f"\n{'=' * 70}")
    print("SMART MONEY 5M FEATURE STATISTICS")
    print(f"{'=' * 70}")
    header = f"{'Feature':<28} {'Mean':>8} {'Std':>8} {'Min':>8} {'Max':>8}"
    print(header)
    print("-" * len(header))

    for j, name in enumerate(names):
        col = X[:, j]
        print(
            f"{name:<28} {col.mean():>8.4f} {col.std():>8.4f} {col.min():>8.4f} {col.max():>8.4f}"
        )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="H-025 Smart Money 5m experiment")
    parser.add_argument(
        "--early",
        action="store_true",
        help="Early validation mode: smaller walk-forward windows (150/50/50)",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    early = args.early

    # Walk-forward params
    if early:
        wf_train, wf_test, wf_step, wf_min = 150, 50, 50, 150
        min_samples = 50
    else:
        wf_train, wf_test, wf_step, wf_min = 864, 288, 288, 864
        min_samples = 864 + 288

    mode_label = "EARLY VALIDATION" if early else "FULL EXPERIMENT"
    print("=" * 70)
    print(f"H-025 / EXP-017: Smart Money 5m Polymarket BTC [{mode_label}]")
    print("=" * 70)
    print("\nThis experiment tests whether Polymarket holder positioning")
    print("in 5-minute BTC markets predicts the outcome (Up/Down).")
    print(f"Walk-forward: {wf_train}/{wf_test}/{wf_step}")
    if early:
        print("** EARLY MODE: results NOT statistically meaningful — pipeline validation only **")
    print()

    # ---- Load data ----
    print("Loading resolved 5m markets...")
    bundles = load_resolved_markets_batch()
    if len(bundles) < 10:
        print(f"\nERROR: Only {len(bundles)} resolved markets found.")
        print("Data collection started 2026-02-25. Try again later.")
        sys.exit(1)

    print(f"Loaded {len(bundles)} resolved markets")
    first_dt = bundles[0].end_date
    last_dt = bundles[-1].end_date
    days = (last_dt - first_dt).total_seconds() / 86400
    print(f"Date range: {first_dt:%Y-%m-%d %H:%M} → {last_dt:%Y-%m-%d %H:%M} ({days:.1f} days)")

    # Load BTC klines with margin for lookback
    print("\nLoading BTC 5m klines...")
    klines = load_btc_klines_5m(
        first_dt - timedelta(hours=2),
        last_dt + timedelta(minutes=5),
    )
    print(f"Loaded {len(klines)} klines")

    # ---- Build feature matrix ----
    print("\nBuilding feature matrix...")
    X, y, feature_names = build_feature_matrix(bundles, klines)
    print(f"Feature matrix: {X.shape[0]} samples × {X.shape[1]} features")

    if len(y) < min_samples:
        print(f"\nERROR: Only {len(y)} usable samples. Need >= {min_samples} for 1 fold.")
        sys.exit(1)

    n_up = int(y.sum())
    print(f"Target: {n_up} up ({n_up / len(y) * 100:.1f}%) / {len(y) - n_up} down")

    # ---- Feature statistics ----
    print_feature_statistics(X, feature_names)

    # ---- Correlation with target ----
    print(f"\n{'Feature':<28} {'Corr w/ target':>15}")
    print("-" * 45)
    for j, name in enumerate(feature_names):
        col = X[:, j]
        if col.std() > 0:
            corr = np.corrcoef(col, y)[0, 1]
        else:
            corr = 0.0
        marker = " **" if abs(corr) > 0.03 else ""
        print(f"{name:<28} {corr:>+15.4f}{marker}")

    # ---- Experiment configs ----
    models = ["logreg", "lightgbm"]
    configs = {
        "A_smart_money": (CONFIG_A, _get_feature_indices(CONFIG_A, feature_names)),
        "B_plus_btc": (CONFIG_B, _get_feature_indices(CONFIG_B, feature_names)),
        "C_full": (CONFIG_C, _get_feature_indices(CONFIG_C, feature_names)),
    }

    results: dict[str, dict[str, dict]] = {}

    for cfg_name, (cfg_names, cfg_idx) in configs.items():
        results[cfg_name] = {}
        X_cfg = X[:, cfg_idx]
        print(f"\n\n{'#' * 60}")
        print(f"# CONFIG {cfg_name}: {len(cfg_names)} features")
        print(f"# walk-forward: {wf_train} train / {wf_test} test / step {wf_step}")
        print(f"{'#' * 60}")

        for m in models:
            r = walk_forward(X_cfg, y, m, wf_train, wf_test, wf_step, wf_min)
            results[cfg_name][m] = r
            print_results(f"{m.upper()} - {cfg_name}", r)

    # ---- Feature importance ----
    print(f"\n\n{'=' * 70}")
    print("FEATURE IMPORTANCE (LightGBM, full data)")
    print(f"{'=' * 70}")

    for cfg_name, (cfg_names, cfg_idx) in configs.items():
        X_cfg = X[:, cfg_idx]
        if len(np.unique(y)) < 2:
            continue
        # Use only names that survived the anti-leakage filter
        clean_cfg_names = [n for n in cfg_names if n in feature_names]
        imp = get_feature_importance(X_cfg, y, clean_cfg_names)
        sorted_imp = sorted(imp.items(), key=lambda kv: kv[1], reverse=True)
        print(f"\n  --- {cfg_name} ({len(clean_cfg_names)} features) ---")
        for name, val in sorted_imp:
            print(f"  {name:<28} {val:>7.1%}")

    # ---- Summary ----
    print(f"\n\n{'=' * 70}")
    print("SUMMARY: H-025 / EXP-017")
    print(f"{'=' * 70}")
    print(
        f"\n{'Config':<18} {'Model':>10} {'Acc':>7} {'AUC':>7} "
        f"{'Brier':>7} {'LogLoss':>8} {'Folds':>6}"
    )
    print("-" * 65)

    for cfg_name in configs:
        for m in models:
            a = results[cfg_name][m].get("agg")
            if a:
                print(
                    f"{cfg_name:<18} {m:>10} {a['acc']:>7.3f} {a['auc']:>7.3f} "
                    f"{a['brier']:>7.4f} {a['logloss']:>8.4f} "
                    f"{results[cfg_name][m]['n_folds']:>6}"
                )

    print(f"\n{'Baseline':<18} {'(random)':>10} {'0.500':>7} {'0.500':>7}")

    # ---- Per-fold stability ----
    print("\n\nPer-fold AUC stability:")
    for cfg_name in configs:
        for m in models:
            folds = results[cfg_name][m].get("folds", [])
            if folds:
                aucs = [f["auc"] for f in folds]
                print(
                    f"  {cfg_name:<18} {m:>10}: "
                    f"mean={np.mean(aucs):.3f}, std={np.std(aucs):.3f}, "
                    f"min={np.min(aucs):.3f}, max={np.max(aucs):.3f}"
                )

    # ---- Verdict ----
    best_auc = 0.0
    best_cfg = ""
    best_model = ""
    for cfg_name in configs:
        for m in models:
            a = results[cfg_name][m].get("agg")
            if a and a["auc"] > best_auc:
                best_auc = a["auc"]
                best_cfg = cfg_name
                best_model = m

    print(f"\n\nBest AUC: {best_auc:.3f} ({best_cfg} + {best_model})")
    print("Success threshold: AUC > 0.55")
    print("Marginal threshold: AUC 0.52-0.55")
    print("Reject threshold: AUC < 0.52")

    if best_auc > 0.55:
        print("\n=> SUCCESS: Smart money 5m positioning shows predictive signal!")
        print("   Recommend: build inference pipeline for paper trading")
    elif best_auc > 0.52:
        print("\n=> MARGINAL: Weak signal detected but below success threshold")
        print("   Recommend: continue capturing data, re-evaluate at 14+ days")
    else:
        print("\n=> REFUTED: No predictive signal from smart money 5m positioning")
        print("   Holder positioning does not predict BTC 5m direction")

    print(f"\n** Dataset: {len(y)} samples, {days:.1f} days **")
    if best_cfg and best_model:
        print(f"** Walk-forward: {results[best_cfg][best_model]['n_folds']} folds **")
    print("** Re-evaluate with 14+ days for robust validation. **")
    print("\nDone.")


if __name__ == "__main__":
    main()
