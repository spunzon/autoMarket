# autoMarket — Project Changelog

Registro cronológico de avances, decisiones y cambios del proyecto.

---

## 2026-03-15

### feat: BTC touch market v1 — full feature engineering + training pipeline

- Enriched `btc_touch_markets` table: 8 new columns (btc_return_7d/30d, momentum, vol_ratio, Deribit IV, BS-with-drift)
- Alembic migration `touch_002` for new columns
- Rewrote `build_touch_dataset.py`: enriched feature computation (BS with drift, BTC returns, vol regime, Deribit IV)
- New `touch_market_features.py`: feature matrix builder with 12 features (TOUCH_FEATURE_NAMES)
- New `train_touch_model.py`: LogReg + LightGBM training, TimeSeriesSplit CV, calibration, shuffle test, edge analysis, model registration
- Updated `touch_market_tick.py`: active market collection now computes all enriched features
- Leakage audit: all features use creation_date (not end_date), shuffle test validates no spurious signal

### feat: BTC touch market model — series 10016 (Bitcoin Hit Price Monthly)

- New market type: barrier options ("Will BTC hit $X by month end?")
- Black-Scholes touch probability formula (Rubinstein & Reiner 1991)
- `btc_touch_markets` table + Alembic migration (`touch_001`)
- Gamma API collector for series 10016 with pagination
- Features module: `src/features/touch_model.py` (BS prob, volatility computation)
- Integrated into collector worker (6h polling for active markets)
- Analysis script: `scripts/build_touch_dataset.py` (fetch, compute, analyze, save)
- H-028 hypothesis registered, EXP-026 infrastructure experiment logged
- Refactored collector rate-limit guards into generic `_should_fetch()` / `_last_fetch` dict

### research: Polymarket universe scan — 1,238 series, 3,822 markets

- Scanned ALL active Polymarket series via Gamma API (1,238 series, top 50 by volume explored in detail)
- Categorized 3,822 markets across 4 strategies: prediction (A), intraday (B), market making (C), arbitrage (D)
- **205 markets** qualify for intraday trading, **93** for market making
- Top opportunity series: Bitcoin Monthly (7.6), Bitcoin Weekly (7.6), ETH Monthly (7.2), FOMC (7.0)
- CLOB trades endpoint requires auth (401) — price-history endpoint works
- Report: `docs/analysis/polymarket_universe_scan_2026-03-15.md`
- Raw data: `docs/analysis/raw_scan_data.json`
- Script: `apps/ml/scripts/polymarket_universe_scan.py`

### audit: premarket_1h v4 LEAKAGE FOUND — AUC 0.600 was fake

- **Leakage source**: 427/4252 snapshots taken 1 min before market close had `up_price` encoding the outcome (avg 0.901 for Up, 0.141 for Down)
- **Fix**: Added `min_gap_minutes=60` filter to `load_all_hourly_snapshots()` — excludes snapshots < 60 min before close
- **Corrected AUC: 0.521** (was 0.600). Real signal is ~0.02 above random, consistent with v2 baseline (0.516)
- All experiments (EXP-021 to EXP-025) show train AUC ~0.97 vs CV AUC ~0.52 → severe overfitting
- Fixed misleading comment in training script (said GroupKFold, was TimeSeriesSplit)
- Full audit report: `docs/audit/premarket_1h_v4_audit_2026-03-15.md`

### research: EXP-021 to EXP-025 — 1h market experiments

- **EXP-021**: Retrained premarket_1h with ALL 4,252 snapshots (was 398) → AUC 0.5853 (+0.069) ⚠️ LEAKY
- **EXP-022**: Added funding rate features (4) → **AUC 0.5998** (+0.0145) ⚠️ LEAKY — v4 activated then invalidated
- **EXP-023**: Added L/S ratio features (4) → AUC 0.5744 ⚠️ LEAKY
- **EXP-024**: Added 1h basis features (3) → AUC 0.5780 ⚠️ LEAKY
- **EXP-025**: Added ETH/BTC features (3) → AUC 0.5819 ⚠️ LEAKY
- Created `src/features/premarket_1h.py` (14 new feature functions) and `premarket_1h_loader.py` (batch data loader for 1h model)
- Updated paper trading tick to dynamically compute new features based on active model's feature set
- Key insight: funding rate is useful for 1h Polymarket prediction despite being useless for kline-based prediction (H-002)

### feat: Backfill 4h klines + add to continuous collector

- Created `scripts/backfill_4h_klines.py`: backfills 365 days of BTCUSDT 4h, ETHUSDT 4h (spot), and BTCUSDT_PERP 4h (futures) klines; also backfills BTCUSDT 15m if < 1000 rows exist
- Added 4h interval to continuous spot collector (`collector.py`): BTC 4h + ETH 4h
- Added 4h interval to continuous perp collector (`collector_new_data.py`): BTCUSDT_PERP 4h
- Updated test assertions for new kline job count

### research: EXP-020 — Extended signal scan + derived features + alt architectures

- Extended `scan_hypotheses.py` with `--extended` flag: scans 7 derived signal categories (rolling taker imbalance, funding momentum, VWAP deviation, ETH/BTC spread, feature interactions, OI change rate, L/S ratio momentum)
- Extended scan found 12 approved signals: strongest is vwap_deviation (ρ=+0.273), taker_imbalance_3c (ρ=+0.167), taker_imbalance_5c (ρ=+0.112)
- Added 9 new features: 3 rolling taker imbalance, VWAP deviation, 2 OI change rate, 3 feature interactions
- Created `smart_money_5m_derived.py` to keep files under 300-line limit
- Trained 3 model variants: sm5_logreg_clean v7 (AUC=0.5142), sm5_logreg_poly (AUC=0.5171), sm5_lgbm_light (AUC=0.5002)
- **Result: No improvement over baseline (0.5286).** Scanner correlations don't translate to Polymarket model improvement due to different prediction targets (raw klines vs pre-market snapshots)
- All saved to registry but baseline remains active

### feat: EXP-019 — Taker buy/sell volume features

- Added 3 features: `btc_taker_buy_ratio`, `btc_taker_sell_ratio`, `btc_taker_imbalance`
- From AUTO-001 (taker_buy_volume ρ=+0.093) and AUTO-002 (taker_sell_volume ρ=-0.080)
- Leakage audit PASS: same candle as btc_return_5m, no look-ahead
- Retrained sm5_logreg_clean → v6, CV AUC=0.5286 (train AUC=0.5450, gap=0.016)
- All 3 features have consistent coefficients (|coef|=0.0166)

### feat: Hypothesis automation system (Phase 1)

- `scripts/scan_hypotheses.py`: statistical scanner that joins signal tables to outcomes via merge_asof, computes Spearman correlation + MI + p-value, and filters by quality gates (|ρ|>0.03, p<0.05, n≥500, leakage risk)
- `docs/hypotheses/queue.json`: structured hypothesis queue with auto-generated IDs
- `docs/hypotheses/EXPERIMENTS.md`: complete experiment registry (EXP-001 through EXP-018)
- `docs/hypotheses/scan_2026-03-15.md`: first scan report
- `scripts/run_experiment.py`: Phase 2 skeleton for automated experiment execution
- First scan found 2 approved hypotheses: taker_buy_volume (ρ=+0.093) and taker_sell_volume (ρ=-0.080)

### fix: Kelly criterion corrected for binary markets

- Replaced incorrect Kelly `abs(edge) / odds * fraction` with proper `f* = (p*b - q) / b` formula
- Previous formula amplified losses 78-245x vs flat betting (gap analysis H1)
- Now uses win probability p, net payout odds b, and proper clamping to [0, max]

### analysis: Paper trading vs training gap — root cause analysis

