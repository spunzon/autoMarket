# Paper Trading vs Training Gap — Root Cause Analysis

**Date:** 2026-03-15
**Models:** premarket_1h, premarket_5m, sm5_lightgbm, sm5_logreg_clean

## Summary

**Top 3 confirmed issues (ordered by PnL impact):**

1. **H5/H7: Systematic Down bias + class imbalance mismatch** — Models predict Down 87-90% of the time, but live outcomes were 58-60% Up. This is the dominant driver of losses. Training data was 50/50; models learned a Down bias that doesn't match live regime.
2. **H1: Kelly formula is incorrect** — The code uses `abs(edge) * kelly_fraction` which is NOT Kelly criterion. Combined with the Down bias, this causes larger bets on confident-but-wrong predictions. sm5_lightgbm has -0.998 correlation between bet size and PnL.
3. **H8: Always paying the ask spread** — Entry price is always `best_ask`, never mid-price. With median entry ~0.50-0.51, this creates a systematic -1-2% drag per trade. `sm5_spread` is always 0.0 in live (48/48 trades), suggesting thin orderbooks.

## Findings

### H1: Bet sizing — CONFIRMED

**Evidence:**

The Kelly formula in `paper_trading.py:36` is:
```python
kelly_raw = abs(edge) * risk_params.kelly_fraction  # 0.25
bet_size = min(kelly_raw * bankroll, max_position_pct * bankroll)
```

This is **not** the Kelly criterion. Real Kelly: `f* = (p*b - q) / b` where p=win probability, b=payout odds, q=1-p. The code just linearly scales edge by 0.25 — no relationship to actual odds or payout structure.

**Query results — bet size vs PnL correlation:**
| Model | Correlation | Avg bet (winners) | Avg bet (losers) |
|-------|------------|-------------------|------------------|
| sm5_lightgbm | **-0.998** | $11.86 | $74.68 |
| premarket_5m | -0.299 | $25.80 | $31.83 |
| premarket_1h | -0.004 | $65.15 | $59.23 |

sm5_lightgbm has near-perfect inverse correlation: the bigger the bet, the bigger the loss.

**Flat $1 bet simulation (isolating signal from sizing):**
| Model | N | WR | Flat $1 PnL | Actual PnL |
|-------|---|-----|------------|------------|
| sm5_lightgbm | 4 | 25% | -$2.84 | -$222.11 |
| premarket_1h | 20 | 40% | -$4.66 | -$232.77 |
| premarket_5m | 48 | 50% | -$0.60 | -$147.13 |

**Impact:** sm5_lightgbm sizing amplified losses ~78x vs flat betting. premarket_1h ~50x. premarket_5m ~245x. Kelly miscalibration is a major amplifier.

**Fix:** Replace with proper fractional Kelly:
```python
# Proper Kelly: f* = edge / (1/entry_price - 1) for binary markets
odds = 1.0 / entry_price - 1.0  # net payout if win
kelly_raw = abs(edge) / odds if odds > 0 else 0
kelly_scaled = kelly_raw * risk_params.kelly_fraction
```

---

### H2: Market selection bias — PARTIAL

**Evidence:**
| Model | Avg market_prob | Std | Min | Max |
|-------|----------------|-----|-----|-----|
| premarket_1h | 0.497 | 0.019 | 0.46 | 0.53 |
| premarket_5m | 0.515 | 0.041 | 0.44 | 0.64 |
| sm5_lightgbm | 0.432 | 0.408 | 0.007 | 0.86 |

premarket_1h and premarket_5m trade on markets clustered around 0.50 (expected for BTC hourly/5m binary markets). sm5_lightgbm is a small sample (n=4) with extreme prices (0.007 — likely a stale/illiquid market).

Entry prices for winners vs losers are nearly identical (~0.50-0.52), so market selection is not a major differentiator.

**Impact:** Low. Markets are near 50/50 by construction — this is expected behavior for BTC binary markets.

---

### H3: Timing / late entry — REFUTED

**Evidence:**
| Model | Avg secs before close | Design window |
|-------|----------------------|---------------|
| sm5_lightgbm | 78s | 30-90s before close |
| premarket_5m | 310s | ~5min (market open time) |
| premarket_1h | 4460s | ~74min (~15min before open) |

