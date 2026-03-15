"""Logistic Regression with polynomial interaction features (sm5_logreg_poly)."""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from src.models.base import BasePredictor


class LogRegPolyPredictor(BasePredictor):
    """LogReg with PolynomialFeatures(degree=2, interaction_only=True).

    Captures feature interactions without manually specifying them.
    Uses StandardScaler before poly expansion, then another scaler before LogReg.
    """

    def __init__(
        self,
        model_name_override: str | None = None,
        C: float = 1.0,
        degree: int = 2,
    ) -> None:
        self._model_name_override = model_name_override
        self._C = C
        self._degree = degree
        self._pipeline: Pipeline | None = None
        self._feature_names: list[str] = []

    @property
    def model_name(self) -> str:
        return self._model_name_override or "logreg_poly"

    @property
    def feature_names(self) -> list[str]:
        return self._feature_names

    def fit(self, X: np.ndarray, y: np.ndarray, feature_names: list[str] | None = None) -> None:
        self._feature_names = feature_names or [f"f{i}" for i in range(X.shape[1])]
        self._pipeline = Pipeline(
            [
                ("scaler1", StandardScaler()),
                (
                    "poly",
                    PolynomialFeatures(
                        degree=self._degree,
                        interaction_only=True,
                        include_bias=False,
                    ),
                ),
                ("scaler2", StandardScaler()),
                ("clf", LogisticRegression(max_iter=2000, C=self._C, random_state=42)),
            ]
        )
        self._pipeline.fit(X, y)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if self._pipeline is None:
            raise RuntimeError("Model not fitted")
        return np.asarray(self._pipeline.predict_proba(X)[:, 1])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(
                {
                    "pipeline": self._pipeline,
                    "feature_names": self._feature_names,
                    "model_name_override": self._model_name_override,
                    "C": self._C,
                    "degree": self._degree,
                },
                f,
            )

    @classmethod
    def load(cls, path: Path) -> LogRegPolyPredictor:
        with open(path, "rb") as f:
            data = pickle.load(f)
        obj = cls(
            model_name_override=data.get("model_name_override"),
            C=data.get("C", 1.0),
            degree=data.get("degree", 2),
        )
        obj._pipeline = data["pipeline"]
        obj._feature_names = data["feature_names"]
        return obj

    def get_feature_importance(self) -> dict[str, float] | None:
        """Return importance of original features (sum of coefficients involving each)."""
        if self._pipeline is None:
            return None
        clf = self._pipeline.named_steps["clf"]
        poly = self._pipeline.named_steps["poly"]
        coefs = np.abs(clf.coef_[0])
        # Map poly feature names back to original features
        poly_names = poly.get_feature_names_out(self._feature_names)
        importance: dict[str, float] = {f: 0.0 for f in self._feature_names}
        for pname, c in zip(poly_names, coefs, strict=False):
            for orig in self._feature_names:
                if orig in pname:
                    importance[orig] += c
        total = sum(importance.values()) or 1.0
        return {k: v / total for k, v in importance.items()}
