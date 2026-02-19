"""Bayesian Logistic Regression for calibrated probability estimates.

Primary: PyMC MCMC inference.
Fallback: sklearn LogisticRegression if PyMC is too slow or unavailable.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

import numpy as np

from src.models.base import BasePredictor

_PYMC_AVAILABLE = False
try:
    import pymc as pm  # noqa: F401

    _PYMC_AVAILABLE = True
except ImportError:
    pass


class BayesianLogisticPredictor(BasePredictor):
    """Bayesian logistic regression with automatic PyMC/sklearn fallback.

    When PyMC is available and use_pymc=True, fits via MCMC sampling
    (2000 draws, 1000 tune, 2 chains). Otherwise falls back to
    sklearn LogisticRegression with calibrated probabilities.
    """

    def __init__(
        self,
        use_pymc: bool = True,
        draws: int = 2000,
        tune: int = 1000,
        chains: int = 2,
        random_state: int = 42,
    ) -> None:
        self._use_pymc = use_pymc and _PYMC_AVAILABLE
        self._draws = draws
        self._tune = tune
        self._chains = chains
        self._random_state = random_state
        self._feature_names: list[str] = []
        self._trace = None  # PyMC trace
        self._sklearn_model: Any = None  # sklearn fallback
        self._backend = "none"

    @property
    def model_name(self) -> str:
        return "bayesian_logistic"

    @property
    def feature_names(self) -> list[str]:
        return self._feature_names

    def fit(self, X: np.ndarray, y: np.ndarray, feature_names: list[str] | None = None) -> None:
        self._feature_names = feature_names or [f"f{i}" for i in range(X.shape[1])]

        if self._use_pymc:
            try:
                self._fit_pymc(X, y)
                self._backend = "pymc"
                return
            except Exception:
                pass  # Fall through to sklearn

        self._fit_sklearn(X, y)
        self._backend = "sklearn"

    def _fit_pymc(self, X: np.ndarray, y: np.ndarray) -> None:
        import pymc as pm

        with pm.Model() as model:
            beta = pm.Normal("beta", mu=0, sigma=1, shape=X.shape[1])
            intercept = pm.Normal("intercept", mu=0, sigma=1)
            mu = pm.math.dot(X, beta) + intercept
            pm.Bernoulli("obs", logit_p=mu, observed=y)
            self._trace = pm.sample(
                draws=self._draws,
                tune=self._tune,
                chains=self._chains,
                random_seed=self._random_state,
                progressbar=False,
            )
        self._pymc_model = model

    def _fit_sklearn(self, X: np.ndarray, y: np.ndarray) -> None:
        from sklearn.linear_model import LogisticRegression

        self._sklearn_model = LogisticRegression(
            C=1.0,
            max_iter=1000,
            random_state=self._random_state,
            solver="lbfgs",
        )
        self._sklearn_model.fit(X, y)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if self._backend == "pymc" and self._trace is not None:
            return self._predict_pymc(X)
        if self._backend == "sklearn" and self._sklearn_model is not None:
            return np.asarray(self._sklearn_model.predict_proba(X)[:, 1])
        msg = "Model not fitted. Call fit() first."
        raise RuntimeError(msg)

    def _predict_pymc(self, X: np.ndarray) -> np.ndarray:
        import arviz as az

        posterior = az.extract(self._trace)
        beta = posterior["beta"].values  # (n_features, n_samples)
        intercept = posterior["intercept"].values  # (n_samples,)
        logits = X @ beta + intercept  # (n_obs, n_samples)
        proba = 1.0 / (1.0 + np.exp(-logits))
        return np.asarray(proba.mean(axis=1))

    def save(self, path: Path) -> None:
        if self._backend == "none":
            msg = "Cannot save unfitted model."
            raise RuntimeError(msg)
        path.parent.mkdir(parents=True, exist_ok=True)
        state = {
            "backend": self._backend,
            "feature_names": self._feature_names,
            "sklearn_model": self._sklearn_model,
            "trace": self._trace,
            "params": {
                "draws": self._draws,
                "tune": self._tune,
                "chains": self._chains,
                "random_state": self._random_state,
            },
        }
        with open(path, "wb") as f:
            pickle.dump(state, f)

    @classmethod
    def load(cls, path: Path) -> BayesianLogisticPredictor:
        with open(path, "rb") as f:
            state = pickle.load(f)
        params = state.get("params", {})
        pred = cls(
            draws=params.get("draws", 2000),
            tune=params.get("tune", 1000),
            chains=params.get("chains", 2),
            random_state=params.get("random_state", 42),
        )
        pred._backend = state["backend"]
        pred._feature_names = state["feature_names"]
        pred._sklearn_model = state.get("sklearn_model")
        pred._trace = state.get("trace")
        return pred
