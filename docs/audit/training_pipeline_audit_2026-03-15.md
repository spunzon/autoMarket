# Training Pipeline Audit — 2026-03-15

## Executive Summary

**4 CRITICAL issues found**, 4 MEDIUM, 3 LOW.

The training loader (`smart_money_5m_loader.py`) has been correctly patched for the postmortem #1 leakage issues. However, **the inference code paths were NOT patched consistently**, creating train/inference mismatches and residual leakage in the paper trading pipeline.

| Severity | Count | Summary |
|----------|-------|---------|
| CRITICAL | 4 | inference.py has 3 unfixed leakage bugs; trading_helpers.py missing basis features |
| MEDIUM | 4 | Zero imputation ambiguity, no class balance check, no overfitting check, correlated CV samples |
| LOW | 3 | Stale docstring, no calibration check, minor temporal feature mismatch |

---

## Issues Found

### CRITICAL-1: inference.py uses end_date for BTC context features

- **File:** `apps/ml/src/decision/inference.py:123`
- **Audit item:** A.3 (BTC context window alignment)
- **Description:** `compute_btc_context_features(klines_df, end_date)` passes the market **close time** to BTC feature computation. The training loader was fixed to use `pre_snap["snapshot_time"]` (T-10m before close), but `inference.py` was never updated.
- **Evidence:**
  ```python
  # inference.py:123 — LEAKY: uses end_date (market close time)
  feats.update(compute_btc_context_features(klines_df, end_date))

  # smart_money_5m_loader.py:274 — FIXED: uses snapshot_time
  feats.update(compute_btc_context_features(klines, pre_snap["snapshot_time"]))
  ```
- **Impact:** When `compute_features_for_market()` is called for backtesting or post-close analysis, BTC returns are computed at market close time — the exact point when BTC price determines the outcome. This is the same leakage pattern from postmortem #1. Used by `paper_trading_tick.py:104`.
- **Fix:** Change line 123 to use the last snapshot's `snapshot_time`, not `end_date`. Also change the kline query (line 96-106) to use `snapshot_time` as the upper bound.

### CRITICAL-2: inference.py uses ALL snapshots for evolution features

- **File:** `apps/ml/src/decision/inference.py:121`
- **Audit item:** A.1, A.5 (Target leakage, evolution features)
- **Description:** `compute_evolution_features(evo_snaps)` uses all snapshots including the last (near-resolution) snapshot. The training loader slices to `evo_snaps[:2]` but `inference.py` does not.
- **Evidence:**
  ```python
  # inference.py:121 — LEAKY: all snapshots (first → last)
  feats.update(compute_evolution_features(evo_snaps))

  # smart_money_5m_loader.py:271 — FIXED: first 2 only
  feats.update(compute_evolution_features(evo_snaps[:2]))
  ```
- **Impact:** `price_momentum` computed as `last["up_price"] - first["up_price"]` where `last` is the resolution snapshot (~0.95 or ~0.05). This is the exact leakage from postmortem #1 — `price_momentum ≈ outcome`. Inflates any model evaluated via this code path.
- **Fix:** Change line 121 to `compute_evolution_features(evo_snaps[:2])`.

### CRITICAL-3: inference.py + paper_trading_tick.py include PnL-leaky features

- **File:** `apps/ml/src/decision/inference.py:127`, `apps/ml/src/workers/paper_trading_tick.py:110`
- **Audit item:** A.4 (Trader stats leakage)
- **Description:** `inference.py` returns all 21 `FEATURE_NAMES` without excluding the 4 PnL features. `paper_trading_tick.py` then uses all 21 features for prediction. The training loader and `trading_helpers.py` both exclude them.
- **Evidence:**
  ```python
  # inference.py:127 — NO EXCLUSION
  return {name: feats.get(name) or 0.0 for name in FEATURE_NAMES}

  # paper_trading_tick.py:110 — USES ALL 21
  x_input = np.array([[features[name] for name in FEATURE_NAMES]])

  # trading_helpers.py:23-29 — CORRECT: excludes PnL features
  EXCLUDED = {"sm5_pnl_weighted_lean", "sm5_avg_pnl_up", "sm5_avg_pnl_down", "sm5_pnl_divergence"}
  CLEAN_FEATURES = [f for f in FEATURE_NAMES if f not in EXCLUDED]
  ```
