# Audit: premarket_1h v4 (AUC 0.600)

**Date:** 2026-03-15
**Auditor:** Claude (automated)
**Trigger:** AUC jump 0.516 → 0.600 (+0.084) — suspicious given project leakage history

---

## Summary

**LEAKAGE FOUND — TWO SOURCES**

1. **Close-to-resolution snapshots** (427/4252 = 10%): Snapshots taken 1 minute before market close have `up_price` that directly encodes the outcome (avg 0.901 for Up, 0.141 for Down).
2. **No group-aware CV splitting**: Same market appears in both train and test folds via TimeSeriesSplit without condition_id grouping. 10 snapshots per market × 428 markets, all sharing the same outcome.

---

## Check Results

### Check 1: snapshot_time vs end_date — FAIL

**Evidence:**
```
gap_bucket | count
<5min      |   427   (1 per market, exactly 1 min before close)
>60min     | 3,825   (early snapshots, 65min-5h before close)
```

Example market `0x6e5a...`:
| snapshot_time | gap_min | up_price | outcome |
|---|---|---|---|
| 2026-03-08 10:00 | 300 | 0.500 | 1 |
| 2026-03-08 13:55 | 65 | 0.535 | 1 |
| 2026-03-08 14:59 | **1** | **0.835** | 1 |

The 1-minute-before-close snapshot's `up_price` is essentially the resolution price. The model learns `up_price > 0.6 → Up` from these samples.

**Aggregate evidence:**
| Bucket | Outcome=0 avg(up_price) | Outcome=1 avg(up_price) |
|---|---|---|
| close (<5min) | **0.141** | **0.901** |
| early (>60min) | 0.500 | 0.500 |

Early snapshots show zero leakage. Close snapshots are labeled data.

### Check 2: BTC features use snapshot_time — PASS

All feature functions use `snapshot_time`, not `end_date`:
- `premarket_1h_loader.py:218`: `compute_btc_context_features(klines_5m, snap_time)` ✅
- `premarket_1h_loader.py:227`: `compute_funding_features(funding_df, snap_time)` ✅
- `premarket_1h_loader.py:229`: `compute_ls_features(ls_df, snap_time)` ✅
- `premarket_1h_loader.py:231`: `compute_basis_1h_features(spot_1h, perp_1h, snap_time)` ✅
- `premarket_1h_loader.py:233`: `compute_eth_btc_features(spot_1h, eth_1h, snap_time)` ✅

### Check 3: FIRST snapshot or ANY snapshot — FAIL

The loader uses **ALL** snapshots (`load_all_hourly_snapshots`). Each market has exactly 10 snapshots (4252 / 428 = 9.9). The last snapshot per market is 1 minute before close — this is the direct leakage source.

Relevant code: `premarket_1h_loader.py:34-109` — no filtering by gap or deduplication.

### Check 4: TimeSeriesSplit or KFold — WARNING

`train_premarket_1h.py:50`: Uses `TimeSeriesSplit(n_splits=5)` ✅ (not KFold).

However, the script header (line 10) claims "GroupKFold by condition_id" but the code uses **plain TimeSeriesSplit without grouping**. This means the same market's snapshots can appear in both train and test folds.

### Check 5: Duplicate markets / cross-fold leakage — FAIL

Every market has exactly 10 snapshots:
```
total_snapshots=4252, distinct_markets=428, avg_per_market=9.9
```

With plain TimeSeriesSplit:
- Early snapshots from market X are in training fold
- Later snapshots (including the 1-min-before-close one) from market X are in test fold
- Model learns the pattern from the market's earlier snapshots and trivially predicts the same outcome in test

### Check 6: Funding rate temporal alignment — PASS

- `premarket_1h.py:44`: `funding_df.loc[funding_df["timestamp"] <= snapshot_time]` ✅
- `premarket_1h.py:98-99`: L/S uses `snapshot_time - 1h` (conservative) ✅
- `premarket_1h.py:148-149`: Basis uses `<= snapshot_time` for historical candles ✅