- Full 9-hypothesis investigation with SQL evidence and code review
- **H5/H7 CONFIRMED (Primary):** Models predict Down 87-90% of time but live outcomes 58-60% Up — systematic wrong-side bias
- **H1 CONFIRMED:** Kelly formula was `abs(edge) * 0.25` (not real Kelly). Fixed to `edge / odds * fraction`. sm5_lightgbm had -0.998 bet/PnL correlation
- **H8 CONFIRMED:** Always paying ask spread (not mid-price), ~2%/trade systematic drag
- **H4 PARTIAL:** Premarket models still used 4 leaky PNL features — now excluded from PREMARKET_FEATURE_NAMES
- Fixes applied: proper Kelly formula, removed leaky PNL features from premarket, reduced max position 10%→5%
- Report: `docs/analysis/paper_vs_training_gap_2026-03-15.md`

### fix: Audit CRITICAL-1..4 — inference/training parity

- Verified all 4 CRITICAL code fixes are in place (inference.py, paper_trading_tick.py, trading_helpers.py)
- Created `scripts/verify_feature_parity.py` — automated parity check between training and inference paths
- Added Training/Inference Parity Checklist to `docs/audit/training_pipeline_audit_2026-03-15.md`
- Added postmortem issue #12: inference/training code divergence

### audit: Training pipeline audit — 4 CRITICAL fixes

- Full audit of training pipeline for data leakage, label errors, temporal issues (20 checklist items)
- **CRITICAL-1,2,3 FIXED:** `inference.py` had 3 unfixed leakage bugs (end_date for BTC features, all snapshots for evolution, PnL features not excluded) — now aligned with training loader
- **CRITICAL-4 FIXED:** `trading_helpers.py` was missing `compute_basis_features()` at inference — basis features were always 0.0 in live predictions
- **MEDIUM FIXES:** Added class balance print and train AUC vs CV AUC overfitting check to training script
- **LOW-1 FIXED:** Stale docstring in `compute_btc_context_features()` referenced end_date instead of snapshot_time
- Audit report: `docs/audit/training_pipeline_audit_2026-03-15.md`

### research: EXP-018 — BTC basis features (perp/spot) + retrain sm5_logreg_clean v4

- Added `btc_basis`, `btc_basis_change_15m`, `btc_funding_premium` to `smart_money_5m.py` via `compute_basis_features()`
- Updated `smart_money_5m_loader.py` to fetch BTCUSDT_PERP 5m klines and pass them through the feature pipeline
- CV AUC improved from 0.5007 → **0.5322** (+0.0315) — largest single-experiment delta in sm5 pipeline
- Feature correlations with target: btc_basis/btc_funding_premium +0.041, btc_basis_change_15m +0.024
- Model saved as `sm5_logreg_clean v4` (5 079 samples, 20 clean features)
- Registered H-026 hypothesis in `hypotheses.md`

### feat: EXP-018 — New Data Collectors (orderbook, perp klines, liquidations, deribit)

- Created `src/data/collectors/orderbook.py` — Binance spot order book depth collector with imbalance metrics at 0.5%, 1%, 2% bands
- Created `src/data/collectors/deribit.py` — Deribit BTC options collector computing put/call ratio, 25-delta IV skew, ATM IV
- Created `src/data/collectors/liquidations.py` — Authenticated Binance futures liquidations collector (forceOrders with API key)
- Extended `BinanceCollector.fetch_perp_klines()` — BTCUSDT perpetual futures klines stored as symbol='BTCUSDT_PERP' in raw_klines
- Wired all new collectors into `collector_new_data.py` (perp 5m/15m/1h, orderbook every tick, liquidations every tick, deribit every 5 ticks)
- Updated `backfill_btc_perp.py` to include 15m interval (default: 5m,15m,1h for 180 days)
- Alembic migration `exp018_001` creates `raw_orderbook` and `raw_deribit_options` tables
- SQLAlchemy models + insert queries for both new tables (in `queries_new_data.py`)
- Tests: `test_orderbook_collector.py` (imbalance computation, empty books), `test_deribit_collector.py` (parsing, summary, empty results)

---

## 2026-03-14

### feat: Sprint 5.4 — Monitoring & Validation Report

- Created `scripts/paper_validation_report.py` — go/no-go checkpoint evaluating 5 criteria (win rate ≥ 55%, P&L > 0, N trades ≥ 100, max drawdown ≤ 30%, AUC 7d ≥ 0.58) with clear PASS/FAIL table, GO/NO-GO verdict, and activation instructions
- Created `scripts/daily_trading_summary.py` — daily P&L report for Telegram: paper + live stats, backtest comparison ($950/day), model drift (AUC 7d)
- Created `src/api/routes/trading.py` — `GET /api/v1/trading/status` endpoint returning live_trading_enabled, bankrolls, P&L today, open trades, win rates 7d, last_trade_at
- Registered trading router in FastAPI main app
- 15 new tests: 9 paper_validation_report (zero trades, all-pass GO, failing win rate NO-GO, drawdown, AUC manual, insufficient trades) + 3 trading status API (empty defaults, with data, live enabled flag) + 3 AUC unit tests
- Verified in Docker: validation report runs (2 settled trades → NO-GO as expected), daily summary runs, trading/status endpoint returns live data
- Full suite: 390 passed (1 pre-existing file-size failure, 1 skipped)

### feat: Sprint 5.3 — Live Trading Worker (dry-run mode)

- Created `src/trading/notifier.py` — TelegramNotifier with graceful degradation (logs when unconfigured), rate limiting (5 msgs/min via deque), and 4 notification types (trade, settlement, daily summary, circuit breaker)
- Created `src/workers/live_trading_tick.py` — live trading worker (264 lines) that runs every 60s: settles resolved trades, updates open fills via CLOB (live only), runs risk check, detects markets in 8-13 min window, predicts with sm5_logreg_clean, sizes bets (Kelly 0.25, MAX_BET=$25), and places orders (or logs DRY RUN)
- Extracted `src/workers/trading_helpers.py` — shared data-fetching and bet-sizing functions (keeps both workers under 300 lines)
- Registered `live_trading_tick` in collector.py (1 min interval, 55s offset)
- 15 new tests: 8 notifier (graceful degradation, rate limiting) + 7 live trading (dry-run, circuit breaker, settlement P&L win/lose, compute_bet)
- Full suite: 378 passed (1 pre-existing file-size failure, 1 skipped)
- Dry-run verified in Docker: worker executes, finds markets, skips duplicates, no CLOB calls

### feat: Sprint 5.2 — Order Lifecycle (live_trades, order_tracker, risk_manager)

- Created `LiveTrade` model in `src/data/db/models.py` with 21 columns (id, condition_id, series_id, order_id, direction, model fields, fill tracking, status, outcome, pnl, is_dry_run, timestamps)
- Alembic migration `live_trading_001` — creates `live_trades` table in PostgreSQL
- Fixed broken Alembic revision chain (smart_money_001 referenced missing base revision)
- Created `src/trading/order_tracker.py` — 7 functions: insert_live_trade, update_fill_status, settle_live_trade, get_open_trades, get_unsettled_trades, get_daily_pnl, get_total_pnl
- Created `src/trading/risk_manager.py` — RiskManager class with can_place_trade, get_exposure_summary, trigger_circuit_breaker (reads limits from env vars)
- 25 unit tests (15 order_tracker + 10 risk_manager) using SQLite in-memory — all passing
- Full suite: 363 passed (1 pre-existing file-size failure)

### feat: Sprint 5.1 — CLOB Integration (Polymarket trading infra)

- Added `py-clob-client` dependency to pyproject.toml
- Created `src/trading/` module: wallet.py (key management, balance queries) + clob_client.py (order placement/cancellation/status wrapper)
- Created `scripts/setup_wallet.py` for wallet verification (handles missing key gracefully)
- Added Polymarket trading env vars to docker-compose.yml (all empty/placeholder, LIVE_TRADING_ENABLED=false)
- 14 unit tests covering wallet config, key derivation, and mocked CLOB operations