- **Impact:** PnL from `polymarket_trader_stats` has no temporal cutoff — future PnL leaks into past data. If a model is trained with `build_feature_matrix` (which excludes PnL) but evaluated via `paper_trading_tick.py`, the feature vector dimensions won't match (21 vs 17). If a model is trained WITH PnL features via this path, it has direct leakage.
- **Fix:** Add the same `EXCLUDED` / `CLEAN_FEATURES` filtering to `inference.py`. Update `paper_trading_tick.py` to use `CLEAN_FEATURES` instead of `FEATURE_NAMES`.

### CRITICAL-4: trading_helpers.py missing basis features at inference

- **File:** `apps/ml/src/workers/trading_helpers.py:179-226`
- **Audit item:** D.12 (btc_basis feature)
- **Description:** `compute_features()` in `trading_helpers.py` does NOT call `compute_basis_features()`. The 3 basis features (`sm5_btc_basis`, `sm5_btc_basis_change_15m`, `sm5_btc_funding_premium`) are in `CLEAN_FEATURES` but never computed — they default to 0.0 via `feats.get(f, 0.0) or 0.0`.
- **Evidence:**
  ```python
  # trading_helpers.py:179-226 — compute_features() calls:
  feats.update(compute_holder_features(...))      # ✅
  feats.update(compute_market_features(...))       # ✅
  feats.update(compute_btc_context_features(...))  # ✅
  feats.update(compute_temporal_features_5m(...))  # ✅
  # compute_basis_features() — ❌ MISSING

  # smart_money_5m_loader.py:275 — training INCLUDES basis:
  feats.update(compute_basis_features(klines, perp_klines, pre_snap["snapshot_time"]))
  ```
- **Impact:** The model learns coefficients for basis features during training (with real values), but at live inference these features are always 0.0. This is a **train/inference mismatch** that degrades model predictions. The model's basis feature coefficients are essentially wasted, and the constant-zero input distorts predictions.
- **Fix:** Add `compute_basis_features()` call to `trading_helpers.py:compute_features()`. Requires fetching perp klines at inference time.

---

### MEDIUM-1: Zero imputation hides missing data for some features

- **File:** `apps/ml/src/features/smart_money_5m_loader.py:284`
- **Audit item:** D.11 (Zero imputation)
- **Description:** `feats.get(name, 0.0) or 0.0` replaces both missing keys and `None` values with 0.0. For most features, 0 is a legitimate value (no change, balanced lean). But for some features, 0 is impossible and indicates missing data:

  | Feature | 0 is legitimate? | Notes |
  |---------|-------------------|-------|
  | sm5_btc_volatility_5m | **No** | Std of returns can't be exactly 0 unless all prices identical |
  | sm5_btc_volume_ratio | **No** | Ratio of last/mean volume; 0 = zero last bar volume (extremely unlikely) |
  | sm5_btc_basis | Unlikely | Exact 0 basis is rare |
  | sm5_holder_count | N/A | Filtered by MIN_HOLDERS=2 |
  | sm5_up_concentration | Yes | 0 = all bet Down |
  | sm5_whale_lean | Yes | 0 = balanced |
  | sm5_btc_return_* | Yes | 0 = no change |
  | sm5_hour_sin/cos | Yes | 0 at specific hours |

- **Impact:** Model learns "zero volatility" or "zero volume ratio" as a real state when it actually means missing data. Could create spurious patterns. Postmortem #11 already identified this but the code was not changed.
- **Fix:** Use `np.nan` for missing data and add `SimpleImputer(strategy='median')` to the pipeline before `StandardScaler`. Or explicitly track which features have sufficient coverage.

