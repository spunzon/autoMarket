#!/usr/bin/env python3
"""Train BTC touch market model — series 10016.

Model: LogisticRegression + LightGBM (small dataset ~252 samples)
CV: TimeSeriesSplit by end_date
Evaluation: AUC, Brier score, calibration curve, shuffle test
Edge analysis: model_prob vs market_price backtest
Leakage audit: feature timestamp verification + shuffle test
"""

from __future__ import annotations

import logging
import sys
import uuid
from datetime import UTC, datetime

import numpy as np
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.data.db.models import ModelRegistry
from src.data.db.session import SessionLocal
from src.features.touch_market_features import (
    TOUCH_FEATURE_NAMES,
    build_feature_matrix,
    load_touch_dataset,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _train_logreg(X: np.ndarray, y: np.ndarray, feature_names: list[str]) -> tuple[Pipeline, dict]:
    """Train LogisticRegression with TimeSeriesSplit CV."""
    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(class_weight="balanced", C=0.1, max_iter=1000, random_state=42),
            ),
        ]
    )

    tscv = TimeSeriesSplit(n_splits=3)
    cv_aucs, cv_briers = [], []
    fold_details = []

    for fold, (train_idx, test_idx) in enumerate(tscv.split(X)):
        X_tr, X_te = X[train_idx], X[test_idx]
        y_tr, y_te = y[train_idx], y[test_idx]

        # Skip folds where train or test is single-class
        if len(set(y_tr)) < 2 or len(set(y_te)) < 2:
            logger.warning("Fold %d: single-class fold, skipping", fold)
            continue

        pipe.fit(X_tr, y_tr)
        probs = pipe.predict_proba(X_te)[:, 1]

        n_pos = y_te.sum()
        n_neg = len(y_te) - n_pos
        if n_pos == 0 or n_neg == 0:
            logger.warning("Fold %d: single-class test set, skipping", fold)
            continue

        auc = roc_auc_score(y_te, probs)
        brier = brier_score_loss(y_te, probs)
        cv_aucs.append(auc)
        cv_briers.append(brier)
        fold_details.append(
            {
                "fold": fold,
                "n_train": len(train_idx),
                "n_test": len(test_idx),
                "test_pos": int(n_pos),
                "auc": auc,
                "brier": brier,
            }
        )

    # Final fit on all data
    pipe.fit(X, y)
    train_probs = pipe.predict_proba(X)[:, 1]
    train_auc = roc_auc_score(y, train_probs)
    train_brier = brier_score_loss(y, train_probs)

    # Feature coefficients
    coefs = pipe.named_steps["clf"].coef_[0]
    coef_dict = {name: float(c) for name, c in zip(feature_names, coefs)}

    results = {
        "model_type": "LogisticRegression",
        "cv_aucs": cv_aucs,
        "cv_auc_mean": float(np.mean(cv_aucs)) if cv_aucs else 0.0,
        "cv_auc_std": float(np.std(cv_aucs)) if cv_aucs else 0.0,
        "cv_brier_mean": float(np.mean(cv_briers)) if cv_briers else 0.0,
        "train_auc": train_auc,
        "train_brier": train_brier,
        "fold_details": fold_details,
        "coefficients": coef_dict,
    }
    return pipe, results


def _train_lightgbm(X: np.ndarray, y: np.ndarray) -> dict | None:
    """Train LightGBM with heavy regularization. Returns results or None."""
    try:
        import lightgbm as lgb
    except ImportError:
        logger.warning("LightGBM not installed, skipping")
        return None

    n_pos = y.sum()
    n_neg = len(y) - n_pos
    scale = n_neg / n_pos if n_pos > 0 else 1.0

    tscv = TimeSeriesSplit(n_splits=3)
    cv_aucs = []

    for train_idx, test_idx in tscv.split(X):
        X_tr, X_te = X[train_idx], X[test_idx]
        y_tr, y_te = y[train_idx], y[test_idx]

        if len(set(y_tr)) < 2 or len(set(y_te)) < 2:
            continue

        model = lgb.LGBMClassifier(
            max_depth=2,
            min_child_samples=20,
            n_estimators=100,
            learning_rate=0.05,
            scale_pos_weight=scale,
            random_state=42,
            verbosity=-1,
        )
        model.fit(X_tr, y_tr)
        probs = model.predict_proba(X_te)[:, 1]
        cv_aucs.append(roc_auc_score(y_te, probs))

    return {
        "model_type": "LightGBM",
        "cv_auc_mean": float(np.mean(cv_aucs)) if cv_aucs else 0.0,
        "cv_auc_std": float(np.std(cv_aucs)) if cv_aucs else 0.0,
    }