### fix: Leakage crítico en EXP-017 / H-025 — AUC 0.815 → 0.664 real

**Contexto:** El experimento H-025 (smart money 5m) devolvía AUC 0.815. Tras auditoría,
se descubrieron dos fuentes de data leakage que inflaban artificialmente el resultado.

**Fuente 1 (crítica) — BTC features al cierre del mercado:**
- `compute_btc_context_features` recibía `bundle.end_date` como anchor temporal
- `btc_return_5m` calculado con el close del intervalo en que el mercado cerraba
- Equivale casi exactamente al label (si BTC subió mientras el mercado estaba abierto)
- **Fix:** pasar `bundle.snapshots[0]["snapshot_time"]` (T-10min pre-apertura) como anchor

**Fuente 2 — PnL de traders sin corte temporal:**
- `polymarket_trader_stats` no tiene historial ni timestamps
- El PnL reflejaba rentabilidad futura de los traders
- **Fix:** excluir `sm5_pnl_weighted_lean`, `sm5_avg_pnl_up`, `sm5_avg_pnl_down`, `sm5_pnl_divergence`

**Fix adicional de rendimiento:**
- Loop de matching holders era O(n²) → refactorizado a O(n) con dict `snap_to_cid`

**Archivo modificado:** `apps/ml/src/features/smart_money_5m_loader.py`

### exp: EXP-017 — Resultado limpio sin leakage

Walk-forward 13 folds (864 train / 288 test / step 288) sobre 4,813 muestras:

| Config | Modelo | AUC | Comentario |
|--------|--------|-----|-----------|
| A_smart_money (solo holders) | LogReg | 0.503 | Ruido |
| B_plus_btc (holders + BTC) | LogReg | 0.518 | Ruido |
| C_full (completo) | **LogReg** | **0.664** | Señal real |
| C_full (completo) | LightGBM | 0.626 | Señal real |

- std inter-fold: ~0.035 — estable y robusto
- **Conclusión:** La señal requiere la combinación holder positioning + contexto BTC + hora.
  Sin contexto BTC, los holders solos no predicen nada.

### feat: LogRegPredictor — nuevo modelo en registry

- `apps/ml/src/models/logreg.py`: clase `LogRegPredictor` que implementa `BasePredictor`
  (Pipeline StandardScaler + LogisticRegression, serializable vía pickle)
- `apps/ml/scripts/train_and_save_clean_logreg.py`: entrena C_full + LogReg y guarda en registry
- **sm5_logreg_clean v1:** 4813 samples, CV AUC 0.6619, activado

### feat: Paper trading realista — sm5_logreg_clean

`apps/ml/src/workers/realistic_paper_trading_tick.py`

Restricciones basadas en análisis de liquidez real:
- **Ventana:** mercados que cierran en 8-13 minutos (pre-apertura, precio ≈ 0.50)
- **Bet sizing:** Kelly fraccional (0.25) + máx 15% del volumen pre-apertura
- **Market impact:** +1.5% penalización en precio si bet > 10% del volumen
- **Fee:** 2% sobre ganancias (taker fee real de Polymarket)
- **Techo absoluto:** $50/trade, edge mínimo 4%
- Registrado en `collector.py` como `realistic_pt_tick` (cada minuto)
- Primer trade en vivo: 2026-03-14 15:01 UTC

### analysis: Backtesting realista (walk-forward out-of-sample)

`apps/ml/scripts/realistic_backtest.py`

Simulación 16.7 días con restricciones reales:
- 3,466 trades, win rate 61.2%, avg bet $23.38
- P&L: +$15,893 sobre $1,000 bankroll, max drawdown 23.8%
- 82.3% trades limitados por volumen (no por bankroll)
- **Ceiling:** ~$950/día — cuello de botella = liquidez pre-apertura (~$178/mercado)

### feat: premarket_1h v2 y premarket_5m v5 — reentrenamiento

Datos acumulados desde Feb 25 al Mar 14 (16.7 días):
- premarket_1h v2: 398 samples, CV AUC 0.516 (fold reciente 0.554)
- premarket_5m v5: 4,756 samples, CV AUC 0.510
- Paper trades reseteados para baseline limpio con modelos nuevos

---

## 2026-02-27

### feat: Pre-market 5m paper trading pipeline

- **`premarket_5m.py`**: 7-feature module (5 BTC context + 2 temporal) — uses only data available before the 5-minute market opens.
- **`train_premarket_5m.py`**: Training from resolved Polymarket market outcomes (smart money labels), not raw kline up/down. Walk-forward CV with TimeSeriesSplit (5 splits). 599 samples from 2.1 days.
- **`premarket_paper_trading_tick.py`**: Paper trading worker that predicts and bets 0-60s **before** market opens. Coexists with existing `sm5_lightgbm` via distinct `model_name`.
- **`collector.py`**: Registered premarket tick at 15s offset.
- **`test_premarket_5m.py`**: 16 unit tests for feature names, feature computation, and pre-open window detection.
- **E2E verified**: model load → market detection → pre-open window → features → predict → CLOB → trade → settlement. First paper trade placed 30s before open, settled after oracle resolution.

### feat: Use CLOB orderbook prices for paper trading

- **`smart_money.py`**: Parse `clobTokenIds` from Gamma API response, return `up_token_id` / `down_token_id` per market.
- **`paper_trading_tick.py`**: Fetch CLOB orderbook `best_ask` as real entry price before placing paper trades. Falls back to Gamma mid-prices if orderbook fetch fails or is empty.
- More realistic paper trade entry prices — reflects what you'd actually pay on the orderbook rather than indicative mid-prices.

---

## 2026-02-26

### feat: Paper Trading Pipeline (Sprint 4 — Decision Layer)

- **Paper trade model** (`PaperTrade` in `models.py`): DB table with UniqueConstraint per market+model, JSONB features snapshot, outcome/pnl/settled_at for settlement tracking.
- **Alembic migration** `paper_trading_001`: Creates `paper_trades` table with indexes.
- **Paper trade queries** (`paper_trade_queries.py`): Insert, dedup, settle, daily P&L, trading summary.
- **Decision layer**: `risk.py` (RiskParams dataclass), `paper_trading.py` (decide_trade, compute_pnl, compute_summary), `inference.py` (real-time 21-feature computation for single market).
- **Worker tick** (`paper_trading_tick.py`): Every 1 min — loads active model, predicts on markets closing in 30-90s, places paper trades if edge > threshold, settles resolved trades.
- **API endpoints** (`/api/v1/paper-trades`, `/paper-trading/summary`, `/paper-trades/latest`): Read-only endpoints for dashboard consumption.
- **Training script** (`train_and_activate_5m.py`): Loads resolved markets, trains LightGBM as `sm5_lightgbm`, saves + activates in registry.
- **GradientBoostPredictor**: Added `model_name_override` param for coexistence of hourly (`lightgbm`) and 5m (`sm5_lightgbm`) models.
- **23 unit tests** in `test_paper_trading.py` — edge decisions, settlement P&L, risk management, summary stats, model name override. 307 total tests pass, 0 regressions.

### research: H-025 — Smart Money 5m Prediction Pipeline (EXP-017)

- **New hypothesis H-025:** Polymarket holder positioning in 5-minute BTC markets, weighted by trader PnL, predicts market outcome.
- **Feature module** (`src/features/smart_money_5m.py`): 21 features across 5 groups — holder positioning (8), market prices (3), temporal evolution (3), BTC context (5), temporal cyclic (2). Feature estrella: `sm5_pnl_weighted_lean`.
- **Data loader** (`src/features/smart_money_5m_loader.py`): Batch loading of resolved 5m markets with snapshots, holders, and trader stats. Builds feature matrix with None→0 imputation.
- **Training script** (`scripts/train_h025_smart_money_5m.py`): Walk-forward validation (864/288/288), 3 configs (A: smart money only, B: +BTC context, C: full), LightGBM + LogReg. Success threshold AUC > 0.55.
- **23 unit tests** in `test_smart_money_5m_features.py` — all pass. 284 total tests pass, 0 regressions.
- **Pending execution:** Requires >= 7 days of data (since 2026-02-25). First run ~2026-03-04.

