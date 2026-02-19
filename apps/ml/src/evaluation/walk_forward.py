"""Walk-forward validation for time-series models."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from src.evaluation.metrics import MetricsSummary, compute_all_metrics
from src.models.base import BasePredictor


@dataclass
class FoldResult:
    """Result from a single walk-forward fold."""

    fold_idx: int
    train_size: int
    test_size: int
    metrics: MetricsSummary
    y_true: np.ndarray
    y_proba: np.ndarray


@dataclass
class WalkForwardResult:
    """Aggregated walk-forward validation results."""

    folds: list[FoldResult] = field(default_factory=list)
    aggregate_metrics: MetricsSummary | None = None
    n_folds: int = 0

    def compute_aggregate(self) -> None:
        """Compute aggregate metrics from all fold predictions."""
        if not self.folds:
            return
        all_true = np.concatenate([f.y_true for f in self.folds])
        all_proba = np.concatenate([f.y_proba for f in self.folds])
        self.aggregate_metrics = compute_all_metrics(all_true, all_proba)
        self.n_folds = len(self.folds)

    def summary_dict(self) -> dict:
        """Return a JSON-serializable summary."""
        agg = self.aggregate_metrics
        return {
            "n_folds": self.n_folds,
            "aggregate": {
                "accuracy": agg.accuracy,
                "brier_score": agg.brier_score,
                "log_loss": agg.log_loss,
                "roc_auc": agg.roc_auc,
            }
            if agg
            else None,
            "per_fold": [
                {
                    "fold": f.fold_idx,
                    "train_size": f.train_size,
                    "test_size": f.test_size,
                    "accuracy": f.metrics.accuracy,
                    "brier_score": f.metrics.brier_score,
                }
                for f in self.folds
            ],
        }


def walk_forward_validate(
    model_class: type[BasePredictor],
    X: np.ndarray,
    y: np.ndarray,
    feature_names: list[str] | None = None,
    train_window: int = 720,
    test_window: int = 168,
    step: int = 168,
    min_train_size: int = 336,
    model_kwargs: dict | None = None,
) -> WalkForwardResult:
    """Run walk-forward (expanding or sliding window) validation.

    Args:
        model_class: BasePredictor subclass to instantiate per fold.
        X: Full feature matrix, chronologically ordered.
        y: Full label array.
        feature_names: Feature names for the model.
        train_window: Max training window size (samples). 0 = expanding.
        test_window: Test window size per fold.
        step: How far to slide between folds.
        min_train_size: Minimum training samples required.
        model_kwargs: Extra kwargs passed to model_class().

    Returns:
        WalkForwardResult with per-fold and aggregate metrics.
    """
    model_kwargs = model_kwargs or {}
    result = WalkForwardResult()
    n = len(y)

    fold_idx = 0
    test_start = min_train_size

    while test_start + test_window <= n:
        # Define train/test split
        train_start = max(0, test_start - train_window) if train_window > 0 else 0

        train_end = test_start
        test_end = test_start + test_window

        X_train = X[train_start:train_end]
        y_train = y[train_start:train_end]
        X_test = X[test_start:test_end]
        y_test = y[test_start:test_end]

        # Need both classes in training data
        if len(np.unique(y_train)) < 2:
            test_start += step
            continue

        model = model_class(**model_kwargs)
        model.fit(X_train, y_train, feature_names=feature_names)
        y_proba = model.predict_proba(X_test)

        fold_metrics = compute_all_metrics(y_test, y_proba)
        result.folds.append(
            FoldResult(
                fold_idx=fold_idx,
                train_size=len(y_train),
                test_size=len(y_test),
                metrics=fold_metrics,
                y_true=y_test,
                y_proba=y_proba,
            )
        )

        fold_idx += 1
        test_start += step

    result.compute_aggregate()
    return result
