"""Feature pipeline: orchestrates feature computation and normalization."""

from __future__ import annotations

import pickle
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler

from src.features.config import FeatureConfig
from src.features.cross_asset import compute_cross_asset_features
from src.features.derivatives import compute_derivatives_features
from src.features.macro import compute_macro_features
from src.features.polymarket_features import compute_polymarket_features
from src.features.price import compute_price_features
from src.features.regime import compute_regime_features
from src.features.sentiment import compute_sentiment_features
from src.features.temporal import compute_temporal_features
from src.features.volume import compute_volume_features


class FeaturePipeline:
    """Orchestrates feature computation across all groups + optional normalization.

    Usage:
        pipe = FeaturePipeline()
        features = pipe.compute_features_for_hour(ts, klines_1h, klines_5m, funding)
        # For training:
        pipe.fit(list_of_feature_dicts)
        normalized = pipe.transform(features)
    """

    def __init__(self, config: FeatureConfig | None = None) -> None:
        self.config = config or FeatureConfig()
        self._scaler: RobustScaler | None = None
        self._feature_names: list[str] | None = None

    def compute_features_for_hour(
        self,
        timestamp: datetime,
        klines_1h: pd.DataFrame,
        klines_5m: pd.DataFrame,
        funding_rates: pd.DataFrame,
        polymarket_data: pd.DataFrame | None = None,
        eth_klines_1h: pd.DataFrame | None = None,
        macro_klines: dict[str, pd.DataFrame] | None = None,
        google_trends: pd.DataFrame | None = None,
        open_interest: pd.DataFrame | None = None,
        liquidations: pd.DataFrame | None = None,
    ) -> dict[str, float | None]:
        """Compute all raw features for a single hourly timestamp."""
        result: dict[str, float | None] = {}

        price_features = compute_price_features(klines_1h, klines_5m, self.config)
        result.update(price_features)
        result.update(compute_volume_features(klines_1h, funding_rates, self.config))
        result.update(compute_temporal_features(timestamp))
        result.update(compute_regime_features(klines_1h, self.config))

        if self.config.include_polymarket:
            result.update(compute_polymarket_features(polymarket_data, self.config))

        if self.config.include_cross_asset:
            btc_ret_1h = price_features.get("return_1h")
            result.update(compute_cross_asset_features(eth_klines_1h, btc_ret_1h, self.config))

        if self.config.include_macro:
            result.update(compute_macro_features(macro_klines, self.config))

        if self.config.include_sentiment:
            result.update(compute_sentiment_features(google_trends, self.config))

        if self.config.include_derivatives:
            result.update(
                compute_derivatives_features(open_interest, liquidations, timestamp, self.config)
            )

        return result

    def fit(self, feature_dicts: list[dict]) -> FeaturePipeline:
        """Fit RobustScaler on a list of raw feature dicts.

        None values are filled with the per-feature median before fitting.
        """
        if not feature_dicts:
            msg = "Cannot fit on empty data"
            raise ValueError(msg)

        df = pd.DataFrame(feature_dicts)
        self._feature_names = sorted(df.columns.tolist())
        df = df[self._feature_names]

        # Fill None/NaN with column median for fitting
        df = df.apply(pd.to_numeric, errors="coerce")
        medians = df.median()
        df = df.fillna(medians)
        # Fallback: features that are all-None have NaN median → fill with 0
        df = df.fillna(0.0)

        self._scaler = RobustScaler()
        self._scaler.fit(df.values)

        return self

    def transform(self, feature_dict: dict) -> dict[str, float]:
        """Normalize a single feature dict using the fitted scaler.

        None values are replaced with 0.0 after scaling.
        Raises RuntimeError if fit() has not been called.
        """
        if self._scaler is None or self._feature_names is None:
            msg = "Pipeline not fitted. Call fit() first."
            raise RuntimeError(msg)

        values = []
        for name in self._feature_names:
            val = feature_dict.get(name)
            if val is None or (isinstance(val, float) and np.isnan(val)):
                values.append(0.0)
            else:
                values.append(float(val))

        arr = np.array([values])
        scaled = self._scaler.transform(arr)[0]

        return {name: float(scaled[i]) for i, name in enumerate(self._feature_names)}

    def serialize(self) -> bytes:
        """Serialize pipeline state (config + scaler) to bytes via pickle."""
        return pickle.dumps(
            {
                "config": self.config,
                "scaler": self._scaler,
                "feature_names": self._feature_names,
            }
        )

    @staticmethod
    def deserialize(data: bytes) -> FeaturePipeline:
        """Restore a FeaturePipeline from serialized bytes."""
        state = pickle.loads(data)
        pipe = FeaturePipeline(config=state["config"])
        pipe._scaler = state["scaler"]
        pipe._feature_names = state["feature_names"]
        return pipe