---

## 2026-02-25

### feat: Smart Money 5-Minute BTC Collector

- **New collector:** Added smart money positioning capture for Polymarket 5-minute BTC markets (series_id=10684). Provides ~12× more training data than hourly markets alone.
- **Refactored tick architecture:** Extracted shared logic to `smart_money_tick_base.py`. Both hourly and 5m ticks import from it, eliminating code duplication.
- **SmartMoneyCollector parametrized:** Now accepts `series_id` parameter (default "10114" for backwards compatibility).
- **DB migration:** Added `series_id` column to `polymarket_market_snapshots` with server_default='10114' and index. Existing snapshots automatically tagged as hourly.
- **6 snapshot offsets** for 5m markets: T-10m, T-5m, T-4m, T-3m, T-2m, T-1m.
- **16 new tests** in `test_smart_money_5m_tick.py`. All 261 tests pass, 0 regressions.
- **Deployed:** 5m tick running in production, capturing 24 active markets per tick with 40 holders/snapshot.

### feat: Smart Money Collector — migration + validation + deploy

- **Alembic migration:** Stamped `smart_money_001` — 3 tables live in DB (polymarket_market_snapshots, polymarket_holder_snapshots, polymarket_trader_stats).
- **Smart money tick running:** 1-min APScheduler job capturing holder snapshots at scheduled offsets before market close. First production snapshot: 40 holders, 40 trader stats.
- **Lint/format fixes:** Added ruff per-file-ignores for `scripts/` (ML naming conventions), fixed F821 (`pd` import) in train_h013_hurst.py, fixed unused import in test_smart_money_tick.py, resolved 2 mypy errors in smart money code.
- **ESLint v9 migration:** Created `eslint.config.mjs` for Next.js 16 web app (was missing, blocking `make validate`).
- **All 37 smart money tests pass.** 258/262 total tests pass (3 failures are preexisting: file size violations, stale feature count assertions).

---

## 2026-02-22

### research: H-023 — Binance Top Trader Long/Short Ratio (EXP-015)

- **Nuevo dato alternativo:** Ratio largo/corto de los top traders de Binance Futures — información de POSICIONAMIENTO (no derivada del precio). 3 endpoints públicos sin API key.
- **Backfill:** 500 horas × 3 fuentes = 1,500 registros en nueva tabla `raw_long_short`. Período: 2026-02-02 → 2026-02-22.
- **7 features generadas:** ls_global_ratio, ls_top_account_ratio, ls_top_position_ratio, ls_top_vs_global, ls_top_extreme_long/short, ls_top_ratio_change_3h.
- **EXP-015:** Walk-forward 4 folds (240/60/60), 494 muestras, 2 configs × 2 modelos.
  - **Config A (7 LS solas) + LightGBM: AUC 0.557, acc 54.6%** — PRIMER resultado >0.55 AUC del proyecto.
  - Config A + LogReg: AUC 0.554, acc 54.2%.
  - Config B (25 combined): AUC 0.428-0.487 — overfitting (25f/240 muestras).
- **Hallazgos clave:**
  - Señal contrarian confirmada: ls_top_position_ratio correlaciona -0.063 con target.
  - `ls_top_ratio_change_3h` es la feature #1 (27% importancia) — el CAMBIO en posicionamiento predice mejor que el NIVEL.
  - Top traders son más cautos que retail (ls_top_vs_global = -0.657).
  - Features binarias extremas (P25/P75) no aportan.
- **Limitación:** Solo 4 folds / 21 días / SE ≈ 3.2%. Resultado borderline significativo.
- **Conclusión:** H-023 **indicativa positiva** (⏳). Recomendación: capturar datos continuamente, re-evaluar en 30-60 días.
- **Scripts:** `scripts/backfill_long_short.py`, `scripts/train_h023_long_short.py`

### research: H-020 — Rolling Z-score Normalization (EXP-014)

- **Auditoría crítica:** El pipeline YA usa log-returns (`np.log(current/past)` en `price.py:71`) desde EXP-001. La hipótesis H-020 asumía retornos simples — premisa incorrecta. Solo se probó rolling z-score.
- **EXP-014:** Rolling z-score (ventana 168h, clip ±5) aplicado a las 18 features del set seleccionado. Walk-forward 49 folds, 8,585 muestras, 365 días.
  - **raw_baseline:** LogReg 50.8%/0.511 AUC, LightGBM 50.7%/0.513 AUC (reproduce EXP-008).
  - **rolling_zscore:** LogReg 50.9%/0.516 AUC (+0.005), LightGBM 50.4%/0.507 AUC (-0.006).
  - Delta dentro del ruido (per-fold std ~0.045). Ningún modelo supera 0.52 AUC.
- **Distribución:** La normalización funciona técnicamente (centra features, reduce skewness — regime_transition_prob de -14.7 a 0.94) pero no aporta señal nueva.
- **Feature importance:** Sin cambios significativos entre raw y z-score (max delta 0.009).
- **Conclusión:** H-020 **REFUTADA**. El problema no es la escala/normalización. LightGBM invariante a normalización (tree-based). LogReg mejora calibración ligeramente pero no discriminación.
- **Script:** `scripts/train_h020_log_returns.py`

### research: H-017 — Specialized Hour-Open Model (EXP-013)

- **EXP-013:** Modelo entrenado exclusivamente con datos de posición :00 (primera vela de cada hora) para predecir dirección 15m. Derivado de H-016 (EXP-012) que encontró AUC 0.534 en :00.
  - 8,590 muestras (365 días de posiciones :00), target 49.5% up / 50.5% down.
  - Walk-forward 49 folds (240 train / 168 test / 168 step).
  - **Config A** (18 hourly features): LogReg 50.7%/0.508, LightGBM 50.5%/0.511 AUC.
  - **Config B** (24 full, hourly + micro 15m): LogReg 50.8%/0.511, LightGBM 50.8%/0.511 AUC.
  - **Config C** (4 ret lags 15m only): **LogReg 51.7%/0.526 AUC** (mejor), LightGBM 50.7%/0.512.
  - Baseline H-016 :00: AUC 0.534. Threshold: AUC > 0.55.
- **Análisis de calibración:** LightGBM completamente descalibrado (predice P extremas pero accuracy ~50% en todos los bins). LogReg calibra mejor pero concentra predicciones cerca de 50%.
- **Feature dominance (Config B):** Hourly 73.6% vs micro 15m 26.4%. Sin feature dominante.
- **Conclusión:** H-017 **REFUTADA**. Best AUC 0.526 < baseline H-016 :00 (0.534). La especialización pierde 3/4 de los datos de entrenamiento sin compensar con homogeneidad. La señal en :00 en H-016 proviene de más datos de entrenamiento (34K vs 8.6K), no de un patrón "opening range" explotable por separado.
- **Script:** `scripts/train_h017_hour_open.py`

### research: H-016 — 1h Features → 15m Direction (EXP-012)

- **EXP-012:** Cambia el target de predicción de 1h a 15 minutos. Usa features del contexto horario (Bloque A: 18 features EXP-005) + microestructura 15m (Bloque B: 8 features — ret lags 1-4, vol_15m_ratio, taker_ratio_15m, intra_hour_position, intra_hour_ret).
  - 34,358 muestras (365 días de velas 15m), target 49.8% up / 50.2% down.
  - Walk-forward 49 folds (960 train / 672 test / 672 step, equivalente a 240h/168h en 15m).
  - **Config A** (micro 15m solas, 8f): LogReg 51.6%/0.522 AUC, LightGBM 50.8%/0.513 AUC.
  - **Config B** (hourly + micro, 26f): LogReg 51.1%/0.516, **LightGBM 51.8%/0.524 AUC** (mejor).
  - **Config C** (ret lags 1-4 solo, 4f): LogReg 51.4%/0.521, LightGBM 50.6%/0.508.
  - Baseline: 50% (azar). Threshold: AUC > 0.53.
