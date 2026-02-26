# Plan: Decision Layer + Paper Trading

**Status:** draft
**Sprint:** 4

## Goal

Build a decision engine that compares model predictions against Polymarket prices, computes edge, sizes positions with fractional Kelly, and executes paper trades. By the end of this sprint, the system should autonomously run hourly prediction→decision→paper-trade cycles and track P&L on the dashboard.

**Prerequisite:** Model accuracy must beat random (>52% with ROC-AUC >0.55) before paper trading has value. If H-001/H-002 experiments don't reach this threshold, Sprint 4 should focus on the infrastructure (decision engine, paper trading, CLOB client) while continuing model research in parallel.

## Approach

### Step 1: Edge Calculator (`src/decision/edge.py`)
- `compute_edge(model_prob: float, market_prob: float) -> EdgeResult`
- EdgeResult: edge (model - market), direction (UP/DOWN), confidence
- Edge is signed: positive = model disagrees with market in a profitable direction
- Handle edge cases: market_prob near 0 or 1, model uncertainty

### Step 2: Kelly Criterion (`src/decision/kelly.py`)
- `kelly_fraction(edge: float, win_prob: float, odds: float) -> float`
- Fractional Kelly (default f=0.25 of full Kelly) for safety
- Max position cap (never bet >5% of bankroll on single trade)
- Returns 0 when edge < minimum threshold (default 2%)

### Step 3: Decision Engine (`src/decision/engine.py`)
- `DecisionEngine` class orchestrating: predict → edge → sizing → action
- Inputs: model prediction, current Polymarket price, bankroll
- Output: `Decision` (action=BET/SKIP, direction, size, edge, reasoning)
- Configurable thresholds: min_edge, max_position, kelly_fraction
- Logging: every decision logged with full context

### Step 4: Paper Trading (`src/decision/paper_trading.py`)
- `PaperTrader` class managing virtual bankroll
- Track: trades, P&L, bankroll history, win/loss
- DB model: `PaperTrade` table (timestamp, direction, size, entry_price, exit_price, pnl)
- Settlement: after 1h, compare actual outcome vs bet
- Statistics: total return, Sharpe ratio, max drawdown, win rate

### Step 5: Polymarket CLOB Client (read-only) (`src/data/collectors/polymarket.py`)
- Extend existing collector with:
  - `fetch_current_btc_price()` → current YES/NO prices for active hourly market
  - `fetch_orderbook_midpoint()` → mid price from CLOB orderbook
- Read-only: no order placement in this sprint
- Rate limiting and error handling

### Step 6: Risk Manager (`src/decision/risk.py`)
- `RiskManager` class with configurable limits:
  - Daily loss limit (default: -5% of starting bankroll)
  - Max consecutive losses before pause (default: 5)
  - Max drawdown from peak (default: -10%)
  - Circuit breaker: halt all trading if limits breached
- Returns ALLOW/DENY for each proposed trade

### Step 7: API Endpoints (`src/api/routes/decision.py`)
- `GET /api/v1/decision/latest` — last decision + reasoning
- `GET /api/v1/paper-trading/summary` — P&L, win rate, trade count
- `GET /api/v1/paper-trading/history` — paginated trade history
- `GET /api/v1/risk/status` — current risk limits and breach status

### Step 8: Dashboard Integration (`apps/web/`)
- Paper trading P&L chart (cumulative return over time)
- Decision history table (timestamp, direction, size, edge, outcome)
- Risk status indicator (green/yellow/red)
- Edge distribution histogram

### Step 9: Worker Integration (`src/workers/`)
- Scheduled job: every hour at :05 (after candle close)
  1. Fetch latest Polymarket price
  2. Run model prediction
  3. Compute edge → Kelly sizing → risk check
  4. Execute paper trade (or skip)
  5. Settle previous hour's trade
- APScheduler cron trigger, retry on failure

### Step 10: Integration Tests
- End-to-end: mock Polymarket prices → predict → decide → paper trade → settle
- Edge calculator: verify edge computation with known inputs
- Kelly: verify sizing for various edge/odds combinations
- Risk manager: verify circuit breaker triggers
- Paper trader: verify P&L accounting
- API: verify all endpoints return correct schema

## Validation Criteria

- [ ] `make validate` passes
- [ ] Edge calculator correctly computes edge for known scenarios
- [ ] Kelly sizing respects max position and min edge constraints
- [ ] Paper trader tracks P&L with correct settlement
- [ ] Risk manager halts trading when limits breached
- [ ] Hourly worker executes full prediction→decision→trade cycle
- [ ] Dashboard shows paper trading history and P&L
- [ ] All endpoints return correct schema and data
- [ ] Integration tests pass against Docker

## Escalation Items

- [ ] **Minimum edge threshold:** 2% default — should this be higher (5%) given model uncertainty?
- [ ] **Kelly fraction:** 0.25 default — conservative enough for early paper trading?
- [ ] **Real trading (Sprint 5):** When to transition from paper to real? Minimum paper trading track record?
- [ ] **Multi-market support:** Should decision layer handle multiple concurrent BTC hourly markets or just the next one?

## Progress Log

| Date | Agent | Update |
|------|-------|--------|
| 2026-02-20 | claude | Plan created (draft). Prerequisite: model accuracy >52%. Current: 43.5% (EXP-002). H-001 regime features show promise, H-002 funding refuted. Need more data before Sprint 4 execution has value. |
| 2026-02-26 | claude | Implemented paper trading pipeline for 5m smart money model. DB model + migration, queries, risk params, decision logic (decide_trade, compute_pnl), inference (single-market 21-feature computation), worker tick (predict + trade + settle every 1m), API endpoints (3 routes), training script, GradientBoostPredictor model_name_override. 23 new tests, 307 total pass. Focused on 5m markets (sm5_lightgbm) rather than hourly — adapting plan to available data pipeline. |