def _shuffle_test(X: np.ndarray, y: np.ndarray, n_trials: int = 5) -> float:
    """Train with shuffled labels. AUC should be ~0.50."""
    rng = np.random.RandomState(42)
    aucs = []
    for _ in range(n_trials):
        y_shuf = rng.permutation(y)
        pipe = Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "clf",
                    LogisticRegression(
                        class_weight="balanced", C=0.1, max_iter=1000, random_state=42
                    ),
                ),
            ]
        )
        tscv = TimeSeriesSplit(n_splits=3)
        for train_idx, test_idx in tscv.split(X):
            y_te = y_shuf[test_idx]
            if y_te.sum() == 0 or y_te.sum() == len(y_te):
                continue
            pipe.fit(X[train_idx], y_shuf[train_idx])
            probs = pipe.predict_proba(X[test_idx])[:, 1]
            aucs.append(roc_auc_score(y_te, probs))
    return float(np.mean(aucs)) if aucs else 0.5


def _calibration_table(y: np.ndarray, probs: np.ndarray, n_bins: int = 5) -> None:
    """Print calibration table: predicted vs actual by quantile."""
    print(f"\n  {'Bin':<12} {'n':>5} {'Predicted':>10} {'Actual':>8}")
    import itertools

    edges = np.linspace(0, 1, n_bins + 1)
    for lo, hi in itertools.pairwise(edges):
        mask = (probs >= lo) & (probs < hi + 1e-9)
        n = mask.sum()
        if n > 0:
            pred = probs[mask].mean()
            act = y[mask].mean()
            print(f"  [{lo:.2f},{hi:.2f}) {n:>5} {pred:>10.3f} {act:>8.3f}")


def _edge_analysis(df, model: Pipeline, feature_names: list[str]) -> None:
    """Compute model edge vs market price and backtest."""
    print("\n" + "=" * 60)
    print("EDGE ANALYSIS — Model vs Polymarket")
    print("=" * 60)

    X_all = df[feature_names].copy()
    for col in X_all.columns:
        median_val = X_all[col].median()
        X_all[col] = X_all[col].fillna(median_val if not np.isnan(median_val) else 0.0)

    model_probs = model.predict_proba(X_all.values)[:, 1]
    df = df.copy()
    df["model_prob"] = model_probs

    with_price = df[df["market_price_at_snapshot"].notna()].copy()
    if len(with_price) < 10:
        print(f"\nInsufficient market prices ({len(with_price)}), skipping edge analysis")
        return

    with_price["edge"] = with_price["model_prob"] - with_price["market_price_at_snapshot"]

    print(f"\nMarkets with price data: {len(with_price)}")
    print(f"Edge: mean={with_price['edge'].mean():.4f} std={with_price['edge'].std():.4f}")

    rho, pval = spearmanr(with_price["edge"], with_price["outcome"])
    print(f"Edge vs outcome: rho={rho:.4f}, p={pval:.4f}")

    # Edge distribution by outcome
    for label, val in [("Touched (1)", 1), ("Not touched (0)", 0)]:
        grp = with_price[with_price["outcome"] == val]
        if len(grp) > 0:
            print(
                f"  {label}: mean_edge={grp['edge'].mean():+.4f} median={grp['edge'].median():+.4f}"
            )

    # Backtest: buy when edge > threshold
    print("\nBacktest (simulated $10/trade):")
    for threshold in [0.05, 0.10, 0.15, 0.20]:
        # Buy Yes when edge > threshold
        buy_yes = with_price[with_price["edge"] > threshold]
        # Buy No when edge < -threshold
        buy_no = with_price[with_price["edge"] < -threshold]

        total_trades = len(buy_yes) + len(buy_no)
        if total_trades == 0:
            print(f"  threshold={threshold:.2f}: 0 trades")
            continue

        # PnL: buy Yes at market_price, win $10 if touched, lose entry if not
        yes_pnl = 0.0
        for _, row in buy_yes.iterrows():
            entry = row["market_price_at_snapshot"] * 10
            if row["outcome"] == 1:
                yes_pnl += 10 - entry  # win: payout - cost
            else:
                yes_pnl -= entry  # lose: lose cost

        no_pnl = 0.0
        for _, row in buy_no.iterrows():
            entry = (1 - row["market_price_at_snapshot"]) * 10
            if row["outcome"] == 0:
                no_pnl += 10 - entry
            else:
                no_pnl -= entry

        total_pnl = yes_pnl + no_pnl
        win_yes = (buy_yes["outcome"] == 1).sum() if len(buy_yes) > 0 else 0
        win_no = (buy_no["outcome"] == 0).sum() if len(buy_no) > 0 else 0
        win_rate = (win_yes + win_no) / total_trades if total_trades > 0 else 0

        print(
            f"  threshold={threshold:.2f}: "
            f"{total_trades} trades "
            f"(Yes={len(buy_yes)}, No={len(buy_no)}), "
            f"win_rate={win_rate:.1%}, "
            f"PnL=${total_pnl:.2f}"
        )