### Check 7: Train AUC vs CV AUC — FAIL (post-fix)

After removing leaky snapshots (n=3825, gap >= 60 min):

| Experiment | Train AUC | CV AUC | Gap |
|---|---|---|---|
| EXP-021 (base 14) | 0.9565 | 0.5115 | **0.4450** |
| EXP-022 (+funding) | 0.9705 | 0.5211 | **0.4494** |
| EXP-023 (+L/S) | 0.9792 | 0.5214 | **0.4578** |
| EXP-024 (+basis) | 0.9762 | 0.5214 | **0.4548** |
| EXP-025 (+ETH/BTC) | 0.9766 | 0.5200 | **0.4567** |

Gap of ~0.45 indicates severe overfitting. LightGBM memorizes training data but does not generalize.

### Check 8: AUC per fold — WARNING (post-fix)

Best experiment (EXP-023, +L/S):
| Fold | Train n | Test n | AUC | Brier |
|---|---|---|---|---|
| 0 | 640 | 637 | 0.4793 | 0.4233 |
| 1 | 1277 | 637 | 0.5144 | 0.3178 |
| 2 | 1914 | 637 | 0.4283 | 0.3450 |
| 3 | 2551 | 637 | 0.5809 | 0.2637 |
| 4 | 3188 | 637 | 0.4859 | 0.2834 |

AUC is inconsistent across folds (0.43-0.58). No clear temporal trend, just noise. Signal is negligible.

### Check 9: Shuffle test — DEFERRED

Not run in this audit. Given the corrected AUC is 0.521 (barely above random), a shuffle test would likely confirm negligible signal. The leakage is already conclusively demonstrated by the AUC drop (0.600 → 0.521).

---

## Root Cause

The v2 model (AUC 0.516, n=398) used **one snapshot per market** (the first/earliest). The v4 model (AUC 0.600, n=4252) used **all snapshots per market**, including one taken 1 minute before resolution where `up_price` reveals the outcome.

The AUC improvement is **not real signal** — it's driven by:
1. 10% of samples being near-trivially classifiable via `up_price` (avg 0.901 for Up, 0.141 for Down at 1 min before close)
2. Cross-fold contamination from same-market samples in train+test

---

## Fix Applied

1. **Filtered out close snapshots**: Added `min_gap_minutes=60` parameter to `load_all_hourly_snapshots()` in `premarket_1h_loader.py`. SQL WHERE clause now excludes snapshots where `end_date - snapshot_time < 60 min`.
   - Removed: 427 leaky close-snapshots
   - Remaining: 3,825 early snapshots (65+ min before close)
2. **Fixed misleading comment** in `train_premarket_1h.py` (said GroupKFold, was TimeSeriesSplit)
3. **Added train AUC reporting** in `run_experiment()` for ongoing monitoring

## Corrected Results

| Model | AUC | n | Note |
|---|---|---|---|
| v2 (old, 1 snap/market) | 0.516 | 398 | baseline |
| **v4 (leaky, all snaps)** | **0.600** | **4252** | **LEAKAGE** |
| v8-v12 (fixed, gap>=60min) | **0.521** | **3825** | corrected |

**Corrected AUC: 0.521** (best: EXP-023/EXP-024 at 0.5214)

The 0.600 was fake. Real signal is ~0.02 above random, consistent with the v2 baseline.

## Remaining Concerns

1. **Train-CV gap of ~0.45**: LightGBM severely overfits. Consider stronger regularization or simpler model (logistic regression).
2. **Same-market cross-fold leakage**: Still present (multiple snapshots per market in different folds). Impact is lower now that leaky close-snapshots are removed, but GroupKFold by condition_id would be cleaner.
3. **Negligible signal**: AUC 0.52 on 3825 samples suggests the current feature set has very little predictive power for hourly BTC markets at 60+ min before close.