- **Análisis por posición intra-hora (Config B + LightGBM):**
  - :00 (1ª vela): acc=52.7%, **AUC=0.534** — supera marginalmente el threshold.
  - :15: 51.9%/0.529, :30: 51.6%/0.521, :45: 51.0%/0.511.
  - La señal se degrada progresivamente dentro de la hora — la información horaria recién actualizada provee la mayor señal.
- **Feature importance (Config B):** Hourly features dominan (64.8%) vs micro 15m (35.2%).
- **Data leakage corregido:** Run inicial usaba features del candle actual (vol, taker, intra_hour_ret con close[t]) → AUC 0.942 (falso). Corregido desplazando todo a candle t-1.
- **Conclusión:** H-016 **INCONCLUSA (MARGINAL)**. Best AUC 0.524 no alcanza threshold global 0.53, pero la primera vela de cada hora (posición :00) alcanza AUC 0.534. Señal estadísticamente significativa (p<0.001, N=34K) pero magnitud insuficiente para trading generalizado. Posible estrategia: operar solo la primera vela de cada hora.
- **Script:** `scripts/train_h016_mtf_1h_to_15m.py`

### research: H-015 — Multi-Timeframe 15m → 1h (EXP-011)

- **Backfill:** 35,040 velas BTCUSDT 15m (365 días) descargadas de Binance e insertadas en `raw_klines` (interval='15m').
- **Feature engineering:** `src/features/mtf_15m.py` — 7 features por vela 15m (ret, range, body_ratio, upper/lower_wick, volume_ratio, taker_buy_ratio), aplanadas en vector secuencial.
- **EXP-011:** Secuencias de N velas 15m (N=4,8,16,32) como input flat para predecir dirección BTC 1h. Walk-forward 49 folds (240h train / 168h test).
  - **Config A** (secuencia 15m sola): Mejor AUC 0.506 (N=16, LightGBM). LogReg ≤ 0.498 AUC en todas las ventanas.
  - **Config B** (18 base + secuencia 15m): Mejor AUC 0.510 (N=16, LightGBM, 130 features). LogReg ≤ 0.500.
  - Baseline EXP-008: 50.7% acc / 0.513 AUC. Ninguna configuración lo supera.
- **Análisis de posición:** Importancia uniformemente distribuida entre posiciones (0.056–0.075 por posición en N=16). No hay posición dominante — ni las más recientes ni las más antiguas son más informativas.
- **Análisis de feature type:** `taker_buy_ratio` (17.0%) y `volume_ratio` (16.0%) son las más usadas por LightGBM; `ret` (13.1%) y `range` (11.8%) las menos.
- **Correlación ret↔target:** Débil correlación negativa en velas más recientes (vela_0: -0.036, vela_1: -0.022) — ligera reversión a corto plazo, pero insuficiente para predicción.
- **Conclusión:** H-015 **REFUTADA**. La microestructura de 15m (secuencia completa de velas intradía) no contiene señal predictiva para la dirección de BTC en la hora siguiente. El aplanamiento de secuencias en LightGBM/LogReg no captura patrones explotables. Con 130-242 features y solo 240 muestras de entrenamiento, el ratio features/muestras es problemático.
- **Script:** `scripts/train_h015_mtf_15m.py`
- **Implementación:** `src/features/mtf_15m.py`

### research: H-013 — Hurst Exponent (EXP-010)

- **EXP-010:** Exponente de Hurst calculado via método R/S en ventanas rodantes (168h/336h/720h) sobre retornos horarios de BTC. 6 features: 3 Hurst continuos + hurst_trend + hurst_regime (categórica) + hurst_momentum_signal.
  - **Config A** (18 base + 6 Hurst = 24f): LogReg 50.8%/0.508, LightGBM 50.9%/0.509 AUC
  - **Config B** (6 Hurst solas): LogReg 50.5%/0.505, LightGBM 50.9%/0.506 AUC
  - **Config C** (2 destiladas: momentum_signal + regime): LogReg 49.8%/0.501, LightGBM 50.8%/0.511 AUC
  - Baseline EXP-008: 50.7%/0.513 AUC (49 folds). Ninguna config lo supera.
- **Estadísticas Hurst:** hurst_168h mean=0.563, std=0.118 (CV=0.21 — buena variabilidad). Régimen: 59.5% momentum, 22.2% reversión, 18.3% aleatorio. BTC no es paseo aleatorio constante — el Hurst varía genuinamente.
- **Conclusión:** H-013 **REFUTADA**. El Hurst exponent mide una propiedad de segundo orden (auto-correlación) que no predice la dirección de la hora siguiente. Saber que el mercado tiene momentum no ayuda si no se conoce la dirección del momentum con edge.
- **Script:** `scripts/train_h013_hurst.py`
- **Implementación:** `src/features/hurst.py` — `compute_hurst_rs()` + `compute_hurst_features_rolling()`

### research: H-012 — HMM 3-State Trend Regime (EXP-009)

- **EXP-009:** HMM 3 estados entrenado sobre retornos horarios (no volatilidad como H-001) con walk-forward (refit cada 24h). 8 features generadas: probabilidades de estado (bull/bear/side), estado actual, transiciones (bull→bear, bear→bull), persistencia, confianza.
  - **Config A** (replace regime_transition_prob + 8 regime3 = 25f): LogReg 50.2%/0.505, LightGBM 50.8%/0.509 AUC
  - **Config B** (regime3 solas = 8f): LogReg 48.6%/0.490, LightGBM 49.6%/0.493 AUC — peor que azar
  - **Config C** (18 base + 8 regime3 = 26f): LogReg 50.7%/0.508, LightGBM 50.4%/0.507 AUC
  - Baseline EXP-008: 50.7%/0.513 AUC (49 folds). Ninguna config lo supera.
- **Verificación cualitativa:** Estados correctamente ordenados (bearish -0.13%, sideways -0.02%, bullish +0.03%). Distribución desbalanceada: bearish solo 7.1%.
- **Conclusión:** H-012 **REFUTADA**. El régimen de tendencia HMM 3 estados es descriptivo pero no predictivo para BTC 1h. Las probabilidades de estado no anticipan la dirección de la hora siguiente. H-014 (conditional modeling por régimen) pierde su prerrequisito.
- **Script:** `scripts/train_h012_regime3.py`
- **Implementación:** `src/features/regime.py` — función `compute_regime3_trend_features()` añadida

### docs: Informe completo de investigación autoMarket

- Generado `docs/INFORME_INVESTIGACION.md` — informe exhaustivo de toda la investigación del proyecto
- 12 secciones: resumen ejecutivo, contexto, arquitectura, fuentes de datos, feature engineering, metodología de validación, 8 experimentos detallados, progresión del conocimiento, hallazgos fundamentales, líneas futuras, reflexión sobre eficiencia de mercado, conclusiones
- Cubre EXP-001 a EXP-008, H-000 a H-011, 77 features evaluadas, 10 fuentes de datos
- Diseñado para procesamiento por NotebookLM (presentación e infografía)

### research: EXP-008 — Re-run best model with 365d data

- **EXP-008:** Re-run of EXP-006 (best result: LightGBM 240h, 52.7% acc, 0.528 AUC) with 365 days of data (~8,585 samples, 49 folds) instead of 180 days (4,146 samples, 22 folds).
  - **LightGBM 240h: 50.7% acc, 0.513 AUC** — down from 52.7%/0.528 with 180d
  - All four model/window combinations degraded toward 50%/0.500 (random)
  - LogReg more stable (50.6-50.8%) vs LightGBM (49.9-50.7%)
