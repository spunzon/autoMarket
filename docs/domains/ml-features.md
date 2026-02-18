# ML Features

## Overview

Feature engineering layer transforms raw market data into ML-ready vectors. All features use only past data (no leakage) and are deterministic.

**Input:** Raw klines (5m + 1h), funding rates, Polymarket snapshots from `data/` layer.
**Output:** Feature vectors stored in `features` table (JSONB).

## Price Features (`src/features/price_features.py`)

### Returns (momentum)
| Feature | Formula | Window |
|---------|---------|--------|
| `return_1h` | log(close_t / close_{t-1h}) | 1h |
| `return_4h` | log(close_t / close_{t-4h}) | 4h |
| `return_12h` | log(close_t / close_{t-12h}) | 12h |
| `return_24h` | log(close_t / close_{t-24h}) | 24h |
| `return_7d` | log(close_t / close_{t-7d}) | 7d |

### Volatility (regime detection)
| Feature | Formula | Interpretation |
|---------|---------|---------------|
| `volatility_1h` | std of 5m returns, 1h window | Short-term vol |
| `volatility_4h` | std of 5m returns, 4h window | Medium-term vol |
| `volatility_24h` | std of 5m returns, 24h window | Daily vol |
| `volatility_ratio` | vol_1h / vol_24h | >1 = rising vol |

### Range & Position
| Feature | Formula | Interpretation |
|---------|---------|---------------|
| `distance_to_high_24h` | (close - high_24h) / close | Always <= 0 |
| `distance_to_low_24h` | (close - low_24h) / close | Always >= 0 |
| `range_position_24h` | (close - low) / (high - low) | 0=min, 1=max |

### Moving Averages
| Feature | Formula | Interpretation |
|---------|---------|---------------|
| `sma_ratio_20` | close / SMA(20h) - 1 | >0 = above MA |
| `sma_ratio_50` | close / SMA(50h) - 1 | Long-term trend |
| `ema_crossover` | (EMA12 - EMA26) / close | Simplified MACD |

## Volume Features (`src/features/volume_features.py`)

### Volume Ratios
| Feature | Formula | Interpretation |
|---------|---------|---------------|
| `volume_ratio_1h` | vol_1h / MA(vol, 24h) | >1 = unusual |
| `volume_ratio_4h` | vol_4h / MA(vol, 24h) | Medium term |
| `volume_trend` | linreg slope, 6h window | Rising/falling |

### Buy/Sell Pressure
| Feature | Formula | Interpretation |
|---------|---------|---------------|
| `buy_sell_ratio` | taker_buy / total | >0.5 = buy pressure |
| `buy_sell_ratio_ma` | MA(ratio, 4h) | Smoothed trend |
| `buy_sell_divergence` | ratio - ratio_ma | Recent shift |

### Activity
| Feature | Formula |
|---------|---------|
| `trades_per_minute` | num_trades / interval_minutes |
| `trades_ratio` | current / MA(24h) |

### Funding Rate
| Feature | Formula | Note |
|---------|---------|------|
| `funding_rate` | Current rate | Updates every 8h on Binance |
| `funding_rate_zscore` | (rate - mean_30d) / std_30d | Historical context |

## Temporal Features (`src/features/temporal_features.py`)

### Cyclic Time Encoding
| Feature | Formula | Why cyclic |
|---------|---------|-----------|
| `hour_sin` | sin(2pi * hour / 24) | Hour 23 near hour 0 |
| `hour_cos` | cos(2pi * hour / 24) | |
| `dow_sin` | sin(2pi * dow / 7) | Day 6 near day 0 |
| `dow_cos` | cos(2pi * dow / 7) | |

### Market Sessions (binary)
| Feature | Window (UTC) |
|---------|-------------|
| `is_us_market_hours` | 14:30-21:00 |
| `is_europe_market_hours` | 08:00-16:30 |
| `is_asia_market_hours` | 00:00-06:00 |
| `is_market_open_hour` | 14:00-15:00 (NYSE open) |
| `is_market_close_hour` | 20:00-21:00 (NYSE close) |
| `is_weekend` | Saturday-Sunday |

## Polymarket Features (`src/features/polymarket_features.py`)

| Feature | Formula | Note |
|---------|---------|------|
| `pm_market_price` | Latest yes_price | Current market probability |
| `pm_spread` | Latest spread | Market liquidity indicator |
| `pm_volume_24h` | Latest volume | Market activity |
| `pm_price_momentum` | yes_price[-1] - yes_price[-4] | 4-point price change |
| `pm_market_vs_naive` | yes_price - 0.5 | Deviation from 50/50 |

Optional — controlled by `FeatureConfig.include_polymarket`. When disabled, these 5 features are excluded.

## Pipeline (`src/features/pipeline.py`)

### Feature counts

| Config | Features |
|--------|----------|
| `include_polymarket=True` | 40 (15 price + 10 volume + 10 temporal + 5 polymarket) |
| `include_polymarket=False` | 35 (15 price + 10 volume + 10 temporal) |

### FeaturePipeline API
```python
class FeaturePipeline:
    def __init__(self, config: FeatureConfig | None = None)
    def compute_features_for_hour(self, timestamp, klines_1h, klines_5m, funding_rates, polymarket_data=None) -> dict
    def fit(self, feature_dicts: list[dict]) -> FeaturePipeline   # Fit RobustScaler
    def transform(self, feature_dict: dict) -> dict[str, float]   # Normalize, None->0.0
    def serialize(self) -> bytes                                    # pickle
    @staticmethod
    def deserialize(data: bytes) -> FeaturePipeline
```

### Pipeline steps
1. Receive raw OHLCV + funding + Polymarket DataFrames
2. Compute features from each group (price, volume, temporal, polymarket)
3. Create **target**: `1 if close[t+1h] > close[t] else 0` (only for training, via `compute_target()`)
4. Features with insufficient history return `None`
5. Optional normalization via `fit()` + `transform()` (RobustScaler, `None` filled with 0.0)
6. Store raw features in `features` table (JSONB) — normalization deferred to Sprint 3

### Backfill

```bash
docker compose exec ml-api python scripts/backfill_features.py
docker compose exec ml-api python scripts/backfill_features.py --skip-first 168
```

Backfill stores **raw (unnormalized)** features with computed targets. Normalization is applied during training.

### Constraints
- Serializable via pickle for production reuse
- No data leakage: no feature should correlate >0.9 with target
- Refit normalization on each walk-forward fold
- `None` values for insufficient history (not imputed during storage)
