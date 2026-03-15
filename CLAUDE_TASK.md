# Task: BTC Touch Market Prediction Model — Full Feature Engineering

## Context
Series 10016 "Bitcoin Hit Price Monthly" — "Will BTC touch price $X by end of month?"
- 252 historical resolved markets available
- 84.9% touch rate (214 Yes, 38 No)
- Current BS model: rho=-0.108, p=0.087 — too weak
- Goal: build a model with AUC > 0.60 using richer features

## Files to read first
- apps/ml/scripts/build_touch_dataset.py (existing touch data builder)
- apps/ml/src/data/db/models.py (BtcTouchMarket table schema)
- apps/ml/src/features/ (patterns to follow)
- docs/audit/training_pipeline_audit_2026-03-15.md (leakage audit checklist)

## Step 1: Enrich the BtcTouchMarket table

Add columns via Alembic migration:
- btc_return_7d: BTC return over last 7 days at snapshot time (is BTC trending?)
- btc_return_30d: BTC return over last 30 days
- btc_momentum_toward_target: sign(dist) * btc_return_7d (positive = trending toward target)
- is_upside_touch: 1 if K > S (target above current), 0 if K < S (downside dip market)
- days_remaining: float (end_date - start_date).days
- fraction_elapsed: 0.0 at creation (always, since we predict at market open)
- vol_ratio: btc_vol_7d / btc_vol_30d (is vol expanding or contracting?)
- deribit_iv_at_snapshot: ATM IV from raw_deribit_options at snapshot time (if available, else NULL)
- market_price_at_snapshot: Polymarket Yes price at time of our prediction
- bs_prob_withdrift_adjusted: BS touch prob using btc_return_30d/365 as drift estimate

## Step 2: Rebuild the dataset

Rewrite apps/ml/scripts/build_touch_dataset.py to:

1. Fetch all resolved markets from Gamma API (series 10016, closed=True)
   Use pagination: offset 0,100,200,... until empty
   For each market: parse target price from question using regex \$([0-9,]+)
   Infer outcome: lastTradePrice >= 0.95 → Yes (1), <= 0.05 → No (0)

2. For each market, using raw_klines (BTCUSDT 1h, now with data from 2024-01-05):
   - S = BTC close at startDate (nearest 1h candle)
   - vol_7d = annualized std of 7*24 hourly log-returns before startDate
   - vol_30d = annualized std of 30*24 hourly log-returns before startDate
   - btc_return_7d = (S - price_7d_ago) / price_7d_ago
   - btc_return_30d = (S - price_30d_ago) / price_30d_ago
   - vol_ratio = vol_7d / vol_30d

3. Compute BS probability WITH drift:
   mu = btc_return_30d / 30 * 365 (annualized drift from last 30 days)
   Use full barrier formula with drift:
   ```python
   def bs_touch_with_drift(S, K, T, sigma, mu):
       h = np.log(K / S)
       # Reflection principle with drift
       d1 = (-h + mu * T) / (sigma * np.sqrt(T))
       d2 = (-h - mu * T) / (sigma * np.sqrt(T))
       p = norm.cdf(d1) + np.exp(2 * mu * h / sigma**2) * norm.cdf(d2)
       return np.clip(p, 0, 1)
   ```

4. Join with raw_deribit_options (if any data available at startDate):
   SELECT atm_iv FROM raw_deribit_options WHERE timestamp <= startDate ORDER BY timestamp DESC LIMIT 1

5. Market price at snapshot:
   For historical markets: try to get from raw_polymarket or use lastTradePrice from event data
   For now: use None/NULL if not available (will be filled for active markets going forward)

6. Upsert all computed data into btc_touch_markets table

## Step 3: Feature matrix for training

Create: apps/ml/src/features/touch_market_features.py

```python
TOUCH_FEATURE_NAMES = [
    'abs_distance_pct',       # How far is target from current price
    'is_upside_touch',        # 1=touching up (bullish), 0=touching down (bearish)
    'days_remaining',         # Market duration (days)
    'vol_7d',                 # Short-term realized vol
    'vol_30d',                # Long-term realized vol  
    'vol_ratio',              # vol_7d/vol_30d (vol regime)
    'btc_return_7d',          # Recent BTC trend
    'btc_return_30d',         # Medium-term BTC trend
    'btc_momentum_toward_target',  # Is BTC heading toward the target?
    'bs_prob_nodrift',        # Black-Scholes touch prob (no drift)
    'bs_prob_withdrift',      # Black-Scholes touch prob (with 30d drift)
    'bs_drift_adjustment',    # bs_withdrift - bs_nodrift (drift impact)
    # Optional: 'deribit_iv' if coverage > 80%
]
```

## Step 4: Train model

Create: apps/ml/scripts/train_touch_model.py

```python
"""
Train logistic regression for BTC touch market prediction.

Model: LogisticRegression (small dataset ~252 samples, avoid overfitting)
CV: TimeSeriesSplit by market end_date (sort by end_date)
Evaluation: AUC, Brier score, calibration curve
"""
```

Steps:
1. Load from btc_touch_markets WHERE resolved=True AND bs_prob_nodrift IS NOT NULL
2. Sort by end_date (temporal order for CV)
3. Build feature matrix using TOUCH_FEATURE_NAMES
4. TimeSeriesSplit(n_splits=5)
5. Pipeline: StandardScaler → LogisticRegression(class_weight='balanced', C=0.1)
   Use class_weight='balanced' because 85/15 imbalance
6. Report:
   - CV AUC
   - Per-feature coefficients
   - Calibration: predicted vs actual touch probability by decile
   - Shuffle test: retrain with shuffled labels, AUC should be ~0.50

Also try: LightGBM with max_depth=2, min_child_samples=20 (heavy regularization for small dataset)

## Step 5: Edge analysis (most important)

For each resolved market, compute:
- model_prob: our predicted P(touch)
- market_price: Polymarket Yes price at creation (if available)
- edge: model_prob - market_price

If market_price available for enough markets:
- Plot: edge distribution for Yes vs No outcomes
- Backtest: if edge > 0.10 → buy Yes; if edge < -0.10 → buy No
- Report: win rate, PnL simulation at $10/trade

## Step 6: Register model

Register in model_registry as 'btc_touch_v1'
Include: cv_auc, training_samples, feature_names, calibration_data

## Step 7: Set up active market collection

In collector.py (or collector_new_data.py), add:
- Every 6 hours: fetch active markets from series 10016
- For each active market: compute all features and store in btc_touch_markets
- This enables paper trading once model is ready

## Step 8: Leakage audit (mandatory)

Before training, verify:
- [ ] All features use data from startDate (market creation), NOT endDate
- [ ] BTC price used is the price at market open, not at close
- [ ] No outcome information leaks into features
- [ ] Shuffle test AUC < 0.55

## Step 9: Report and commit

Print summary:
- Dataset: N markets, X% touch rate
- Model CV AUC: X.XXX (vs random baseline 0.50)
- Top features by coefficient magnitude
- Calibration: BS model vs Logistic model vs actual rates
- Edge distribution: how often do we have >10% edge vs market price?

```bash
git add -A
git commit -m "feat: BTC touch market model v1

Series 10016 Bitcoin Hit Price Monthly
Features: BS prob, distance, vol regime, BTC trend, momentum
CV AUC: [X] | n=[N] | class balance 85/15
Leakage audit: PASS"
git push
openclaw system event --text "Modelo touch BTC completado. CV AUC=[X]. Features: [N]. Edge vs Polymarket: [descripción]." --mode now
```
