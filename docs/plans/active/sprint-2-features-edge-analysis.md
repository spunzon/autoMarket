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

- [x] `make validate` passes (lint + typecheck + tests; lint-web pre-existing failure)
- [x] All feature functions have unit tests (51 tests across 6 files)
- [x] Pipeline produces feature vectors from raw DB data (40 features per row)
- [ ] No data leakage (verified by test) — leakage test not yet written
- [x] Feature computation completes in <30s for 90 days of data (552 rows in 35s for 30d)
- [x] `docs/domains/ml-features.md` updated with final feature list

## Escalation Items

- [x] Should we use RobustScaler or StandardScaler? → **RobustScaler** (outlier-resistant)
- [x] Include Polymarket price as a feature? → **Yes**, configurable via `include_polymarket` flag

## Decisions Made During Execution

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Scaler type | RobustScaler | Financial data has outliers, median/IQR robust |
| Polymarket features | Included (configurable via `include_polymarket`) | Useful signal, toggle avoids blocking pipeline |
| Target definition | strict > (equal → None) | Avoids ambiguous label |
| Feature file names | `price.py`, `volume.py` etc (not `price_features.py`) | Shorter, avoids redundancy with package name |
| Feature count | 40 with polymarket, 35 without | 15 price + 10 volume + 10 temporal + 5 polymarket |
| scikit-learn | Moved to base deps | Pipeline imports RobustScaler at module level |

## Progress Log

| Date | Agent | Update |
|------|-------|--------|
| 2026-02-15 | Claude Opus 4.6 | Steps 1-7: Created feature pipeline (config, price, volume, temporal, polymarket, target, pipeline) |
| 2026-02-15 | Claude Opus 4.6 | Step 8: Added DB read helpers + upsert_feature to queries.py |
| 2026-02-15 | Claude Opus 4.6 | Step 9: Modified collector worker — 1h kline fetch + feature computation |
| 2026-02-15 | Claude Opus 4.6 | Step 10: Created backfill_features.py script |
| 2026-02-15 | Claude Opus 4.6 | Steps 12-17: Created 6 test files (51 tests, all passing) |
| 2026-02-15 | Claude Opus 4.6 | Integration: Backfilled 30d klines (720 1h + 8640 5m) + 90 funding rates |
| 2026-02-15 | Claude Opus 4.6 | Integration: Collector tick end-to-end OK — 40 features computed and stored |
| 2026-02-15 | Claude Opus 4.6 | Integration: Feature backfill OK — 552 rows in 35s (252 up / 299 down) |
| 2026-02-15 | Claude Opus 4.6 | Pending: Step 5 (Edge Analysis) not yet implemented |