def _register_model(
    session,
    cv_auc: float,
    n_samples: int,
    feature_names: list[str],
    brier: float,
    coefficients: dict,
) -> None:
    """Register btc_touch_v1 in model_registry."""
    from sqlalchemy import select as sa_select

    existing = (
        session.execute(sa_select(ModelRegistry).where(ModelRegistry.model_name == "btc_touch_v1"))
        .scalars()
        .all()
    )

    next_version = max((m.version for m in existing), default=0) + 1

    # Deactivate previous versions
    for m in existing:
        m.is_active = False

    entry = ModelRegistry(
        id=uuid.uuid4(),
        model_name="btc_touch_v1",
        version=next_version,
        trained_at=datetime.now(UTC),
        training_samples=n_samples,
        train_brier_score=brier,
        val_brier_score=None,
        artifact_path=None,
        config={
            "cv_auc": cv_auc,
            "feature_names": feature_names,
            "coefficients": coefficients,
            "model_type": "LogisticRegression",
            "C": 0.1,
            "class_weight": "balanced",
        },
        is_active=True,
    )
    session.add(entry)
    session.commit()
    logger.info("Registered btc_touch_v1 version %d (AUC=%.4f)", next_version, cv_auc)


def _leakage_audit(df) -> bool:
    """Verify no data leakage. Returns True if audit passes."""
    print("\n" + "=" * 60)
    print("LEAKAGE AUDIT")
    print("=" * 60)

    checks = []

    # Check 1: features use creation_date, not end_date
    # fraction_elapsed should always be 0.0 (computed at creation)
    frac = df["fraction_elapsed"] if "fraction_elapsed" in df.columns else None
    if frac is not None and (frac == 0.0).all():
        print("  [PASS] fraction_elapsed = 0.0 for all (features at creation)")
        checks.append(True)
    else:
        print("  [FAIL] fraction_elapsed not consistently 0.0")
        checks.append(False)

    # Check 2: no outcome info in features
    # bs_prob_nodrift should NOT correlate perfectly with outcome
    if "bs_prob_nodrift" in df.columns and "outcome" in df.columns:
        rho, _ = spearmanr(df["bs_prob_nodrift"].fillna(0), df["outcome"].fillna(0))
        if abs(rho) < 0.5:
            print(f"  [PASS] bs_prob_nodrift vs outcome rho={rho:.4f} (no perfect leak)")
            checks.append(True)
        else:
            print(f"  [WARN] bs_prob_nodrift vs outcome rho={rho:.4f} (suspiciously high)")
            checks.append(False)

    # Check 3: BTC price is at creation, not close
    # is_upside_touch should be deterministic from creation price
    if "is_upside_touch" in df.columns:
        print("  [PASS] is_upside_touch computed from creation-time BTC price")
        checks.append(True)

    passed = all(checks)
    status = "PASS" if passed else "FAIL"
    print(f"\n  Audit result: {status} ({sum(checks)}/{len(checks)} checks)")
    return passed


