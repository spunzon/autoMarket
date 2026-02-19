"""Tests for evaluation metrics and walk-forward validation."""

import numpy as np

from src.evaluation.metrics import (
    accuracy,
    brier_score,
    calibration_curve,
    compute_all_metrics,
    edge_analysis,
    log_loss,
    roc_auc,
    simulate_profit,
)
from src.evaluation.walk_forward import walk_forward_validate
from src.models.bayesian_logistic import BayesianLogisticPredictor


class TestMetrics:
    def test_accuracy_perfect(self):
        y_true = np.array([0, 1, 0, 1])
        y_pred = np.array([0, 1, 0, 1])
        assert accuracy(y_true, y_pred) == 1.0

    def test_accuracy_half(self):
        y_true = np.array([0, 1, 0, 1])
        y_pred = np.array([1, 0, 1, 0])
        assert accuracy(y_true, y_pred) == 0.0

    def test_brier_score_perfect(self):
        y_true = np.array([0, 1, 0, 1])
        y_proba = np.array([0.0, 1.0, 0.0, 1.0])
        assert brier_score(y_true, y_proba) == 0.0

    def test_brier_score_worst(self):
        y_true = np.array([0, 1])
        y_proba = np.array([1.0, 0.0])
        assert brier_score(y_true, y_proba) == 1.0

    def test_log_loss_perfect(self):
        y_true = np.array([0, 1])
        y_proba = np.array([0.0, 1.0])
        # Should be very close to 0 (eps clipping prevents exactly 0)
        assert log_loss(y_true, y_proba) < 0.001

    def test_roc_auc_perfect(self):
        y_true = np.array([0, 0, 1, 1])
        y_proba = np.array([0.1, 0.2, 0.8, 0.9])
        assert roc_auc(y_true, y_proba) == 1.0

    def test_roc_auc_single_class(self):
        y_true = np.array([1, 1, 1])
        y_proba = np.array([0.5, 0.6, 0.7])
        assert roc_auc(y_true, y_proba) == 0.5

    def test_calibration_curve(self):
        rng = np.random.RandomState(42)
        y_proba = rng.rand(1000)
        y_true = (rng.rand(1000) < y_proba).astype(int)
        bins = calibration_curve(y_true, y_proba, n_bins=5)
        assert len(bins) > 0
        assert all(0 <= b.predicted_mean <= 1 for b in bins)
        assert all(0 <= b.actual_mean <= 1 for b in bins)

    def test_compute_all_metrics(self):
        y_true = np.array([0, 0, 1, 1])
        y_proba = np.array([0.2, 0.3, 0.7, 0.8])
        summary = compute_all_metrics(y_true, y_proba)
        assert 0 <= summary.accuracy <= 1
        assert 0 <= summary.brier_score <= 1
        assert summary.log_loss > 0
        assert 0 <= summary.roc_auc <= 1


class TestEdgeAnalysis:
    def test_positive_edge(self):
        y_proba = np.array([0.6, 0.7, 0.55])
        market = np.array([0.5, 0.5, 0.5])
        result = edge_analysis(y_proba, market)
        assert result.mean_edge > 0
        assert result.pct_positive_edge == 1.0

    def test_mixed_edge(self):
        y_proba = np.array([0.6, 0.4])
        market = np.array([0.5, 0.5])
        result = edge_analysis(y_proba, market)
        assert result.pct_positive_edge == 0.5


class TestProfitSimulation:
    def test_perfect_model_profits(self):
        y_true = np.array([1, 1, 1, 1, 1])
        y_proba = np.array([0.9, 0.9, 0.9, 0.9, 0.9])
        market = np.array([0.5, 0.5, 0.5, 0.5, 0.5])
        result = simulate_profit(y_true, y_proba, market, kelly_fraction=0.25)
        assert result.total_return > 0
        assert result.n_bets > 0
        assert result.win_rate == 1.0

    def test_no_edge_no_bets(self):
        y_true = np.array([1, 0])
        y_proba = np.array([0.5, 0.5])
        market = np.array([0.5, 0.5])
        result = simulate_profit(y_true, y_proba, market)
        assert result.n_bets == 0


class TestWalkForward:
    def test_basic_walk_forward(self):
        rng = np.random.RandomState(42)
        n = 1000
        n_features = 5
        X = rng.randn(n, n_features)
        w = rng.randn(n_features)
        y = (X @ w > 0).astype(int)

        result = walk_forward_validate(
            model_class=BayesianLogisticPredictor,
            X=X,
            y=y,
            feature_names=[f"f{i}" for i in range(n_features)],
            train_window=300,
            test_window=100,
            step=100,
            min_train_size=200,
            model_kwargs={"use_pymc": False},
        )

        assert result.n_folds > 0
        assert result.aggregate_metrics is not None
        assert 0 <= result.aggregate_metrics.accuracy <= 1

    def test_too_small_data_no_folds(self):
        X = np.random.randn(10, 3)
        y = np.array([0, 1, 0, 1, 0, 1, 0, 1, 0, 1])
        result = walk_forward_validate(
            model_class=BayesianLogisticPredictor,
            X=X,
            y=y,
            train_window=100,
            test_window=50,
            min_train_size=100,
            model_kwargs={"use_pymc": False},
        )
        assert result.n_folds == 0

    def test_summary_dict(self):
        rng = np.random.RandomState(42)
        X = rng.randn(500, 5)
        y = (X[:, 0] > 0).astype(int)
        result = walk_forward_validate(
            model_class=BayesianLogisticPredictor,
            X=X,
            y=y,
            train_window=200,
            test_window=50,
            step=50,
            min_train_size=100,
            model_kwargs={"use_pymc": False},
        )
        summary = result.summary_dict()
        assert "n_folds" in summary
        assert "aggregate" in summary
        assert "per_fold" in summary