- **Conclusion:** The 52.7% signal from EXP-006 was **statistical noise** that doesn't survive with 2x the data. Technical indicators (even with feature selection + short window) contain **no predictive signal** for BTC 1h direction. The problem is fundamental, not a data quantity issue.
- **Script:** `scripts/train_h009_feature_selection.py`

### research: H-003 — Order Flow Imbalance (EXP-007)

- **EXP-007:** 7 OFI features (ofi_5m/15m/30m/60m, momentum, extreme, volume_spike) from 5m klines taker_buy_volume.
  - Combined 25 features (18 pipeline + 7 OFI): LightGBM 51.8% acc, 0.517 AUC — **worse than baseline** (52.7%/0.528)
  - OFI-only (7 features): LightGBM 50.0% acc, 0.503 AUC — coin flip, no standalone signal
  - OFI features are active in the model (4-5% importance each) but don't add predictive signal beyond existing features
- **Conclusión:** H-003 **REFUTADA**. Order flow imbalance at short windows (5-30min) does not predict BTC 1h direction. Taker buy/sell ratio reflects past pressure, doesn't predict the next hour in crypto.
- **Script:** `scripts/train_h003_order_flow.py`

### research: H-009 — Feature Selection + Short Training Window (EXP-005/006)

- **EXP-005 (Parte A):** Feature selection agresivo — 18 features seleccionadas (12 pipeline + 6 lagged returns) vs 68 originales.
  - LogReg: 50.9% acc, 0.514 AUC | LightGBM: 50.8% acc, 0.508 AUC (22 folds, 4,146 muestras)
  - Mejora vs EXP-003 baseline (48.8%/0.500). `regime_transition_prob` es feature #1 (6.7%).
- **EXP-006 (Parte B):** Ventana de entrenamiento 240h vs 720h con las 18 features seleccionadas.
  - **LightGBM 240h: 52.7% acc, 0.528 AUC** — mejor resultado global del proyecto.
  - Ventana corta beneficia a LightGBM (+1.9pp acc) pero no a LogReg.
- **Conclusión:** H-009 parcialmente confirmada. Feature selection + ventana corta mejoran marginalmente, pero no cruzan 53% acc / 0.55 AUC para edge tradeable.
- **Script:** `scripts/train_h009_feature_selection.py`

### data: Feature backfill completo 180 días

- Re-ejecutado `backfill_features.py`: 4,153 feature rows computadas (931s, 4.5 rows/s)
- Datos: 2025-09-02 → 2026-02-22, target 50.0%/50.0% perfectamente balanceado

### data: Backfill completo 180 días

- Ejecutado backfill de 180 días para todas las fuentes de datos:
  - **BTCUSDT 1h:** 4,320 klines (2025-08-26 → 2026-02-22), 0 gaps
  - **ETHUSDT 1h:** 4,320 klines (2025-08-26 → 2026-02-22), 0 gaps
  - **BTCUSDT 5m:** 51,840 klines esperadas, 180 días
  - **Funding rates:** 540 registros (180 días, 3/día)
  - **Open interest:** 787 registros (30 días — máximo del API de Binance)
- Backfill anterior solo tenía ~30 días (~506 klines 1h). Ahora hay datos suficientes para validación robusta (23 folds walk-forward con 720 train / 168 test).

### research: H-011 re-run — Autocorrelación retornos 1h con 180 días (EXP-004)

- **Re-run de EXP-004** con datos completos (4,320 klines vs 506 originales).
- **Resultado:** LogReg N=6 → 52.2% acc, AUC 0.531 (baseline 50.1%), 23 folds. Señal débil pero consistente y lineal.
- **Cambio de veredicto:** H-011 pasa de ❌ Refutada a ⏳ Inconclusa. Con 21 días el target estaba imbalanceado (45/55) enmascarando la señal. Con 180 días y target balanceado (50/50), emerge autocorrelación débil de corto plazo (~6h).
- **Implicación:** La señal es insuficiente sola para trading pero podría complementar otras features.

### research: H-011 — Autocorrelación de retornos horarios — run original (EXP-004)

- **Hipótesis:** Los retornos porcentuales de las últimas N horas contienen señal para predecir la dirección de la hora siguiente.
- **Setup:** LogReg + LightGBM × 5 ventanas (N=6,12,24,48,72h), walk-forward validation (5 folds, ~166 train / ~60 test por fold).
- **Datos:** 506 klines BTCUSDT 1h (~21 días). Target: 45.3% up / 54.7% down.
- **Resultado:** Mejor accuracy 52.7% (LightGBM N=24), mejor AUC 0.526 (LogReg N=24). Ambos por debajo del baseline majority-class (54.7%) y con AUC no significativamente distinto de 0.5.
- **Conclusión:** ❌ H-011 refutada con datos limitados. Resultado superseded por re-run con 180 días (ver arriba).
- **Scripts:** `build_sequence_dataset.py`, `train_sequence_models.py`

---

## 2026-02-21

### feat: visualize all captured data in the frontend

- **Candlestick chart:** Replaced Recharts AreaChart in PriceExplorer with TradingView `lightweight-charts` v5 candlestick (zoom, crosshair, responsive). Added BTC/ETH toggle.
- **ETH OHLCV:** Updated `/api/data/klines` to accept `symbol` query param (BTCUSDT/ETHUSDT, allowlisted). Updated `useDataKlines` hook to pass symbol in SWR key.
- **Liquidations BFF:** New `/api/data/liquidations` route — hourly aggregation of `raw_liquidations` (buy/sell notional + count). New `useLiquidations` hook.
- **Liquidations chart:** Stacked bar chart (Recharts ComposedChart) on Derivatives page showing shorts vs longs liquidated.
- **Macro BFF:** New `/api/data/macro` route — ES=F, GC=F, DX-Y.NYB, BTCUSDT normalized to % return from range start.
- **Macro chart:** LineChart with 4 series on new `/data/macro` page.
- **New page:** `/data/macro` with MacroChart component.
- **Navigation:** Added "Macro" link to Sidebar between Derivatives and Sentiment. Added Macro card to Data hub.

### fix: tighten market_hours_only window to match NYSE regular hours

- **Problem:** `_generate_expected_timestamps()` used hours 14:00-22:59 UTC for
  `market_hours_only` sources (macro_es, macro_gc, macro_dxy), but NYSE regular
  trading hours are 14:30-21:00 UTC. Grid-aligned 1h candles only exist for
  hours 14-20. Hours 21 and 22 produced false-positive gaps (~2/day × 22 trading days).
- **Fix:** changed exclusion condition from `hour >= 23` to `hour >= 21`, reducing
  expected hours from 9 to 7 per trading day (14, 15, 16, 17, 18, 19, 20).
- Updated test assertions to match the corrected 7-hour window.

---

### fix: extend gap-detection query boundary for non-grid-aligned sources (polymarket)

- **Root cause:** `detect_gaps` queried existing timestamps with `WHERE ts <= aligned_until`,
  where `aligned_until` is snapped down to the grid (e.g., `13:00:00`). Sources like Polymarket
  store `datetime.now(UTC)` timestamps (e.g., `13:03:22`) that fall AFTER this boundary,
  so the SQL query excluded them entirely — producing false-positive gaps.
- **Fix:** extend the query upper bound by one interval (`aligned_until + interval`) so
  timestamps slightly past the grid boundary are captured, then snapped back via `_align_to_grid`.
- Added test `test_query_boundary_extended_for_non_grid_timestamps` verifying both the
  extended query window and correct gap detection for polymarket-style timestamps.

---

### fix: align existing DB timestamps to grid + recent vs historical gap distinction

