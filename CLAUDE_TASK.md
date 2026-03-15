# Task: Fix 4 Critical Audit Issues + Document

Fix all 4 CRITICAL issues found in docs/audit/training_pipeline_audit_2026-03-15.md.
Read that file first for full context.

## Fix 1: inference.py — use snapshot_time for BTC context (CRITICAL-1)

File: apps/ml/src/decision/inference.py line ~123

The function compute_features_for_market() calls:
  compute_btc_context_features(klines_df, end_date)  ← WRONG: end_date is resolution time

Fix: Use the last snapshot's snapshot_time instead of end_date. 
- The function likely receives a list of snapshots. Use snapshots[-1]["snapshot_time"] or the most recent pre-market snapshot time.
- Also fix the kline query upper bound to use snapshot_time, not end_date.

Pattern to follow: smart_money_5m_loader.py line 274:
  feats.update(compute_btc_context_features(klines, pre_snap["snapshot_time"]))

## Fix 2: inference.py — evolution features [:2] only (CRITICAL-2)

File: apps/ml/src/decision/inference.py line ~121

Change:
  feats.update(compute_evolution_features(evo_snaps))
To:
  feats.update(compute_evolution_features(evo_snaps[:2]))

Pattern: smart_money_5m_loader.py line 271

## Fix 3: inference.py + paper_trading_tick.py — exclude PnL features (CRITICAL-3)

Files: 
- apps/ml/src/decision/inference.py line ~127
- apps/ml/src/workers/paper_trading_tick.py line ~110

In inference.py, the return statement should use CLEAN_FEATURES (not FEATURE_NAMES).
Import CLEAN_FEATURES from trading_helpers or define same exclusion set locally.

In paper_trading_tick.py, use CLEAN_FEATURES when building the feature vector for prediction.

Pattern to follow: apps/ml/src/workers/trading_helpers.py lines 23-29 where CLEAN_FEATURES is defined.

## Fix 4: trading_helpers.py — add basis features at inference (CRITICAL-4)

File: apps/ml/src/workers/trading_helpers.py, function compute_features()

The function currently does NOT call compute_basis_features(). 
The trained model expects sm5_btc_basis, sm5_btc_basis_change_15m, sm5_btc_funding_premium in the feature vector.
Without them, they default to 0.0 — train/inference mismatch.

Fix:
1. Add perp klines fetching to trading_helpers.py:
   - Add function fetch_btc_perp_klines(db, end_time) similar to existing fetch_btc_klines()
   - Query: SELECT timestamp, close, volume FROM raw_klines WHERE symbol='BTCUSDT_PERP' AND interval='5m' AND timestamp <= :t ORDER BY timestamp DESC LIMIT 20

2. Update compute_features() signature to accept db=None parameter (already done in recent commit)
3. If db is not None, fetch perp klines and call compute_basis_features()

Pattern: smart_money_5m_loader.py lines 275-276:
  feats.update(compute_basis_features(klines, perp_klines, pre_snap["snapshot_time"]))

Also update live_trading_tick.py to pass db= to compute_features() (already done per recent commit — verify).

## After all 4 fixes

1. Run training to get updated AUC (fixes should NOT change training AUC since training was already correct):
   docker compose exec ml-api python scripts/train_and_save_clean_logreg.py

2. Run full test suite:
   docker compose exec ml-api python -m pytest apps/ml/tests/ -x -q

3. Add a "Training/Inference Parity Checklist" section to docs/audit/training_pipeline_audit_2026-03-15.md:
   A checklist developers must verify before deploying a new model:
   - [ ] Training loader and inference code use same snapshot_time (not end_date) for BTC features
   - [ ] Training loader and inference code use evo_snaps[:2] (not all snapshots)
   - [ ] Training loader and inference code use same CLEAN_FEATURES (same feature exclusions)
   - [ ] All features in CLEAN_FEATURES are computed at inference time (none silently default to 0)
   - [ ] compute_features() in trading_helpers.py matches build_feature_matrix() in loader
   - [ ] After any change to feature engineering, run: python scripts/verify_feature_parity.py

4. Create apps/ml/scripts/verify_feature_parity.py — a script that:
   - Loads a real market from DB
   - Computes features via training path (smart_money_5m_loader build_feature_matrix)
   - Computes features via inference path (trading_helpers compute_features)
   - Compares the two feature vectors (they must match within floating point tolerance)
   - Prints PASS or lists mismatching features
   - Exits with code 1 if any mismatch

5. Update docs/postmortem/sprint5-live-trading-postmortem.md — add issue #12:
   "Inference/Training code divergence — fixes applied to training loader were not mirrored in inference.py and paper_trading_tick.py"

6. Commit:
   git add -A
   git commit -m "fix: audit CRITICAL-1..4 — inference/training parity

   - inference.py: use snapshot_time (not end_date) for BTC context features
   - inference.py: evolution features limited to evo_snaps[:2]  
   - inference.py + paper_trading_tick: use CLEAN_FEATURES (exclude PnL)
   - trading_helpers: add compute_basis_features() call at inference
   - scripts/verify_feature_parity.py: automated parity check
   - docs: training/inference parity checklist added to audit report
   - docs: postmortem #12 added"

7. Push: git push

8. Run: openclaw system event --text "Audit fixes done. 4 critical issues patched. Feature parity verified. AUC post-fix: [result]." --mode now
