# Task: EXP-018 — BTC Basis Feature + Retrain

## Context
- Project: autoMarket, path ~/projects/autoMarket
- Model: sm5_logreg_clean (LogReg for Polymarket BTC 5m markets)
- Training pipeline: apps/ml/src/features/smart_money_5m_loader.py
- Feature engineering: apps/ml/src/features/smart_money_5m.py
- Train script: apps/ml/scripts/train_and_save_clean_logreg.py
- DB: PostgreSQL via docker compose exec ml-api
- Raw klines table: raw_klines, columns: symbol, interval, timestamp, close, volume

## What we have
- raw_klines with symbol='BTCUSDT' (spot, 5m, ~180 days)
- raw_klines with symbol='BTCUSDT_PERP' (perpetual futures, 5m, ~180 days backfilled)
- Basis = (perp_close - spot_close) / spot_close — new signal not tried before

## Task: Add basis features to the model

### Step 1: Add basis features to smart_money_5m.py

In apps/ml/src/features/smart_money_5m.py, add a new function:

```python
def compute_basis_features(
    klines_5m_df,  # DataFrame with spot BTCUSDT 5m klines (timestamp, close, volume)
    perp_klines_df,  # DataFrame with BTCUSDT_PERP 5m klines (timestamp, close, volume)
    end_time: datetime,
) -> dict[str, float | None]:
    """3 features from BTC perp/spot basis.
    
    Returns:
        btc_basis: (perp_close - spot_close) / spot_close at T-10m snapshot
        btc_basis_change_15m: change in basis over last 15m (3 candles)
        btc_funding_premium: basis annualized (basis * 365 * 24 * 12) as proxy for funding
    """
```

Logic:
- Align perp and spot klines by timestamp (merge on nearest timestamp)
- At end_time, get the most recent completed 5m candle (same as existing btc_return_5m)
- basis = (perp_close - spot_close) / spot_close
- basis_change_15m = basis_now - basis_15m_ago (3 candles back)
- funding_premium = basis * 365 * 24 * 12 (annualized)
- Return None for all if not enough data

Feature names (use prefix btc_): btc_basis, btc_basis_change_15m, btc_funding_premium

### Step 2: Update smart_money_5m_loader.py

In apps/ml/src/features/smart_money_5m_loader.py:
1. Fetch BTCUSDT_PERP 5m klines from raw_klines (same query as spot, just symbol='BTCUSDT_PERP')
2. Pass perp_klines_df to build_feature_matrix
3. In build_feature_matrix, call compute_basis_features() with the pre_snap snapshot_time
4. Add the 3 new features to the feature vector
5. Add to clean_feature_names list (they are clean — no leakage, available at T-10m)

### Step 3: Update training script

In apps/ml/scripts/train_and_save_clean_logreg.py:
- No changes needed if loader passes features correctly
- Just make sure new features are included in CLEAN_FEATURES or equivalent list

### Step 4: Run training

```bash
docker compose exec ml-api python scripts/train_and_save_clean_logreg.py
```

Expected: the model trains with 3 new features. Report CV AUC.

### Step 5: Compare and report

Print:
- Previous best clean AUC (sm5_logreg_clean v2): 0.5007
- New AUC with basis features
- Feature importances showing whether basis features have signal

### Step 6: Also check feature correlation

Before training, print the correlation of btc_basis with outcome (1=Up, 0=Down) to see if there's any raw signal:
```sql
-- Check in the feature data
```
Or compute it from the feature matrix before training.

### Step 7: Commit

```bash
git add -A
git commit -m "feat: EXP-018 — BTC basis features (perp/spot) + retrain sm5_logreg_clean v3"
git push
openclaw system event --text "EXP-018 completado: AUC=[RESULT]. Basis feature añadida. Ver resultados." --mode now
```

## Important rules
- No leakage: basis computed from T-10m snapshot data only (same as other BTC features)
- Follow existing code patterns exactly
- Graceful handling if BTCUSDT_PERP data missing (return None for basis features)
- Run via docker compose exec ml-api python (not directly)
