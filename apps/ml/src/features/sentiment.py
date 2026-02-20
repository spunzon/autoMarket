"""Sentiment features from Google Trends.

Google Trends data has daily granularity. Feature computation forward-fills
the latest daily value to all hours within that day.

Features:
  gt_interest       — latest daily interest (0-100)
  gt_interest_ma7   — 7-day moving average
  gt_interest_zscore — (latest - ma7) / std7; None if std=0 or <7 days
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig


def compute_sentiment_features(
    google_trends: pd.DataFrame | None,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute Google Trends sentiment features.

    Args:
        google_trends: DataFrame with columns (timestamp, interest).
                       Rows sorted ascending. Daily granularity.
        config: Feature configuration.

    Returns dict with gt_interest, gt_interest_ma7, gt_interest_zscore.
    """
    null_result: dict[str, float | None] = {
        "gt_interest": None,
        "gt_interest_ma7": None,
        "gt_interest_zscore": None,
    }

    if google_trends is None or google_trends.empty:
        return null_result

    interests = google_trends["interest"].values.astype(float)
    n = len(interests)

    result: dict[str, float | None] = {}
    result["gt_interest"] = float(interests[-1])

    if n >= 7:
        ma7 = float(np.mean(interests[-7:]))
        std7 = float(np.std(interests[-7:]))
        result["gt_interest_ma7"] = ma7
        result["gt_interest_zscore"] = (interests[-1] - ma7) / std7 if std7 > 0 else None
    else:
        result["gt_interest_ma7"] = float(np.mean(interests)) if n > 0 else None
        result["gt_interest_zscore"] = None

    return result