- **open_interest/polymarket (500 gaps):** `_align_to_grid` was applied to expected timestamps
  but NOT to existing DB timestamps. Sources whose collectors store non-aligned timestamps
  (e.g., `14:03:22` instead of `14:00:00`) had zero matches, always capping at 500 gaps.
  Fix: snap existing timestamps to the interval grid before set difference.
- **macro_es/gc/dxy (198 gaps):** Same root cause — Yahoo Finance timestamps offset from grid.
  22 weekdays × 9 market hours = 198 false gaps. Fixed by the same alignment.
- **funding (91 historical gaps):** Status now distinguishes recent gaps (< 48h, actionable)
  from historical gaps (acceptable). Sources with only historical gaps report "healthy"
  with `recent_gap_count` / `historical_gap_count` in details.
- Added tests for misaligned timestamp snapping in `detect_gaps`.

---

### fix: gap_count always 500 due to misaligned expected timestamps

- `detect_gaps` generated expected timestamps with arbitrary minutes/seconds/microseconds
  from `datetime.now(UTC)`, which never matched on-the-hour DB timestamps.
- Set difference reported all expected timestamps as "missing", capped at MAX_GAP_RESULTS=500.
- Fix: added `_align_to_grid()` to snap since/until to the interval boundary (e.g., whole hour)
  before generating expected timestamps.
- Added tests for alignment with misaligned inputs and all interval sizes.

---

### feat: Data Explorer — Hub page with overview cards (Step 7)

- Hub page `/data` with HealthBar + 5 section cards (Price, Derivatives, Sentiment, Features, Health)
- Each card shows source status, record counts, and links to detail page
- HealthBar shows all data sources with status dots and freshness

---

### feat: Data Explorer — Feature explorer with timeline, histogram, correlation (Step 6)

- Feature explorer `/data/features` with dropdown selector for 68 features
- Timeline chart, distribution histogram with stats, Pearson correlation matrix
- Client-side computation for histogram buckets and pairwise correlations

---

### feat: Data Explorer — Sentiment page with Trends + Polymarket (Step 5)

- Sentiment page `/data/sentiment` with Google Trends chart + Polymarket contract explorer
- TrendsChart: AreaChart of Bitcoin search interest (0-100 scale)
- PolymarketExplorer: contract cards + YES/NO price LineChart with spread stats

---

### feat: Data Explorer — Derivatives page with Funding + OI charts (Step 4)

- Derivatives page `/data/derivatives` with funding rate + open interest charts
- FundingChart with reference line at 0, dynamic color, interpretive text
- OIChart with AreaChart gradient, USD/BTC toggle

---

### feat: Data Explorer — Price explorer with OHLCV charts (Step 3)

- Price page `/data/price` with interval selector (5m/1h) and range selector (24h-all)
- AreaChart for close price with gradient, VolumeChart with green/red bars
- Stats panel with live Binance price, range high/low, total candles

---

### feat: Data Explorer — Health dashboard + Sidebar navigation (Step 2)

- Health page `/data/health` with source status table, gap detection, data quality panel
- SWR hook `use-data-health.ts` with 60s auto-refresh
- Sidebar updated with collapsible "Data Explorer" group (6 sub-pages)
- Header mobile nav updated to include all data pages

---

### feat: Data Explorer — BFF API endpoints (Step 1)

- **10 BFF routes** created under `apps/web/src/app/api/data/` for all data sources
- Endpoints: health, klines, funding, oi, trends, polymarket (list + detail), features (data + names)
- Shared utility `data-utils.ts` with `parseRange()` (24h/7d/30d/90d/all) and `serializeRows()`
- All routes use Prisma `$queryRaw` to query SQLAlchemy-owned tables directly
- Health endpoint proxies to ml-api with fallback to direct `data_health` table query

---

### feat: Robust Data Capture — Idempotent, Fault-Tolerant, Monitored

- **Implemented:** Full robust-data-capture plan (Steps 1-9)
- **New files:** `health_queries.py` (SourceConfig registry, gap detection), `gap_filler.py` (auto-backfill), `data_worker.py` (daily batch service), `data_health.py` (API endpoint), `df_helpers.py` (shared row→DataFrame helpers)
- **Collector hardened:** Removed inline feature computation, added health tick reporting, tenacity retry on Yahoo/Google Trends
- **Data worker service:** APScheduler CronTrigger at 02:00 UTC — detects gaps across 10 sources, auto-fills, computes features, reports health
- **Health monitoring:** `data_health` DB table + `GET /api/v1/data-health` endpoint (overall_status: healthy/degraded/unhealthy)
- **Docker:** New `data-worker` service in docker-compose.yml
- **Tests:** 27 new tests (health_queries, gap_filler, data_health_api, data_worker) + updated test_worker.py
- **All 212 tests pass**, ruff clean, all files under 300 lines
- **VM deployed:** data-worker running on VM, `data_health` table created, first health check passed (3488 gaps auto-filled across 10 sources)

---

## 2026-02-20

### research: EXP-003 — Full feature set (68 features, 180-day backfill)

- **2017 muestras, 10 folds** — setup más robusto que EXP-001/002
- **Accuracy: 48.8% | ROC-AUC: 0.500** — aún indistinguible de azar
- **Nuevas features refutadas:** H-004 (OI importancia=0), H-007 (Google Trends importancia=0), H-010 (cross-asset marginal, no mejora)
- **Conclusión:** Más features no ayudan. El problema es 68 features / 720 train samples = overfitting. Siguiente paso: feature selection agresivo (top 10-15) antes de añadir más señal.
- **VM collector funcionando** con todos los sources. Datos acumulándose 24/7.

---

### fix: Collector local integration bugs (pre-VM validation)

- **asyncio event loop crash** (`RuntimeError: no running event loop`): restructured `run_worker()` with `asyncio.run(_main())` so `AsyncIOScheduler.start()` runs inside a live loop
- **Google Trends CardinalityViolation**: pytrends `now 7-d` returns hourly data normalized to daily midnight → duplicate `(timestamp, keyword)` pairs in one INSERT batch. Fixed: deduplicate with `seen` dict before INSERT
- **SchedulerNotRunningError on shutdown**: `asyncio.Event` + `loop.add_signal_handler()` for graceful signal handling; wrapped `scheduler.shutdown()` in try/except
- **allForceOrders 400 Bad Request**: Binance deprecated `/fapi/v1/allForceOrders` ("endpoint out of maintenance"). Removed liquidations REST collection; WebSocket stream needed for real-time data
- **Yahoo Finance MultiIndex parsing bug**: `yfinance ≥0.2.x` returns MultiIndex columns `('Close','ES=F')` not `'Close'`. `row.get('Close')` returned a sub-Series → `pd.isna(Series)` raised `ValueError` → caught by `except` → 0 klines for all macro symbols silently. Fixed `_get_col()` to try tuple key `(col, symbol)` first
- **Collector fully validated locally**: all 7 sources clean (BTC/ETH klines, funding, OI, Polymarket, macro ES=F/GC=F/DXY, Google Trends, features)

---

### feat: Continuous data capture for all sources (Phase A — data-capture-all-sources plan)

**Infrastructure:**
- Added `collector` service to docker-compose.yml — auto-starts `collect_tick()` worker 24/7
- Added `yfinance` and `pytrends` dependencies

**New DB tables:** `raw_open_interest`, `raw_liquidations`, `raw_google_trends`

**New collectors:**
- `YahooCollector` — hourly OHLCV for ES=F (S&P500), GC=F (Gold), DX-Y.NYB (DXY) via yfinance
- `GoogleTrendsCollector` — daily Bitcoin search interest via pytrends (best-effort, 6h poll, 2 retries)
- `BinanceCollector` extended — OI (current + 180d history) + liquidations (allForceOrders)