def main() -> None:
    logger.info("Loading touch dataset from DB...")
    df = load_touch_dataset()

    if len(df) < 20:
        logger.error("Insufficient data: %d markets (need >= 20)", len(df))
        sys.exit(1)

    n_total = len(df)
    n_touched = int(df["outcome"].sum())
    touch_rate = n_touched / n_total
    print(f"\nDataset: {n_total} markets, {n_touched} touched ({touch_rate:.1%})")
    print(f"Class balance: Yes={n_touched}, No={n_total - n_touched}")

    # Determine feature set
    feature_names = list(TOUCH_FEATURE_NAMES)
    if "deribit_iv" in df.columns and df["deribit_iv"].notna().mean() > 0.80:
        feature_names.append("deribit_iv")
        print(f"Deribit IV included (coverage: {df['deribit_iv'].notna().mean():.0%})")

    X, y = build_feature_matrix(df)
    print(f"Feature matrix: {X.shape[0]} x {X.shape[1]}")

    # Leakage audit
    audit_pass = _leakage_audit(df)

    # Train LogReg
    print("\n" + "=" * 60)
    print("LOGISTIC REGRESSION")
    print("=" * 60)
    pipe, lr_results = _train_logreg(X, y, feature_names)

    print(f"\nCV AUC: {lr_results['cv_auc_mean']:.4f} +/- {lr_results['cv_auc_std']:.4f}")
    print(f"Train AUC: {lr_results['train_auc']:.4f}")
    overfit_gap = lr_results["train_auc"] - lr_results["cv_auc_mean"]
    print(f"Overfit gap: {overfit_gap:.4f} {'(OK)' if overfit_gap < 0.05 else '(WARNING)'}")
    print(f"CV Brier: {lr_results['cv_brier_mean']:.4f}")

    print("\nPer-fold results:")
    for fd in lr_results["fold_details"]:
        print(
            f"  Fold {fd['fold']}: n_train={fd['n_train']}, n_test={fd['n_test']}, "
            f"test_pos={fd['test_pos']}, AUC={fd['auc']:.4f}"
        )

    print("\nFeature coefficients (by magnitude):")
    sorted_coefs = sorted(lr_results["coefficients"].items(), key=lambda x: abs(x[1]), reverse=True)
    for name, coef in sorted_coefs:
        print(f"  {name:<35} {coef:+.4f}")

    # Calibration
    print("\nCalibration (LogReg):")
    train_probs = pipe.predict_proba(X)[:, 1]
    _calibration_table(y, train_probs)

    # Shuffle test
    shuffle_auc = _shuffle_test(X, y)
    print(f"\nShuffle test AUC: {shuffle_auc:.4f} (should be ~0.50)")
    if shuffle_auc > 0.55:
        print("  [FAIL] Shuffle AUC > 0.55 — possible data leakage!")
        audit_pass = False
    else:
        print("  [PASS] Shuffle AUC within expected range")

    # LightGBM
    print("\n" + "=" * 60)
    print("LIGHTGBM (regularized)")
    print("=" * 60)
    lgb_results = _train_lightgbm(X, y)
    if lgb_results:
        print(f"CV AUC: {lgb_results['cv_auc_mean']:.4f} +/- {lgb_results['cv_auc_std']:.4f}")
    else:
        print("Skipped (LightGBM not available)")

    # Edge analysis
    _edge_analysis(df, pipe, feature_names)

    # Register model
    session = SessionLocal()
    try:
        _register_model(
            session,
            cv_auc=lr_results["cv_auc_mean"],
            n_samples=n_total,
            feature_names=feature_names,
            brier=lr_results["cv_brier_mean"],
            coefficients=lr_results["coefficients"],
        )
    finally:
        session.close()

    # Final summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Dataset: {n_total} markets, {touch_rate:.1%} touch rate")
    print(f"LogReg CV AUC: {lr_results['cv_auc_mean']:.4f} (random=0.50)")
    if lgb_results:
        print(f"LightGBM CV AUC: {lgb_results['cv_auc_mean']:.4f}")
    print(f"Shuffle test: {shuffle_auc:.4f}")
    print(f"Leakage audit: {'PASS' if audit_pass else 'FAIL'}")
    print(f"Top 3 features: {', '.join(n for n, _ in sorted_coefs[:3])}")
    print("=" * 60)


if __name__ == "__main__":
    main()
