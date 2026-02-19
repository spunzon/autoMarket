"""Tests for ML models."""

import tempfile
from pathlib import Path

import numpy as np
import pytest

from src.models.base import BasePredictor
from src.models.bayesian_logistic import BayesianLogisticPredictor
from src.models.gradient_boost import GradientBoostPredictor

try:
    import lightgbm  # noqa: F401

    _lgb_available = True
except (ImportError, OSError):
    _lgb_available = False

requires_lgb = pytest.mark.skipif(not _lgb_available, reason="LightGBM not available")


def _make_synthetic_data(n=500, n_features=10, seed=42):
    """Generate linearly separable synthetic binary classification data."""
    rng = np.random.RandomState(seed)
    X = rng.randn(n, n_features)
    w = rng.randn(n_features)
    logits = X @ w
    proba = 1.0 / (1.0 + np.exp(-logits))
    y = (proba > 0.5).astype(int)
    names = [f"feature_{i}" for i in range(n_features)]
    return X, y, names


class TestBasePredictor:
    def test_cannot_instantiate(self):
        with pytest.raises(TypeError):
            BasePredictor()


@requires_lgb
class TestGradientBoostPredictor:
    def test_fit_predict(self):
        X, y, names = _make_synthetic_data()
        model = GradientBoostPredictor(n_estimators=10)
        model.fit(X, y, feature_names=names)

        proba = model.predict_proba(X)
        assert proba.shape == (len(X),)
        assert (proba >= 0).all() and (proba <= 1).all()

        preds = model.predict(X)
        assert set(np.unique(preds)).issubset({0, 1})

    def test_model_name(self):
        assert GradientBoostPredictor().model_name == "lightgbm"

    def test_feature_names(self):
        X, y, names = _make_synthetic_data()
        model = GradientBoostPredictor(n_estimators=10)
        model.fit(X, y, feature_names=names)
        assert model.feature_names == names

    def test_feature_importance(self):
        X, y, names = _make_synthetic_data()
        model = GradientBoostPredictor(n_estimators=10)
        model.fit(X, y, feature_names=names)
        importance = model.get_feature_importance()
        assert importance is not None
        assert len(importance) == len(names)
        assert abs(sum(importance.values()) - 1.0) < 0.01

    def test_save_load(self):
        X, y, names = _make_synthetic_data()
        model = GradientBoostPredictor(n_estimators=10)
        model.fit(X, y, feature_names=names)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "model.pkl"
            model.save(path)
            loaded = GradientBoostPredictor.load(path)
            np.testing.assert_array_almost_equal(model.predict_proba(X), loaded.predict_proba(X))

    def test_predict_before_fit_raises(self):
        model = GradientBoostPredictor()
        with pytest.raises(RuntimeError):
            model.predict_proba(np.zeros((5, 3)))

    def test_reasonable_accuracy_on_synthetic(self):
        X, y, names = _make_synthetic_data(n=1000)
        model = GradientBoostPredictor(n_estimators=50)
        model.fit(X[:800], y[:800], feature_names=names)
        preds = model.predict(X[800:])
        acc = np.mean(preds == y[800:])
        assert acc > 0.7, f"Expected >70% accuracy on synthetic data, got {acc:.2%}"


class TestBayesianLogisticPredictor:
    def test_fit_predict_sklearn_fallback(self):
        """Test with sklearn fallback (always works, no PyMC needed)."""
        X, y, names = _make_synthetic_data()
        model = BayesianLogisticPredictor(use_pymc=False)
        model.fit(X, y, feature_names=names)

        proba = model.predict_proba(X)
        assert proba.shape == (len(X),)
        assert (proba >= 0).all() and (proba <= 1).all()

    def test_model_name(self):
        assert BayesianLogisticPredictor().model_name == "bayesian_logistic"

    def test_save_load_sklearn(self):
        X, y, names = _make_synthetic_data()
        model = BayesianLogisticPredictor(use_pymc=False)
        model.fit(X, y, feature_names=names)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "model.pkl"
            model.save(path)
            loaded = BayesianLogisticPredictor.load(path)
            np.testing.assert_array_almost_equal(model.predict_proba(X), loaded.predict_proba(X))

    def test_predict_before_fit_raises(self):
        model = BayesianLogisticPredictor(use_pymc=False)
        with pytest.raises(RuntimeError):
            model.predict_proba(np.zeros((5, 3)))