### MEDIUM-2: No class balance verification or class_weight

- **File:** `apps/ml/src/models/logreg.py:38`
- **Audit item:** E.17 (Class balance)
- **Description:** `LogisticRegression` is initialized without `class_weight`. The training script doesn't print class distribution.
- **Evidence:**
  ```python
  LogisticRegression(max_iter=1000, C=self._C, random_state=42)
  # No class_weight="balanced"
  ```
- **Impact:** If the dataset is imbalanced (e.g., 55% Up / 45% Down due to BTC bull market during training period), the model has a systematic bias. With 5079 samples, even a 52/48 split means 200+ sample imbalance.
- **Fix:** Add `print(f"Class balance: Up={y.sum()}/{len(y)} ({y.mean():.3f})")` to training script. If imbalance >55/45, add `class_weight="balanced"`.

### MEDIUM-3: No train AUC reported — can't detect overfitting

- **File:** `apps/ml/scripts/train_and_save_clean_logreg.py`
- **Audit item:** F.19 (Overfitting check)
- **Description:** The training script reports CV AUC and train Brier score but not train AUC. Cannot compare train AUC vs CV AUC to detect overfitting.
- **Impact:** If train AUC >> CV AUC, the model is overfitting. With LogReg this is less likely than tree models, but with 17 features on correlated data it's still possible.
- **Fix:** Add `train_auc = roc_auc_score(y, train_probs)` and print it alongside CV AUC. Flag if gap > 0.05.

### MEDIUM-4: Correlated samples in CV folds (same-hour BTC features)

- **File:** `apps/ml/scripts/train_and_save_clean_logreg.py:63`
- **Audit item:** B.7 (Data leakage across folds)
- **Description:** Markets closing in the same hour share identical BTC features (btc_return_5m, btc_volatility_5m, etc.). `TimeSeriesSplit` prevents future leakage but doesn't address within-fold correlation. Multiple markets per hour inflate effective sample size.
- **Impact:** CV AUC variance is understated — folds with similar BTC regimes appear more predictable than truly independent predictions. Not direct leakage but optimistic CV estimates.
- **Fix:** Consider `PurgedGroupTimeSeriesSplit` (grouping by hour) or report per-fold sample counts and BTC regime diversity.

---

### LOW-1: Stale docstring in compute_btc_context_features

- **File:** `apps/ml/src/features/smart_money_5m.py:157`
- **Description:** Docstring says `end_time: market end_date` but after the training loader fix, this parameter receives `snapshot_time` (T-10m before close).
- **Fix:** Update docstring to: `end_time: snapshot time (pre-market). Must NOT be end_date.`

### LOW-2: No explicit calibration check

- **File:** `apps/ml/scripts/train_and_save_clean_logreg.py`
- **Audit item:** F.20 (Calibration)
- **Description:** LogReg is generally well-calibrated, but no explicit check. With StandardScaler and potential feature noise, calibration should be verified.
- **Fix:** Add a calibration plot or reliability diagram to the training script output.

### LOW-3: Temporal features use different time references in train vs inference

- **File:** `apps/ml/src/workers/trading_helpers.py:199` vs `apps/ml/src/features/smart_money_5m_loader.py:276`
- **Audit item:** D.10
- **Description:** Training uses `pre_snap["snapshot_time"]` (first snapshot, ~T-10m). Inference uses `market["snapshot_time"]` (latest snapshot, ~T-6m to T-8m). Difference is a few minutes, affecting `hour_sin`/`hour_cos` by <0.02.
- **Impact:** Negligible for cyclic features with 24h period. A few minutes changes sin/cos by ~0.004.
- **Fix:** No action needed — difference is below noise threshold.

---

## Issues Verified as FIXED

### Postmortem #1: price_momentum leakage (FIXED in training loader)
- **File:** `apps/ml/src/features/smart_money_5m_loader.py:271`
- `compute_evolution_features(evo_snaps[:2])` correctly limits to first 2 snapshots
- Snapshots are ordered by `snapshot_time ASC` (query at line 89), so index 0 is chronologically first
- Both snapshots are pre-market (T-10m, T-5m typically) — neither is after close
- **Status:** ✅ Correctly fixed in training loader. ❌ NOT fixed in inference.py (see CRITICAL-2).

