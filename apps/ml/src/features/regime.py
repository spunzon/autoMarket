"""Regime features: HMM-based market regime detection (H-001).

Uses a Gaussian HMM to identify 2-3 latent market states from returns + volatility.
States are sorted by emission volatility: 0=calm, 1=normal, 2=volatile.

Features produced (4):
  - regime_low_vol_prob: P(calm regime)
  - regime_high_vol_prob: P(volatile regime)
  - regime_max_prob: confidence of most likely state
  - regime_transition_prob: P(changing state next period)
"""

from __future__ import annotations

import logging
import warnings

import numpy as np
import pandas as pd

from src.features.config import FeatureConfig

logger = logging.getLogger(__name__)

_REGIME_FEATURES = [
    "regime_low_vol_prob",
    "regime_high_vol_prob",
    "regime_max_prob",
    "regime_transition_prob",
]

_NONE_RESULT = {f: None for f in _REGIME_FEATURES}

try:
    from hmmlearn.hmm import GaussianHMM

    _HMM_AVAILABLE = True
except ImportError:
    _HMM_AVAILABLE = False


def compute_regime_features(
    klines_1h: pd.DataFrame,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Compute regime features from hourly klines.

    Fits a 3-state Gaussian HMM on [log_return, rolling_volatility] and
    returns state probabilities for the most recent observation.
    """
    if not _HMM_AVAILABLE:
        logger.debug("hmmlearn not installed, returning None regime features")
        return dict(_NONE_RESULT)

    if len(klines_1h) < config.regime_min_bars:
        return dict(_NONE_RESULT)

    closes = klines_1h["close"].values.astype(float)

    # Log returns
    log_returns = np.diff(np.log(closes))

    # Rolling volatility (std of returns over small window)
    vol_window = config.regime_vol_window
    if len(log_returns) < vol_window + 1:
        return dict(_NONE_RESULT)

    rolling_vol = np.array(
        [np.std(log_returns[max(0, i - vol_window + 1) : i + 1]) for i in range(len(log_returns))]
    )

    # Trim to where we have full volatility windows
    valid_start = vol_window - 1
    returns_valid = log_returns[valid_start:]
    vol_valid = rolling_vol[valid_start:]

    if len(returns_valid) < config.regime_min_bars:
        return dict(_NONE_RESULT)

    # Stack 2D observations: [return, volatility]
    observations = np.column_stack([returns_valid, vol_valid])

    # Replace any NaN/inf with 0
    mask = np.isfinite(observations).all(axis=1)
    if mask.sum() < config.regime_min_bars:
        return dict(_NONE_RESULT)

    observations = observations[mask]

    return _fit_and_score(observations, config)


def _fit_and_score(
    observations: np.ndarray,
    config: FeatureConfig,
) -> dict[str, float | None]:
    """Fit HMM and compute features from the last observation."""
    n_states = config.regime_n_states

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            model = GaussianHMM(
                n_components=n_states,
                covariance_type="diag",
                n_iter=config.regime_hmm_iter,
                random_state=42,
                verbose=False,
                min_covar=1e-3,
            )
            model.fit(observations)
        except Exception:
            logger.debug("HMM fit failed", exc_info=True)
            return dict(_NONE_RESULT)

    # State probabilities for the last observation
    try:
        posteriors = model.predict_proba(observations)
        last_probs = posteriors[-1]
    except Exception:
        logger.debug("HMM predict_proba failed", exc_info=True)
        return dict(_NONE_RESULT)

    # Sort states by their emission volatility (column 1 = volatility)
    state_vol_means = model.means_[:, 1]
    sorted_indices = np.argsort(state_vol_means)  # ascending: calm → volatile

    # Map sorted probabilities
    sorted_probs = last_probs[sorted_indices]
    low_vol_idx = 0
    high_vol_idx = n_states - 1

    # Transition probability: P(leaving current state)
    current_state = np.argmax(last_probs)
    transmat = model.transmat_
    transition_prob = 1.0 - float(transmat[current_state, current_state])

    return {
        "regime_low_vol_prob": float(sorted_probs[low_vol_idx]),
        "regime_high_vol_prob": float(sorted_probs[high_vol_idx]),
        "regime_max_prob": float(np.max(last_probs)),
        "regime_transition_prob": float(transition_prob),
    }


# --- H-012: 3-state trend regime on hourly returns ---

REGIME3_FEATURES = [
    "regime3_bull_prob",
    "regime3_bear_prob",
    "regime3_side_prob",
    "regime3_current",
    "regime3_transition_bull_bear",
    "regime3_transition_bear_bull",
    "regime3_persistence",
    "regime3_confidence",
]


def compute_regime3_trend_features(
    returns: np.ndarray,
    min_train: int = 168,
    refit_every: int = 24,
    n_iter: int = 300,
    predict_window: int = 720,
) -> pd.DataFrame:
    """Walk-forward HMM 3-state trend on hourly returns (H-012).

    Fits GaussianHMM(n_components=3, covariance_type='full') periodically on
    past hourly returns only. States sorted by mean return: 0=bear, 1=side, 2=bull.
    """
    if not _HMM_AVAILABLE:
        raise ImportError("hmmlearn required")

    n = len(returns)
    data = {f: np.full(n, np.nan) for f in REGIME3_FEATURES}
    clean = np.where(np.isfinite(returns), returns, 0.0)

    model, sorted_idx = None, None
    last_fit = -refit_every

    for t in range(min_train, n):
        if (t - last_fit) >= refit_every:
            obs = clean[:t].reshape(-1, 1)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    hmm = GaussianHMM(
                        n_components=3,
                        covariance_type="full",
                        n_iter=n_iter,
                        random_state=42,
                        verbose=False,
                    )
                    hmm.fit(obs)
                    sorted_idx = np.argsort(hmm.means_.ravel())
                    model = hmm
                    last_fit = t
                except Exception:
                    pass

        if model is None:
            continue

        start = max(0, t + 1 - predict_window)
        try:
            post = model.predict_proba(clean[start : t + 1].reshape(-1, 1))
            probs = post[-1]
        except Exception:
            continue

        sp = probs[sorted_idx]  # [bear, side, bull]
        cur = int(np.argmax(sp))
        tm = model.transmat_
        bull_o, bear_o, cur_o = sorted_idx[2], sorted_idx[0], sorted_idx[cur]

        p_clip = np.clip(sp, 1e-15, 1.0)
        conf = 1.0 - float(-np.sum(p_clip * np.log(p_clip))) / np.log(3)

        data["regime3_bear_prob"][t] = float(sp[0])
        data["regime3_side_prob"][t] = float(sp[1])
        data["regime3_bull_prob"][t] = float(sp[2])
        data["regime3_current"][t] = cur
        data["regime3_transition_bull_bear"][t] = float(tm[bull_o, bear_o])
        data["regime3_transition_bear_bull"][t] = float(tm[bear_o, bull_o])
        data["regime3_persistence"][t] = float(tm[cur_o, cur_o])
        data["regime3_confidence"][t] = conf

    return pd.DataFrame(data)