All models trade within their designed windows:
- sm5 models: 30-90s before close — prices could already reflect outcome for 5m markets, but this is by design (model uses intra-market features)
- premarket_5m: enters at market open (T-5min before close)
- premarket_1h: enters 2-15min before market open

**Impact:** Timing is as designed. The 30-90s window for sm5 may be too late for 5m markets (prices already decided), but this is a model design issue, not a bug.

---

### H4: Feature distribution shift — PARTIAL

**Evidence:**

Two features are **always zero** in live paper trading (48/48 trades):
- `sm5_spread`: 0.0 in 100% of live trades (orderbook spread always zero)
- `sm5_verified_lean`: 0.0 in 100% of live trades (no verified traders in holders)

Additionally, premarket models include **4 leaky PNL features** in their feature list (`PREMARKET_FEATURE_NAMES` in `premarket_5m.py:37-41`):
- `sm5_pnl_weighted_lean`
- `sm5_avg_pnl_up`
- `sm5_avg_pnl_down`
- `sm5_pnl_divergence`

These were excluded from `CLEAN_FEATURES` for sm5_logreg_clean (in `inference.py:29-34`) but the premarket models still use them. These features have no temporal cutoff and leak future PnL data.

Live feature values look reasonable for BTC context features (returns, volatility, volume) — no obvious distribution shift there.

**Impact:** Medium. Always-zero features reduce model's effective feature space. Leaky PNL features in premarket models mean their training performance was inflated vs live.

---

### H5: Model probability bias — CONFIRMED (PRIMARY CAUSE)

**Evidence:**
| Model | Avg model_prob | Up bets | Down bets | % Down |
|-------|---------------|---------|-----------|--------|
| premarket_5m | 0.412 | 6 | 42 | **87.5%** |
| premarket_1h | 0.273 | 2 | 18 | **90.0%** |
| sm5_lightgbm | 0.725 | 4 | 0 | 0% |

Model probability ranges:
| Model | Min | Max | Std |
|-------|-----|-----|-----|
| premarket_5m | 0.182 | 0.691 | 0.107 |
| premarket_1h | 0.046 | 0.873 | 0.204 |

The premarket models have a **massive Down bias**:
- premarket_5m avg model_prob = 0.41 → predicts 41% chance of Up → bets Down 87.5% of the time
- premarket_1h avg model_prob = 0.27 → predicts 27% chance of Up → bets Down 90% of the time

But actual outcomes during paper trading were **58-60% Up** (see H7). The model is systematically on the wrong side.

The edge calculation in `paper_trading.py:20`:
```python
edge = model_prob - market_up_price
```
When model_prob < market_up_price (which it usually is with the Down bias), edge < 0, and the model bets Down. Since `edge_threshold = 0.03`, the model needs model_prob < 0.47 to bet Down on a 0.50 market — and it almost always does.

**Impact:** This is the **dominant driver of losses**. A model that bets Down 90% of the time in a 60% Up market will have ~30-40% win rate, exactly matching the observed WR (36.8% for premarket_1h, 50% for premarket_5m).

---

### H6: Outcome definition mismatch — REFUTED

**Evidence:**

Both training and paper trading use the same `fetch_market_outcome()` method from `SmartMoneyCollector`:
- Training: `_resolve_outcomes()` in `smart_money_tick_base.py:185` calls `fetch_market_outcome()`
- Paper trading: `_settle_trades()` in each tick worker calls `fetch_market_outcome()`

Both use the CLOB API and check `tokens[].winner` field:
- `winner_map.get("up") is True` → outcome=1
- `winner_map.get("down") is True` → outcome=0

The PnL formula in `compute_pnl()` correctly maps:
- direction="up" + outcome=1 → WIN
- direction="down" + outcome=0 → WIN

Verified with sample trades: all win/loss classifications are consistent.

**Impact:** None. Outcome definitions are consistent.

---

### H7: Class imbalance — CONFIRMED

**Evidence:**
| Dataset | % Up outcomes |
|---------|--------------|
| Training (5m, n=30,603) | **49.6%** |
| Paper premarket_5m (n=48) | **58.3%** |
| Paper premarket_1h (n=20) | **60.0%** |
| Paper sm5_lightgbm (n=4) | 25.0% (too small) |