### Postmortem #1: BTC context using end_date (FIXED in training loader)
- **File:** `apps/ml/src/features/smart_money_5m_loader.py:274`
- `compute_btc_context_features(klines, pre_snap["snapshot_time"])` uses snapshot_time
- **Status:** ✅ Correctly fixed in training loader. ❌ NOT fixed in inference.py (see CRITICAL-1).

### PnL features excluded (FIXED in training loader + trading_helpers)
- **File:** `apps/ml/src/features/smart_money_5m_loader.py:235-241`
- 4 PnL features correctly excluded: `sm5_pnl_weighted_lean`, `sm5_avg_pnl_up`, `sm5_avg_pnl_down`, `sm5_pnl_divergence`
- Same exclusion applied in `trading_helpers.py:23-29`
- **Status:** ✅ Fixed in training + live inference. ❌ NOT fixed in paper trading inference (see CRITICAL-3).

### TimeSeriesSplit used for CV (VERIFIED)
- **File:** `apps/ml/scripts/train_and_save_clean_logreg.py:63`
- `TimeSeriesSplit(n_splits=5, test_size=288)` — correct temporal splitting
- **Status:** ✅ No future data leaks into training folds.

### Holder data from pre-market snapshot (VERIFIED)
- **File:** `apps/ml/src/features/smart_money_5m_loader.py:249-250`
- `pre_snap = bundle.snapshots[0]` (first snapshot) used for holders
- Holders loaded by snapshot_id, tied to specific snapshot time
- **Status:** ✅ No post-market contamination.

### btc_basis features at snapshot_time (VERIFIED)
- **File:** `apps/ml/src/features/smart_money_5m_loader.py:275`
- `compute_basis_features(klines, perp_klines, pre_snap["snapshot_time"])` uses snapshot_time
- `merge_asof` with `direction="nearest"` aligns perp/spot correctly
- `basis_change_15m` uses 3 candles back — no look-ahead
- **Status:** ✅ No look-ahead bias in training.

---

## Clean Bill of Health

| Component | Status | Notes |
|-----------|--------|-------|
| `smart_money_5m_loader.py` (training) | ✅ Clean | All postmortem fixes correctly applied |
| `smart_money_5m.py` (feature compute) | ✅ Clean | Functions are stateless, no leakage possible |
| `logreg.py` (model class) | ✅ Clean | StandardScaler in Pipeline prevents test-set contamination |
| `train_and_save_clean_logreg.py` (training) | ✅ Clean | TimeSeriesSplit, correct feature exclusion |
| Market filtering | ✅ Clean | `outcome IS NOT NULL` + `DISTINCT ON (condition_id)` |
| Sample size | ✅ Clean | 5079 samples / 17 features = 299x ratio (>>10x threshold) |
| Feature scaling | ✅ Clean | StandardScaler in sklearn Pipeline handles train/test correctly |
| Label definition | ✅ Clean | outcome=1=Up consistent between training and live |
| `compute_basis_features()` | ✅ Clean | Correct timestamp alignment, no look-ahead |
| `compute_holder_features()` | ✅ Clean | Uses pre-market snapshot holders only |

---

## Training/Inference Parity Checklist

Verify before deploying a new model:

- [ ] Training loader and inference code use same snapshot_time (not end_date) for BTC features
- [ ] Training loader and inference code use evo_snaps[:2] (not all snapshots)
- [ ] Training loader and inference code use same CLEAN_FEATURES (same feature exclusions)
- [ ] All features in CLEAN_FEATURES are computed at inference time (none silently default to 0)
- [ ] compute_features() in trading_helpers.py matches build_feature_matrix() in loader
- [ ] After any change to feature engineering, run: `python scripts/verify_feature_parity.py`