**New feature modules:**
- `features/cross_asset.py` — ETH returns (1h/4h/24h), volatility, ETH-BTC divergence
- `features/macro.py` — S&P500/Gold/DXY returns (1h/24h) + volatility
- `features/sentiment.py` — Google Trends interest, MA7, zscore
- `features/derivatives.py` — OI current/change (1h/4h/24h), liq volume/ratio/count

**Backfill scripts:** backfill_eth.py, backfill_macro.py, backfill_open_interest.py, backfill_google_trends.py

**Tests:** test_collectors_new.py, test_features_new.py — all ruff-clean

**Pending (VM required):** Alembic migration, start collector, run backfill, EXP-003

---

### Experiments H-001 + H-002: Regime & Funding Features 🧪

**H-001: Market regime (HMM) como feature**
- Implementado `src/features/regime.py` — HMM de 3 estados sobre returns + volatilidad
- Features: `regime_low_vol_prob`, `regime_high_vol_prob`, `regime_max_prob`, `regime_transition_prob`
- `regime_transition_prob` ranked 5th en feature importance (modelo la usa activamente)
- Fix: `covariance_type="diag"` + `min_covar=1e-3` para estabilidad numérica
- **Estado: ⏳ Inconcluso** — muestra señal pero datos insuficientes para confirmar

**H-002: Funding rate divergence predice reversión**
- Backfilled 270 funding rates (90 días, Binance Futures API)
- Features nuevas: `funding_rate_ma`, `funding_rate_change`, `funding_extreme`, `funding_cumulative_3d`
- **Todas las funding features con importancia = 0** en el modelo
- **Estado: ❌ Refutada** — funding rate no aporta señal predictiva para BTC 1h

**EXP-002 combinado (47 features, 551 muestras, 1 fold):**
- Accuracy: 43.5% | ROC-AUC: 0.421 | Brier: 0.329
- Peor que baseline (49.4%) pero solo 1 fold (336 train / 168 test)
- Causa probable: overfitting por demasiadas features (47) vs pocas muestras (336)
- **Conclusión: Necesitamos más datos y feature selection antes de añadir features**

### Sprint 4 plan creado 📋
- `docs/plans/active/sprint-4-decision-layer.md`
- 10 pasos: edge calculator → Kelly criterion → paper trading → risk manager → dashboard
- Prerrequisito: modelo con accuracy >52% antes de que paper trading tenga valor

### Mejoras de infraestructura
- `scripts/backfill_funding.py` — script para backfill de funding rates
- Pipeline resiliente: `FeaturePipeline.fit()` maneja all-NaN features con fallback a 0
- 156 tests passing (64 feature + 92 otros)

---

## 2026-02-19

### Backfill histórico completado ✅
- **28,080 velas** cargadas en PostgreSQL/TimescaleDB (27s)
  - 25,920 velas BTCUSDT 5m (90 días)
  - 2,160 velas BTCUSDT 1h (90 días)
  - Rango: 2025-11-21 → 2026-02-19
- **Bug fix**: `upsert_klines()` fallaba con batch de 1000 rows (12,000 params SQL).
  Solución: chunked inserts de 250 rows (`_UPSERT_CHUNK_SIZE = 250`).
  Archivo: `src/data/db/queries.py`
- Feature backfill lanzado tras completar klines

### Sistema de research creado 📋
- `docs/research/` — log, features, hypotheses, README
- Research Protocol integrado en CLAUDE.md como mandatory
- EXP-001 registrado, H-000 refutada, H-001 a H-006 en backlog

### Primer modelo entrenado — Baseline LightGBM 🧪
- Walk-forward validation: 9 folds (720 train / 168 test / 168 step)
- **Accuracy: 49.4%** — indistinguible de azar
- **ROC-AUC: 0.505** — sin poder discriminativo
- **Brier: 0.293, Log Loss: 0.806**
- 32 features usables (8 descartadas por nulls: funding_rate, pm_*, return_7d)
- 1,992 muestras etiquetadas (BTCUSDT 1h, 90 días)
- Top features por uso: buy_sell_divergence, trades_per_minute, volume_ratio_4h
- **Conclusión:** Indicadores técnicos estándar no predicen BTC a 1h. Se necesitan features con información real.
- Script: `scripts/train_and_evaluate.py`

### Feature backfill completado ✅
- 1,993 feature rows calculadas (168s, 11.9 rows/s)

### Infraestructura containerizada operativa ✅
- 4 contenedores Podman levantados y healthy: `db`, `redis`, `web`, `ml-api`
- DNS resuelto tras instalar `aardvark-dns` (Podman CNI plugin)
- Conectividad externa verificada (Binance API ping OK)

### PyMC hecho opcional
- Movido de `[ml]` a `[bayesian]` extra en `pyproject.toml`
- Commit `12a794c` (local, pendiente push)
- Motivo: servidor sin swap (8GB RAM), PyMC requiere compilar PyTensor (~4GB RAM)

---

## 2026-02-19 (earlier)

### Sprint 3 mergeado — Models & Evaluation ✅
- **PR #1** mergeado a `main` (+11,279 líneas, 27 archivos)
- Branch: `sprint-3-models-evaluation`
- Construido por sub-agente en 9m21s
- **Componentes entregados:**
  - `BasePredictor` ABC — interfaz común para todos los modelos
  - `GradientBoostPredictor` (LightGBM) — modelo principal
  - `BayesianLogisticPredictor` (sklearn LogisticRegression como fallback)
  - 7 métricas de evaluación (accuracy, precision, recall, F1, ROC-AUC, Brier, log-loss)
  - Walk-forward validation (sin data leakage)
  - Model registry (versionado, persistencia, metadatos)
  - 4 endpoints API (`/predict`, `/models`, `/retrain`, `/evaluate`)
  - Componentes dashboard (React)
  - 26 tests passing

---

## 2026-02-18

### Sprint 3 spec & scenarios creados
- Plan detallado: `docs/plans/active/sprint-3-models-evaluation.md`
- 5 escenarios holdout en `scenarios/sprint-3/`:
  1. Predict endpoint returns valid JSON
  2. Models endpoint lists trained models
  3. Walk-forward no data leakage
  4. Model persistence roundtrip
  5. Dashboard shows prediction
- **Decisión D-008**: Formato semi-estructurado (Preconditions/Action/Expected Outcome)

---

## 2026-02-17

### Phase 0 — Auditoría y limpieza
- Auditoría completa del repo existente
- Merge de `sprint-2-features` a `main` (commit `0f53f7e`)
- `CLAUDE.md` actualizado como entry point para agentes
- `scenarios/` marcado off-limits en CLAUDE.md

---

## Pre-proyecto

### Decisiones de arquitectura
| ID | Decisión | Fecha |
|----|----------|-------|
| D-001 | Scenarios como holdout sets externos | 2026-02-13 |
| D-003 | autoMarket como repo piloto | 2026-02-13 |
| D-005 | Docker Compose como entorno efímero | 2026-02-13 |
| D-006 | CLAUDE.md como entry point del agente | 2026-02-13 |
| D-007 | Infra de producción diferida | 2026-02-13 |
| D-008 | Formato semi-estructurado para scenarios | 2026-02-18 |

### Stack definido
- **Frontend:** Next.js 16.1
- **Backend ML:** FastAPI + Python 3.12
- **BD:** PostgreSQL + TimescaleDB
- **Cache:** Redis
- **Containers:** Podman + podman-compose
- **Modelos:** LightGBM (principal), sklearn LogisticRegression (baseline)

---

## Roadmap

| Sprint | Nombre | Estado |
|--------|--------|--------|
| 0 | Audit & Cleanup | ✅ Completo |
| 1-2 | Data Collection & Features | ✅ Completo (pre-existente) |
| 3 | Models & Evaluation | ✅ Completo |
| 4 | Decision Layer & Paper Trading | 📋 Próximo |
| 5 | Infrastructure & Deploy | 🔮 Futuro |
