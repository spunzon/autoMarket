"""Base model interface for all predictors."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np


class BasePredictor(ABC):
    """Abstract base class for BTC direction predictors.

    All models must:
    - Return P(up) as float in [0, 1] from predict_proba
    - Be serializable (save/load)
    - Store feature names used during training
    - Expose a model_name property
    """

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Unique identifier for this model type."""
        ...

    @property
    @abstractmethod
    def feature_names(self) -> list[str]:
        """Feature names used during training."""
        ...

    @abstractmethod
    def fit(self, X: np.ndarray, y: np.ndarray, feature_names: list[str] | None = None) -> None:
        """Train the model on labeled data.

        Args:
            X: Feature matrix (n_samples, n_features).
            y: Binary labels (0=down, 1=up).
            feature_names: Optional list of feature names matching X columns.
        """
        ...

    @abstractmethod
    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Return P(up) for each sample.

        Args:
            X: Feature matrix (n_samples, n_features).

        Returns:
            1-D array of probabilities in [0, 1].
        """
        ...

    def predict(self, X: np.ndarray) -> np.ndarray:
        """Binary predictions from probabilities (threshold 0.5)."""
        return (self.predict_proba(X) > 0.5).astype(int)

    @abstractmethod
    def save(self, path: Path) -> None:
        """Persist model to disk."""
        ...

    @classmethod
    @abstractmethod
    def load(cls, path: Path) -> BasePredictor:
        """Load model from disk."""
        ...

    def get_feature_importance(self) -> dict[str, float] | None:
        """Optional: return feature importance dict. None if not supported."""
        return None