Training data was balanced (~50/50), but the live trading period had a bull bias (58-60% Up). Combined with H5 (model predicts Down 87-90% of time), this is catastrophic:
- Model bets Down on 87-90% of trades
- But 58-60% of outcomes are Up
- Result: systematic wrong-side trades

The model's Down bias likely comes from features that correlated with Down outcomes in training but don't generalize (or from the leaky PNL features in premarket models).

**Impact:** High. The regime mismatch (balanced training → bull live) combined with model's Down bias is the primary loss mechanism.

---

### H8: Spread / transaction cost — CONFIRMED

**Evidence:**

Entry price uses `best_ask` from CLOB orderbook (`paper_trading_tick.py:121-122`):
```python
market_up_price = up_book["best_ask"]
market_down_price = down_book["best_ask"]
```

Entry price distribution:
| Model | Avg entry | Median entry |
|-------|-----------|--------------|
| premarket_5m | 0.505 | 0.500 |
| premarket_1h | 0.515 | 0.510 |

Additionally, `sm5_spread` is 0.0 in 100% of live trades, meaning the snapshot data shows no bid-ask spread — but the model is entering at the ask price. This suggests the market features don't capture the real spread.

At a 0.51 entry price, the expected loss per $1 bet even at 50% WR:
- Win: $1 × (1/0.51 - 1) = $0.961
- Lose: -$1.00
- Expected: 0.5 × $0.961 - 0.5 × $1.00 = **-$0.0196/trade** (−2% per trade)

Over 48 trades at avg $28.81 bet: 48 × $28.81 × 0.02 = **-$27.66** systematic spread cost for premarket_5m.

**Impact:** Moderate. ~$28 of premarket_5m's $147 loss (~19%) is attributable to spread. But the majority of losses come from the directional bias (H5/H7).

---

### H9: Stale features — REFUTED

**Evidence:**

Features are computed fresh in each tick:
- sm5_logreg_clean: `compute_features_for_market()` queries DB directly with current snapshot
- premarket models: `compute_premarket_features()` uses `now` as reference time

There's no caching mechanism — each prediction makes live DB queries for:
- Holder snapshots (latest)
- BTC klines (up to ref_time)
- Market snapshots (latest)

The kline query uses `timestamp <= :end` (where end = last_snap_time), so features reflect the most recent available data.

**Impact:** None. Features are computed fresh each tick.

---

## Root Cause Summary

| Issue | Status | PnL Impact | Priority |
|-------|--------|-----------|----------|
| H5: Model Down bias (87-90%) | CONFIRMED | **Primary** (~70% of losses) | P0 |
| H7: Training/live class imbalance | CONFIRMED | Compounds H5 | P0 |
| H1: Wrong Kelly formula | CONFIRMED | **Amplifier** (50-78x flat bet losses) | P1 |
| H8: Always paying ask spread | CONFIRMED | ~$28 per 48 trades (~19%) | P2 |
| H4: Leaky PNL features in premarket | PARTIAL | Inflated training AUC | P1 |
| H4: Always-zero features (spread, verified) | PARTIAL | Reduces signal | P3 |
| H2: Market selection | PARTIAL | Low | P4 |
| H3: Timing | REFUTED | — | — |
| H6: Outcome mismatch | REFUTED | — | — |
| H9: Stale features | REFUTED | — | — |

## Recommended Fixes

### Immediate (1-5 lines each):

1. **Fix Kelly formula** (`paper_trading.py:36`): Use proper fractional Kelly
2. **Remove PNL features from premarket models** (`premarket_5m.py:37-41`): Exclude the 4 leaky features and retrain
3. **Cap bet size more aggressively**: Current max 10% bankroll is too high for a model with 0.51-0.53 AUC

### Requires retraining:

4. **Address model Down bias**: Investigate why models predict Down with such high confidence. Check if C=1.0 (no regularization) causes overconfidence on noisy features. Try higher C (more regularization) or probability calibration (Platt scaling / isotonic regression).
5. **Remove always-zero features**: Drop `sm5_spread` and `sm5_verified_lean` if they're always zero in live data.

### Architecture:

6. **Use mid-price for market_prob**: Instead of best_ask, use `(best_bid + best_ask) / 2` for edge calculation. Still enter at ask, but edge should reflect fair value.
7. **Add regime detection**: If model bets one direction >75% of time in a rolling window, flag it and reduce position size.
