# Task B: 1h Market Experiments EXP-021 to EXP-025

## Context
- series_id 10114 = hourly BTC Polymarket markets
- 4,252 samples with outcome available (vs only 398 used before — 10x more data!)
- Existing model: premarket_1h v2, AUC 0.516, n=398 (massively undertrained)
- Pipeline: apps/ml/src/features/premarket_1h.py + premarket_1h_loader.py

## IMPORTANT: Read existing code first
Before implementing anything, read:
- apps/ml/src/features/premarket_1h.py (feature engineering for 1h)
- apps/ml/src/features/premarket_1h_loader.py (data loading + training)
- apps/ml/scripts/train_premarket_1h.py (if exists, else find the training script)
- apps/ml/src/workers/premarket_1h_paper_trading_tick.py (inference path)

Understand the full pipeline before changing anything.

## EXP-021: Retrain premarket_1h with ALL data (4,252 samples)

The current model only used 398 samples — there must be a bug in the data loading query or a filter that limits samples.

Investigate why only 398/4252 samples were used:
- Check the SQL query in premarket_1h_loader.py
- Is there a LIMIT clause? A date filter? A minimum snapshot count filter?
- Fix the query to use all available data

Then retrain. Report:
- Previous: premarket_1h v2, AUC 0.516, n=398
- New: AUC with n=4252

Save as premarket_1h v3.

## EXP-022: Add funding rate features to premarket_1h

New features to add to premarket_1h.py:
```python
def compute_funding_features(funding_df, snapshot_time):
    """
    Features from raw_funding table:
    - funding_rate: latest 8h funding rate at snapshot_time
    - funding_change_8h: current - 8h ago
    - funding_zscore: (funding - 7d mean) / 7d std
    - funding_direction: sign(funding_change_8h) (1 or -1)
    
    Leakage check: funding is published at 00:00, 08:00, 16:00 UTC
    → at any T, the current funding rate is already known → NO leakage
    """
```

Fetch from raw_funding WHERE symbol='BTCUSDT' AND timestamp <= snapshot_time ORDER BY timestamp DESC LIMIT 50.

Retrain with funding features. Report AUC vs EXP-021 baseline.
Save as premarket_1h v4.

## EXP-023: Add L/S ratio features (top_account source)

New features to add:
```python
def compute_ls_features(ls_df, snapshot_time):
    """
    Features from raw_long_short WHERE source='top_account':
    - ls_ratio: latest long/short ratio
    - ls_ratio_change_1h: change in last 1h
    - ls_ratio_change_4h: change in last 4h
    - ls_extreme: 1 if ratio > 2.0, -1 if ratio < 0.5, else 0
    
    Leakage check: Binance top_account ratio is published hourly with 1h lag
    → use only data with timestamp <= snapshot_time - 1h for safety
    → LOW leakage risk
    """
```

Retrain with L/S features. Report AUC vs EXP-022 baseline.
Save as premarket_1h v5.

## EXP-024: Add basis features (1h perp/spot)

New features to add (similar to EXP-018 but for 1h):
```python
def compute_basis_1h_features(klines_1h_df, perp_klines_1h_df, snapshot_time):
    """
    Features from 1h klines:
    - btc_basis_1h: (perp_close - spot_close) / spot_close at snapshot_time
    - btc_basis_change_4h: change in basis over last 4h (4 candles)
    - btc_funding_premium_annualized: basis * 365 * 24
    
    Data: raw_klines BTCUSDT 1h + BTCUSDT_PERP 1h (4322 rows available)
    Leakage check: both are historical candles → NO leakage
    """
```

Retrain with basis 1h features. Report AUC vs EXP-023 baseline.
Save as premarket_1h v6.

## EXP-025: Add ETH/BTC relative features

New features:
```python
def compute_eth_btc_features(btc_klines_1h, eth_klines_1h, snapshot_time):
    """
    Features:
    - eth_btc_spread_1h: eth_return_1h - btc_return_1h (ETH lead/lag)
    - eth_btc_spread_4h: same over 4h
    - eth_btc_correlation_24h: rolling 24h correlation (lead/lag indicator)
    
    ETH 1h klines: raw_klines WHERE symbol='ETHUSDT' AND interval='1h' (9260 rows)
    Leakage: historical candles → NO leakage
    """
```

Retrain with ETH/BTC features. Report AUC vs EXP-024 baseline.
Save as premarket_1h v7.

## Final comparison table

Print:
| Model | AUC | n | Key features added |
|-------|-----|---|-------------------|
| premarket_1h v2 (old) | 0.516 | 398 | base |
| premarket_1h v3 (EXP-021) | ? | 4252 | more data |
| premarket_1h v4 (EXP-022) | ? | 4252 | + funding |
| premarket_1h v5 (EXP-023) | ? | 4252 | + L/S |
| premarket_1h v6 (EXP-024) | ? | 4252 | + basis 1h |
| premarket_1h v7 (EXP-025) | ? | 4252 | + ETH/BTC |

## Activate best model

Mark the highest AUC model as is_active=True in model_registry.
Update premarket_1h_paper_trading_tick.py if predictor class changes.

## Also: update hypothesis queue

After all experiments, run:
docker compose exec ml-api python scripts/scan_hypotheses.py

## Commit after ALL experiments
```bash
git add -A
git commit -m "feat: EXP-021-025 — 1h market experiments

EXP-021: retrain with 4252 samples (was 398) → AUC=[X]
EXP-022: + funding rate features → AUC=[X]
EXP-023: + L/S top_account → AUC=[X]  
EXP-024: + basis 1h → AUC=[X]
EXP-025: + ETH/BTC spread → AUC=[X]
Best model: premarket_1h v[N] AUC=[X]"
git push
openclaw system event --text "EXP-021-025 completados. Mejor modelo 1h: AUC=[X]. Ver comparación completa en logs." --mode now
```
