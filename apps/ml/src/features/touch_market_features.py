"""Feature matrix builder for BTC touch market model (series 10016).

Loads enriched data from btc_touch_markets and builds a feature matrix
suitable for training LogReg / LightGBM models.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import select

from src.data.db.models_touch import BtcTouchMarket
from src.data.db.session import SessionLocal

TOUCH_FEATURE_NAMES: list[str] = [
    "abs_distance_pct",
    "is_upside_touch",
    "days_remaining",
    "vol_7d",
    "vol_30d",
    "vol_ratio",
    "btc_return_7d",
    "btc_return_30d",
    "btc_momentum_toward_target",
    "bs_prob_nodrift",
    "bs_prob_withdrift",
    "bs_drift_adjustment",
]


def load_touch_dataset(session=None) -> pd.DataFrame:
    """Load resolved touch markets with all features from DB.

    Returns DataFrame sorted by end_date (temporal order for CV).
    """
    if session is None:
        session = SessionLocal()
        own_session = True
    else:
        own_session = False

    try:
        stmt = (
            select(BtcTouchMarket)
            .where(
                BtcTouchMarket.resolved.is_(True),
                BtcTouchMarket.outcome.isnot(None),
                BtcTouchMarket.bs_prob_nodrift.isnot(None),
            )
            .order_by(BtcTouchMarket.end_date.asc())
        )
        rows = session.execute(stmt).scalars().all()

        records = []
        for r in rows:
            bs_nodrift = r.bs_prob_nodrift
            bs_withdrift = r.bs_prob_withdrift_adjusted or r.bs_prob_withdrift
            drift_adj = None
            if bs_withdrift is not None and bs_nodrift is not None:
                drift_adj = bs_withdrift - bs_nodrift

            records.append(
                {
                    "condition_id": r.condition_id,
                    "end_date": r.end_date,
                    "target_price": r.target_price,
                    "outcome": r.outcome,
                    "market_price_at_snapshot": r.market_price_at_snapshot,
                    "btc_price_at_snapshot": r.btc_price_at_snapshot,
                    # Features
                    "abs_distance_pct": r.abs_distance_pct,
                    "is_upside_touch": r.is_upside_touch,
                    "days_remaining": r.days_remaining,
                    "vol_7d": r.btc_vol_7d,
                    "vol_30d": r.btc_vol_30d,
                    "vol_ratio": r.vol_ratio,
                    "btc_return_7d": r.btc_return_7d,
                    "btc_return_30d": r.btc_return_30d,
                    "btc_momentum_toward_target": r.btc_momentum_toward_target,
                    "bs_prob_nodrift": bs_nodrift,
                    "bs_prob_withdrift": bs_withdrift or bs_nodrift,
                    "bs_drift_adjustment": drift_adj,
                    "deribit_iv": r.deribit_iv_at_snapshot,
                }
            )

        return pd.DataFrame(records)
    finally:
        if own_session:
            session.close()


def build_feature_matrix(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Build X, y arrays from touch dataset DataFrame.

    Returns:
        X: (n_samples, n_features) array
        y: (n_samples,) array of 0/1 outcomes
    """
    feature_names = list(TOUCH_FEATURE_NAMES)

    # Check Deribit IV coverage — include if > 80%
    if "deribit_iv" in df.columns:
        coverage = df["deribit_iv"].notna().mean()
        if coverage > 0.80:
            feature_names.append("deribit_iv")

    x_df = df[feature_names].copy()

    # Fill NaN with median for numeric features
    for col in x_df.columns:
        median_val = x_df[col].median()
        x_df[col] = x_df[col].fillna(median_val if not np.isnan(median_val) else 0.0)

    y = df["outcome"].values.astype(int)
    return x_df.values, y
