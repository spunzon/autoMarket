"""LightGBM binary classifier for BTC direction prediction."""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

import numpy as np

from src.models.base import BasePredictor


class GradientBoostPredictor(BasePredictor):
    """LightGBM-based predictor for P(BTC up next hour).

    Default hyperparameters tuned for hourly crypto data:
    - n_estimators=200, learning_rate=0.05, max_depth=6
    - Moderate regularization to prevent overfitting on noisy data
    """

    def __init__(
        self,
        n_estimators: int = 200,
        learning_rate: float = 0.05,
        max_depth: int = 6,
        num_leaves: int = 31,
        min_child_samples: int = 20,
        subsample: float = 0.8,
        colsample_bytree: float = 0.8,
        random_state: int = 42,
        model_name_override: str | None = None,
    ) -> None:
        self._params: dict[str, Any] = {
            "n_estimators": n_estimators,
            "learning_rate": learning_rate,
            "max_depth": max_depth,
            "num_leaves": num_leaves,
            "min_child_samples": min_child_samples,
            "subsample": subsample,
            "colsample_bytree": colsample_bytree,
            "random_state": random_state,
        }
        self._model: Any = None
        self._feature_names: list[str] = []
        self._model_name_override = model_name_override

    @property
    def model_name(self) -> str:
        return self._model_name_override or "lightgbm"

    @property
    def feature_names(self) -> list[str]:
        return self._feature_names

    def fit(self, X: np.ndarray, y: np.ndarray, feature_names: list[str] | None = None) -> None:
        import lightgbm as lgb

        self._feature_names = feature_names or [f"f{i}" for i in range(X.shape[1])]
        self._model = lgb.LGBMClassifier(
            objective="binary",
            verbose=-1,
            **self._params,
        )
        self._model.fit(X, y)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if self._model is None:
            msg = "Model not fitted. Call fit() first."
            raise RuntimeError(msg)
        proba = self._model.predict_proba(X)
        # Column 1 = P(up)
        return np.asarray(proba[:, 1])

    def save(self, path: Path) -> None:
        if self._model is None:
            msg = "Cannot save unfitted model."
            raise RuntimeError(msg)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(
                {
                    "model": self._model,
                    "feature_names": self._feature_names,
                    "params": self._params,
                    "model_name_override": self._model_name_override,
                },
                f,
            )

    @classmethod
    def load(cls, path: Path) -> GradientBoostPredictor:
        with open(path, "rb") as f:
            state = pickle.load(f)
        pred = cls(model_name_override=state.get("model_name_override"))
        pred._model = state["model"]
        pred._feature_names = state["feature_names"]
        pred._params = state.get("params", pred._params)
        return pred

    def get_feature_importance(self) -> dict[str, float] | None:
        if self._model is None:
            return None
        importances = self._model.feature_importances_
        total = importances.sum() or 1.0
        return {
            name: float(imp / total)
            for name, imp in zip(self._feature_names, importances, strict=True)
        }
