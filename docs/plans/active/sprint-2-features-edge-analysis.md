# Plan: Sprint 2 — Feature Engineering + Edge Analysis

**Status:** approved
**Sprint:** 2

## Goal

Build the complete feature engineering pipeline that transforms raw klines, funding rates, and Polymarket data into ML-ready feature vectors. Store computed features in the `features` table for model training.

## Approach

### Step 1: Price Features (`src/features/price_features.py`)

Compute from OHLCV data (5m candles aggregated to 1h where needed):

- **Returns:** log returns at 1h, 4h, 12h, 24h, 7d horizons
- **Volatility:** rolling std of 5m returns over 1h, 4h, 24h windows + ratio
- **Range:** distance to 24h high/low, range position (0=low, 1=high)
- **Moving averages:** SMA ratios (20h, 50h), EMA crossover (12h/26h)

All features must be deterministic and use only past data (no leakage).

### Step 2: Volume Features (`src/features/volume_features.py`)

Compute from OHLCV + funding data:

- **Volume ratios:** current vs 24h MA (1h and 4h windows)
- **Volume trend:** linear regression slope over 6h
- **Buy/sell pressure:** taker ratio, 4h MA, divergence
- **Activity:** trades per minute, ratio vs 24h
- **Funding rate:** current rate + z-score vs 30d history

### Step 3: Temporal Features (`src/features/temporal_features.py`)

Time-based context:

- **Cyclic encoding:** hour (sin/cos), day of week (sin/cos)
- **Market sessions:** US (14:30-21:00 UTC), Europe (08:00-16:30), Asia (00:00-06:00)
- **Open/close hours:** NYSE open (14-15 UTC), close (20-21 UTC)
- **Weekend:** binary flag

### Step 4: Feature Pipeline (`src/features/pipeline.py`)

Orchestrates all feature groups:

- `FeaturePipeline` class with `fit()`, `transform()`, `fit_transform()`
- Receives raw OHLCV + funding + Polymarket DataFrames
- Computes all features, creates target variable (1 if close[t+1h] > close[t])
- Drops NaN rows (insufficient history), optional normalization
- Serializable (pickle) for production use with same normalization params
- Stores results in `features` table (JSONB)

### Step 5: Edge Analysis utilities

- Basic comparison: model P(up) vs Polymarket price
- Edge = model_prob - market_prob
- Minimum edge threshold calculation

### Step 6: Tests

- Unit tests for each feature module (known input → expected output)
- Pipeline integration test
- Data leakage check (no feature correlates >0.9 with target)
- Add to structural tests: features/ only imports from data/

## Validation Criteria

- [ ] `make validate` passes
- [ ] All feature functions have unit tests
- [ ] Pipeline produces feature vectors from raw DB data
- [ ] No data leakage (verified by test)
- [ ] Feature computation completes in <30s for 90 days of data
- [ ] `docs/domains/ml-features.md` updated with final feature list

## Escalation Items

- [ ] Should we use RobustScaler or StandardScaler for normalization?
- [ ] Include Polymarket price as a feature, or keep it only for edge calculation?

## Progress Log

| Date | Agent | Update |
|------|-------|--------|
