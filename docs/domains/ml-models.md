# ML Models Domain

## Overview

Two models predict P(BTC up in next hour) as a probability in [0, 1]. Both implement `BasePredictor` interface for consistent training, inference, and serialization.

## Models

### LightGBM (`gradient_boost.py`)

**Primary model.** Gradient-boosted decision tree binary classifier.

- **Strengths:** Handles nonlinear feature interactions, fast training, built-in feature importance
- **Weaknesses:** Can overfit on noisy financial data, probabilities may be poorly calibrated
- **Hyperparameters:** n_estimators=200, learning_rate=0.05, max_depth=6, num_leaves=31, subsample=0.8, colsample_bytree=0.8
- **Training time:** ~seconds on 720 hourly samples
- **Feature importance:** Extracted via `feature_importances_` (split-based)

### Bayesian Logistic Regression (`bayesian_logistic.py`)

**Calibration baseline.** Linear model with naturally calibrated probabilities.

- **Primary backend:** PyMC MCMC (2000 draws, 1000 tune, 2 chains)
- **Fallback:** sklearn LogisticRegression (auto-fallback if PyMC unavailable/slow)
- **Strengths:** Well-calibrated probabilities, interpretable coefficients, uncertainty estimates
- **Weaknesses:** Cannot capture nonlinear patterns, slower with MCMC
- **Priors:** Normal(0, 1) on all coefficients

## Interface (`base.py`)

```python
class BasePredictor(ABC):
    model_name: str          # Unique identifier
    feature_names: list[str] # Features used in training
    
    def fit(X, y, feature_names) -> None
    def predict_proba(X) -> np.ndarray  # P(up) in [0, 1]
    def predict(X) -> np.ndarray        # Binary, threshold 0.5
    def save(path) -> None
    def load(path) -> BasePredictor
    def get_feature_importance() -> dict | None
```

## Evaluation

### Metrics (`evaluation/metrics.py`)

| Metric | Purpose | Ideal |
|--------|---------|-------|
| Accuracy | Basic correctness | >52% (beating coin flip) |
| Brier Score | Calibration quality | <0.25 |
| Log Loss | Probability quality | <0.693 (beating uniform) |
| ROC AUC | Discrimination | >0.55 |
| Edge Analysis | Value vs Polymarket | Positive mean edge |
| Profit Simulation | Theoretical P&L with Kelly | Positive returns |

### Walk-Forward Validation (`evaluation/walk_forward.py`)

Time-series cross-validation preventing look-ahead bias:

- **Train window:** 720 samples (30 days hourly)
- **Test window:** 168 samples (7 days)
- **Step:** 168 samples (non-overlapping test sets)
- **Min train size:** 336 samples (14 days)

Each fold: train on historical window → predict on next test window → slide forward.

## Model Registry

- DB table `model_registry`: name, version, metrics, artifact path, is_active flag
- Artifacts stored as pickle files in `/app/models/` volume
- One model per name can be "active" for live predictions

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/predict` | GET | Latest prediction from active model |
| `/api/v1/models` | GET | List all trained models with metrics |
| `/api/v1/models/{name}/retrain` | POST | Queue retraining |
| `/api/v1/metrics` | GET | Latest walk-forward results |

## Dashboard

- **PredictionCard:** P(up) gauge with edge vs Polymarket
- **ModelPerformance:** Table of all models with key metrics
- **CalibrationPlot:** Recharts scatter of predicted vs actual probability
- **Models page:** `/models` aggregating all components
