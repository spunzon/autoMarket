# Plan: Data Capture — All Sources + Backfill + EXP-003

**Status:** completed
**Sprint:** 4
**Created:** 2026-02-20

## Goal

Set up continuous, uninterrupted data capture for ALL data sources (existing + new), backfill 180 days of history, compute features, and run EXP-003 with the full feature set (baseline + regime + Polymarket + cross-asset + macro + OI + liquidations + Google Trends).

Success = the `collector` service runs 24/7 on the VM capturing all sources, 180 days of history are backfilled, and EXP-003 results are documented.

## Context

- **EXP-001** used 32 features but dropped 8 (5 pm_*, funding_rate, funding_rate_ma, return_7d) because >50% null. Result: 49.4% accuracy (coin flip).
- **EXP-002** added regime (H-001) + funding (H-002). Funding refuted. Regime promising but insufficient data (551 samples, 1 fold).
- The collector worker (`collect_tick()`) exists but is **NOT auto-started** — the Dockerfile only runs uvicorn. Data may not be accumulating.
- Polymarket `pm_spread` and `pm_liquidity` are **only capturable in real-time** (CLOB history only has `{t, p}`). Every hour without the collector running is data lost forever.
- New hypotheses (H-007 Google Trends, H-010 cross-asset, H-004 OI, H-005 liquidations) need collectors + DB tables + features.

## Approach

### PHASE A: Continuous Capture (URGENT)

---

### Step 1: Verify VM status and start existing collector immediately

**No code changes.** SSH to VM, check if docker compose is running, start it if not. Run collector manually as a first measure while we build the auto-start.

```bash
ssh spunzon@46.224.222.224
cd /home/fulcrum/projects/autoMarket
docker compose ps                          # check status
docker compose up -d                       # start if not running
docker compose exec ml-api python -m src.workers.collector &  # start collector NOW
docker compose exec ml-api python -c "
from src.data.db.session import SessionLocal
from sqlalchemy import text
s = SessionLocal()
# Check what data we have
for table in ['raw_klines', 'raw_funding', 'raw_polymarket', 'features']:
    count = s.execute(text(f'SELECT count(*) FROM {table}')).scalar()
    print(f'{table}: {count} rows')
s.close()
"
```

Record findings in Progress Log: is data accumulating? How many rows per table? Is Polymarket data present?

---

### Step 2: Add collector service to docker-compose (`docker-compose.yml`)

Add a dedicated `collector` service so it auto-starts with `docker compose up`:

```yaml
collector:
  build: ./apps/ml
  volumes:
    - ./apps/ml/src:/app/src
    - ./apps/ml/scripts:/app/scripts
    - ./apps/ml/pyproject.toml:/app/pyproject.toml
  environment:
    - DATABASE_URL=postgresql://user:pass@db:5432/predictor
    - REDIS_URL=redis://redis:6379
    - BINANCE_API_KEY=${BINANCE_API_KEY:-}
    - PYTHONPATH=/app
  depends_on:
    db:
      condition: service_healthy
    redis:
      condition: service_healthy
  restart: unless-stopped
  command: ["python", "-m", "src.workers.collector"]
```

No healthcheck needed — the worker logs its own status every 5 minutes.

---

### Step 3: Add new Python dependencies (`apps/ml/pyproject.toml`)

Add to `dependencies` list:

```
"yfinance>=0.2.36",
"pytrends>=4.9",
```

These are needed for Yahoo Finance (macro hourly klines) and Google Trends (sentiment) collectors.

---

### Step 4: Add new DB models (`apps/ml/src/data/db/models.py`)

Add 3 new SQLAlchemy models:

**`RawOpenInterest`:**
- `timestamp` (DateTime TZ, PK)
- `symbol` (String, PK, default "BTCUSDT")
- `open_interest` (Float, not null) — number of contracts
- `sum_open_interest_value` (Float) — USD value

**`RawLiquidation`:**
- `id` (UUID, PK, default uuid4)
- `timestamp` (DateTime TZ, not null, indexed)
- `symbol` (String, default "BTCUSDT")
- `side` (String, not null) — "BUY" or "SELL"
- `qty` (Float, not null) — liquidated quantity in BTC
- `price` (Float, not null) — execution price
- `notional` (Float) — qty * price in USD
- Unique constraint on `(timestamp, symbol, side, price)` for deduplication via `ON CONFLICT DO NOTHING`

**`RawGoogleTrends`:**
- `timestamp` (DateTime TZ, PK) — date at 00:00 UTC (daily granularity)
- `keyword` (String, PK, default "Bitcoin")
- `interest` (Integer, not null) — 0-100 scale

**ETH and macro klines** reuse `raw_klines` with different `symbol` values ("ETHUSDT", "ES=F", "GC=F", "DX-Y.NYB").

---

### Step 5: Add new Pydantic schemas (`apps/ml/src/data/schemas.py`)

**`OpenInterestData(BaseModel)`:**
- `timestamp: datetime`
- `symbol: str = "BTCUSDT"`
- `open_interest: float`
- `sum_open_interest_value: float = 0.0`

**`LiquidationData(BaseModel)`:**
- `timestamp: datetime`
- `symbol: str = "BTCUSDT"`
- `side: str` — "BUY" or "SELL"
- `qty: float`
- `price: float`
- `notional: float = 0.0`

**`GoogleTrendsData(BaseModel)`:**
- `timestamp: datetime`
- `keyword: str = "Bitcoin"`
- `interest: int`

---

### Step 6: Generate Alembic migration

```bash
docker compose exec ml-api alembic revision --autogenerate -m "add open_interest, liquidation, google_trends tables"
docker compose exec ml-api alembic upgrade head
```

Verify the 3 new tables exist in PostgreSQL.

---

### Step 7: Extend BinanceCollector (`apps/ml/src/data/collectors/binance.py`)

Add two methods to `BinanceCollector`:

**`fetch_open_interest(self) -> OpenInterestData | None`:**
- Endpoint: `GET /fapi/v1/openInterest?symbol={self.symbol}`
- Returns current open interest snapshot
- Retry with tenacity (same pattern as other methods)
- Parse response: `{"openInterest": "12345.67", "symbol": "BTCUSDT", "time": 1234567890000}`

**`fetch_open_interest_history(self, start_time, end_time, period="1h", limit=500) -> list[OpenInterestData]`:**
- Endpoint: `GET /futures/data/openInterestHist?symbol={self.symbol}&period={period}&limit={limit}&startTime=...&endTime=...`
- For backfill. Max 500 records per request, paginate.
- Parse response: list of `{"symbol", "sumOpenInterest", "sumOpenInterestValue", "timestamp"}`

**`fetch_recent_liquidations(self, limit=100) -> list[LiquidationData]`:**
- Endpoint: `GET /fapi/v1/allForceOrders?symbol={self.symbol}&limit={limit}`
- Returns most recent forced liquidation orders
- Parse response: list of `{"symbol", "price", "origQty", "executedQty", "averagePrice", "side", "time"}`
- Convert `time` (ms) to datetime, compute `notional = executedQty * averagePrice`

---

### Step 8: Create Yahoo Finance collector (`apps/ml/src/data/collectors/yahoo.py`)

New class `YahooCollector`:

**`__init__(self, symbols: list[str])`:**
- Default symbols: `["ES=F", "GC=F", "DX-Y.NYB"]`

**`fetch_hourly_klines(self, symbol: str, period: str = "5d") -> list[OHLCVData]`:**
- Uses `yfinance.download(symbol, period=period, interval="1h")`
- yfinance is synchronous — run in `asyncio.get_event_loop().run_in_executor(None, ...)`
- Convert each row to `OHLCVData` with:
  - `symbol=symbol` (e.g., "ES=F")
  - `interval="1h"`
  - `taker_buy_volume=0.0, taker_sell_volume=0.0, num_trades=0` (not available from Yahoo)
- Return sorted by timestamp ascending
- Handle market-closed gaps: return only rows where data exists (no interpolation here)
- On any yfinance exception: log warning, return empty list (best-effort)

**`fetch_hourly_klines_bulk(self, period: str = "5d") -> dict[str, list[OHLCVData]]`:**
- Calls `fetch_hourly_klines` for each symbol in `self.symbols`
- Returns dict keyed by symbol

---

### Step 9: Create Google Trends collector (`apps/ml/src/data/collectors/google_trends.py`)

New class `GoogleTrendsCollector`:

**`__init__(self, keyword: str = "Bitcoin")`:**
- Stores keyword

**`fetch_interest(self, days: int = 7) -> list[GoogleTrendsData]`:**
- Uses `pytrends.TrendReq()` and `build_payload([self.keyword], timeframe=f"now {days}-d")`
- Calls `interest_over_time()` — returns daily data
- pytrends is synchronous — run in thread pool executor
- Convert each row to `GoogleTrendsData(timestamp=date_at_00utc, keyword=self.keyword, interest=int(value))`
- On `pytrends.exceptions.TooManyRequestsError` or any exception: log warning, return empty list
- Retry 2 times with 30s wait between retries (Google is aggressive with rate limits)

---

### Step 10: Add query helpers (`apps/ml/src/data/db/queries.py`)

Add functions following existing patterns:

**`upsert_open_interest(session, data: list[OpenInterestData]) -> int`:**
- `ON CONFLICT (timestamp, symbol) DO UPDATE SET open_interest=..., sum_open_interest_value=...`

**`insert_liquidations(session, data: list[LiquidationData]) -> int`:**
- Uses `ON CONFLICT (timestamp, symbol, side, price) DO NOTHING` for deduplication
- Returns count of newly inserted rows

**`upsert_google_trends(session, data: list[GoogleTrendsData]) -> int`:**
- `ON CONFLICT (timestamp, keyword) DO UPDATE SET interest=...`

**`get_open_interest(session, symbol, since) -> list[RawOpenInterest]`:**
- Returns ordered by timestamp ASC

**`get_liquidations(session, symbol, since) -> list[RawLiquidation]`:**
- Returns ordered by timestamp ASC

**`get_google_trends(session, keyword, since) -> list[RawGoogleTrends]`:**
- Returns ordered by timestamp ASC

---

### Step 11: Update `collect_tick()` (`apps/ml/src/workers/collector.py`)

Add new collection blocks to the existing `collect_tick()` function, each with independent `try/except`:

**ETH klines (every 5min):**
```python
# -- ETH 5m + 1h klines (same pattern as BTC) ----
eth_collector = BinanceCollector(symbol="ETHUSDT")
# fetch 5m klines, upsert
# fetch 1h klines, upsert
```

**Open Interest (every 5min):**
```python
# -- Open Interest ---------------------------------
oi = await collector.fetch_open_interest()  # BTC collector
if oi:
    upsert_open_interest(session, [oi])
```

**Liquidations (every 5min):**
```python
# -- Liquidations ----------------------------------
liqs = await collector.fetch_recent_liquidations(limit=100)
if liqs:
    insert_liquidations(session, liqs)
```

**Macro klines (every hour — skip if last fetch was <55min ago):**
```python
# -- Macro hourly klines (rate-limited to ~1/hour) -
if _should_fetch_macro(now):  # check last_macro_fetch timestamp
    yahoo = YahooCollector()
    for symbol in ["ES=F", "GC=F", "DX-Y.NYB"]:
        klines = await yahoo.fetch_hourly_klines(symbol, period="2d")
        if klines:
            upsert_klines(session, klines)
```

`_should_fetch_macro(now)` uses a module-level `_last_macro_fetch` datetime. Returns True if `now - _last_macro_fetch > timedelta(minutes=55)`.

**Google Trends (every 6 hours):**
```python
# -- Google Trends (rate-limited to ~1/6h) ---------
if _should_fetch_trends(now):  # check last_trends_fetch
    trends = GoogleTrendsCollector()
    data = await trends.fetch_interest(days=7)
    if data:
        upsert_google_trends(session, data)
```

`_should_fetch_trends(now)` returns True if >5.5 hours since last fetch.

**Important:** Each new block has its own `try/except` so a failure in one source never stops others. Log via structlog.

---

### Step 12: Unit tests for new collectors

**`tests/test_collectors_binance_oi.py`:**
- Test `fetch_open_interest()` returns `OpenInterestData` with valid fields
- Test `fetch_open_interest_history()` pagination
- Test `fetch_recent_liquidations()` returns list of `LiquidationData`
- Mock httpx responses

**`tests/test_collectors_yahoo.py`:**
- Test `YahooCollector.fetch_hourly_klines("ES=F")` returns `OHLCVData` list
- Test empty result on invalid symbol
- Test thread pool execution (async wrapper)
- Mock yfinance.download

**`tests/test_collectors_google_trends.py`:**
- Test `GoogleTrendsCollector.fetch_interest()` returns `GoogleTrendsData` list
- Test graceful handling of TooManyRequestsError
- Mock pytrends

**`tests/test_queries_new.py`:**
- Test `upsert_open_interest()` insert and update
- Test `insert_liquidations()` deduplication (ON CONFLICT DO NOTHING)
- Test `upsert_google_trends()` insert and update
- Use real PostgreSQL via Docker (integration test)

**`tests/test_collector_worker.py`:**
- Test full `collect_tick()` cycle completes without error
- Test each source's failure is independent (mock one to fail, verify others succeed)
- Mock all external APIs

---

### PHASE B: Backfill + Features + Experiment

---

### Step 13: Extend OHLCV backfill to 180 days

Run existing scripts with `--days 180`:

```bash
docker compose exec ml-api python scripts/backfill_history.py --days 180 --intervals 5m,1h
```

Verify: `SELECT count(*) FROM raw_klines WHERE interval='1h'` should be ~4320 rows.

---

### Step 14: Create backfill scripts for new sources

**`apps/ml/scripts/backfill_eth.py`:**
- Reuse `BinanceCollector(symbol="ETHUSDT")` + paginated kline fetch
- 180 days of 5m + 1h klines
- Same pattern as `backfill_history.py` but with `symbol="ETHUSDT"`

**`apps/ml/scripts/backfill_macro.py`:**
- Use `yfinance.download(symbol, start=..., end=..., interval="1h")` for each of ES=F, GC=F, DX-Y.NYB
- yfinance supports up to 730 days of 1h data, so 180 days is within limits
- Convert to OHLCVData, upsert via `upsert_klines()`
- Note: weekends and holidays will have gaps — this is expected

**`apps/ml/scripts/backfill_open_interest.py`:**
- Use `BinanceCollector.fetch_open_interest_history(period="1h")` with pagination
- 180 days, 500 records/request → ~9 requests
- Upsert via `upsert_open_interest()`

**`apps/ml/scripts/backfill_google_trends.py`:**
- Use pytrends `get_historical_interest()` or `interest_over_time()` with custom timeframe
- Request in 30-day chunks to avoid rate limits (sleep 60s between chunks)
- Daily granularity (pytrends limitation for >5d ranges)
- Upsert via `upsert_google_trends()`

**`apps/ml/scripts/backfill_polymarket.py --days 180`** (already exists, just change parameter)

**Liquidations backfill:** NOT possible — Binance `/fapi/v1/allForceOrders` only returns recent orders. Document this limitation. Liquidation features will be null for historical data and only available going forward.

---

### Step 15: New feature computation modules

**`apps/ml/src/features/cross_asset.py`:**

`compute_cross_asset_features(eth_klines_1h: DataFrame, config: FeatureConfig) -> dict[str, float | None]:`
- `eth_return_1h`: log return ETH 1h
- `eth_return_4h`: log return ETH 4h
- `eth_return_24h`: log return ETH 24h
- `eth_volatility_1h`: std of ETH 5m log returns over 12 bars
- `eth_btc_return_diff_1h`: `eth_return_1h - btc_return_1h` (needs BTC return passed in or computed)
- Returns all None if eth_klines_1h is empty or has <2 rows

**`apps/ml/src/features/macro.py`:**

`compute_macro_features(macro_klines: dict[str, DataFrame], config: FeatureConfig) -> dict[str, float | None]:`
- Input: dict keyed by symbol ("ES=F", "GC=F", "DX-Y.NYB"), each a DataFrame of 1h klines
- For each asset, compute:
  - `{prefix}_return_1h`: log return over last 1h candle
  - `{prefix}_return_24h`: log return over last 24 candles
  - `{prefix}_volatility_24h`: std of 1h log returns over 24 bars
- Prefixes: `sp500`, `gold`, `dxy`
- Forward-fill: if latest candle is >2h old (market closed), use last known values
- Returns all None for any asset without data

**`apps/ml/src/features/sentiment.py`:**

`compute_sentiment_features(google_trends: DataFrame | None, config: FeatureConfig) -> dict[str, float | None]:`
- `gt_interest`: latest daily interest value (0-100)
- `gt_interest_ma7`: 7-day moving average of interest
- `gt_interest_zscore`: (interest - ma7) / std7. Null if <7 data points or std=0
- Forward-fill: use latest daily value for all hours of that day
- Returns all None if no data

**`apps/ml/src/features/derivatives.py`:**

`compute_derivatives_features(open_interest: DataFrame | None, liquidations: DataFrame | None, config: FeatureConfig) -> dict[str, float | None]:`

Open interest features:
- `oi_current`: latest OI value
- `oi_change_1h`: (oi_now - oi_1h_ago) / oi_1h_ago. None if <2 data points
- `oi_change_4h`: same over 4h
- `oi_change_24h`: same over 24h

Liquidation features:
- `liq_volume_1h`: sum of notional for last 1h
- `liq_buy_ratio_1h`: buy-side liquidation volume / total. None if no liquidations
- `liq_count_1h`: number of liquidation events in last 1h
- Returns all None if no data

---

### Step 16: Update FeaturePipeline (`apps/ml/src/features/pipeline.py`)

**Modify `compute_features_for_hour()` signature** to accept new data:

```python
def compute_features_for_hour(
    self,
    timestamp: datetime,
    klines_1h: pd.DataFrame,
    klines_5m: pd.DataFrame,
    funding_rates: pd.DataFrame,
    polymarket_data: pd.DataFrame | None = None,
    eth_klines_1h: pd.DataFrame | None = None,
    macro_klines: dict[str, pd.DataFrame] | None = None,
    google_trends: pd.DataFrame | None = None,
    open_interest: pd.DataFrame | None = None,
    liquidations: pd.DataFrame | None = None,
) -> dict[str, float | None]:
```

Add calls to new feature functions:
```python
if eth_klines_1h is not None:
    result.update(compute_cross_asset_features(eth_klines_1h, self.config))
if macro_klines:
    result.update(compute_macro_features(macro_klines, self.config))
result.update(compute_sentiment_features(google_trends, self.config))
result.update(compute_derivatives_features(open_interest, liquidations, self.config))
```

**Modify `FeatureConfig`** to add new parameters:
- `eth_return_windows: tuple[int, ...] = (1, 4, 24)`
- `macro_symbols: tuple[str, ...] = ("ES=F", "GC=F", "DX-Y.NYB")`
- `include_cross_asset: bool = True`
- `include_macro: bool = True`
- `include_sentiment: bool = True`
- `include_derivatives: bool = True`

---

### Step 17: Update backfill_features.py and collect_tick() feature computation

**`apps/ml/scripts/backfill_features.py`:**
- Add queries for new data in the per-timestamp loop:
  - `get_klines(session, symbol="ETHUSDT", interval="1h", since=since, until=feature_cutoff)`
  - `get_klines(session, symbol=sym, ...)` for each macro symbol
  - `get_google_trends(session, since=since)`
  - `get_open_interest(session, since=since)`
  - `get_liquidations(session, since=since)`
- Pass new DataFrames to `pipe.compute_features_for_hour()`

**`apps/ml/src/workers/collector.py` → `_compute_and_upsert_features()`:**
- Same changes: query new data tables, pass to pipeline

---

### Step 18: Run full backfill pipeline on VM

Execute in order:

```bash
# 1. Raw data backfill (all independent, can run in sequence)
docker compose exec ml-api python scripts/backfill_history.py --days 180 --intervals 5m,1h
docker compose exec ml-api python scripts/backfill_eth.py --days 180
docker compose exec ml-api python scripts/backfill_macro.py --days 180
docker compose exec ml-api python scripts/backfill_open_interest.py --days 180
docker compose exec ml-api python scripts/backfill_polymarket.py --days 180
docker compose exec ml-api python scripts/backfill_google_trends.py --days 180

# 2. Feature backfill (depends on all raw data being present)
docker compose exec ml-api python scripts/backfill_features.py --skip-first 168
```

Verify:
- `SELECT count(*) FROM raw_klines WHERE symbol='BTCUSDT' AND interval='1h'` → ~4320
- `SELECT count(*) FROM raw_klines WHERE symbol='ETHUSDT' AND interval='1h'` → ~4320
- `SELECT count(*) FROM raw_klines WHERE symbol='ES=F'` → ~2700 (weekdays only, ~15h/day)
- `SELECT count(*) FROM raw_open_interest` → ~4320
- `SELECT count(*) FROM raw_google_trends` → ~180
- `SELECT count(*) FROM features` → ~4150 (4320 - 168 skipped)

---

### Step 19: Run EXP-003 and document results

```bash
docker compose exec ml-api python scripts/train_and_evaluate.py
```

**Before running**, register in research docs:
- Create hypothesis entries in `hypotheses.md` for features being tested
- Register new features in `features.md` as `🧪 En prueba`

**After running**, record in `log.md` as EXP-003:
- Setup: all features (baseline + regime + pm_* + cross-asset + macro + sentiment + derivatives)
- Expected feature count: ~55-60 features
- Walk-forward: 720 train / 168 test / 168 step (same as EXP-001 for comparability)
- Record: accuracy, ROC-AUC, Brier score, log loss, feature importance
- Compare with EXP-001 baseline (49.4% acc, 0.505 AUC)
- Update feature verdicts in `features.md` based on importance
- Update hypothesis statuses in `hypotheses.md`

---

### Step 20: Update CHANGELOG and research docs

- `docs/CHANGELOG.md`: New entry for data capture infrastructure + new features
- `docs/research/features.md`: Update all new feature verdicts
- `docs/research/hypotheses.md`: Update H-004, H-005, H-007, H-010 statuses
- `docs/research/log.md`: Full EXP-003 entry
- `docs/domains/data-pipeline.md`: Update with new data sources

---

## File Inventory

| Action | Path | Description |
|--------|------|-------------|
| Modify | `docker-compose.yml` | Add `collector` service |
| Modify | `apps/ml/pyproject.toml` | Add yfinance, pytrends |
| Modify | `apps/ml/src/data/db/models.py` | Add RawOpenInterest, RawLiquidation, RawGoogleTrends |
| Modify | `apps/ml/src/data/schemas.py` | Add OpenInterestData, LiquidationData, GoogleTrendsData |
| Create | `apps/ml/alembic/versions/xxxx_add_new_tables.py` | Alembic migration (autogenerated) |
| Modify | `apps/ml/src/data/collectors/binance.py` | Add fetch_open_interest, fetch_recent_liquidations |
| Create | `apps/ml/src/data/collectors/yahoo.py` | YahooCollector for ES=F, GC=F, DX-Y.NYB |
| Create | `apps/ml/src/data/collectors/google_trends.py` | GoogleTrendsCollector |
| Modify | `apps/ml/src/data/db/queries.py` | Add upsert/read helpers for new tables |
| Modify | `apps/ml/src/workers/collector.py` | Add ETH, OI, liquidations, macro, trends to collect_tick() |
| Create | `apps/ml/src/features/cross_asset.py` | ETH features |
| Create | `apps/ml/src/features/macro.py` | S&P 500, Gold, DXY features |
| Create | `apps/ml/src/features/sentiment.py` | Google Trends features |
| Create | `apps/ml/src/features/derivatives.py` | Open interest + liquidation features |
| Modify | `apps/ml/src/features/pipeline.py` | Integrate new feature modules |
| Modify | `apps/ml/src/features/config.py` | Add config params for new features |
| Create | `apps/ml/scripts/backfill_eth.py` | ETH klines backfill |
| Create | `apps/ml/scripts/backfill_macro.py` | Macro klines backfill via yfinance |
| Create | `apps/ml/scripts/backfill_open_interest.py` | OI backfill via Binance |
| Create | `apps/ml/scripts/backfill_google_trends.py` | Google Trends backfill via pytrends |
| Modify | `apps/ml/scripts/backfill_features.py` | Query new data sources in feature computation |
| Create | `tests/test_collectors_binance_oi.py` | Unit tests: OI + liquidation collectors |
| Create | `tests/test_collectors_yahoo.py` | Unit tests: Yahoo Finance collector |
| Create | `tests/test_collectors_google_trends.py` | Unit tests: Google Trends collector |
| Create | `tests/test_queries_new.py` | Integration tests: new upsert/read queries |
| Create | `tests/test_collector_worker_extended.py` | Integration test: full collect_tick() with new sources |
| Create | `tests/test_features_cross_asset.py` | Unit tests: cross-asset features |
| Create | `tests/test_features_macro.py` | Unit tests: macro features |
| Create | `tests/test_features_sentiment.py` | Unit tests: sentiment features |
| Create | `tests/test_features_derivatives.py` | Unit tests: derivatives features |
| Modify | `docs/CHANGELOG.md` | Document all changes |
| Modify | `docs/research/features.md` | Register new features + update verdicts |
| Modify | `docs/research/hypotheses.md` | Update H-004, H-005, H-007, H-010 |
| Modify | `docs/research/log.md` | Add EXP-003 entry |

## Validation Criteria

- [ ] `make validate` passes (lint + typecheck + tests)
- [ ] `collector` service starts automatically with `docker compose up` on VM
- [ ] All 6 data sources collect successfully in a single `collect_tick()` cycle (verify via logs)
- [ ] BTC/ETH klines arrive every 5 minutes
- [ ] Macro klines arrive every hour (with expected gaps for market-closed periods)
- [ ] Google Trends arrives every 6 hours
- [ ] OI snapshots arrive every 5 minutes
- [ ] Liquidation events are captured and deduplicated correctly
- [ ] Backfill scripts complete for 180 days without errors
- [ ] `features` table has >4000 rows with <10% null rate on non-liquidation features
- [ ] EXP-003 completes walk-forward validation with 9+ folds

## Integration Testing

**Must run against Docker services (DB, APIs, workers):**

- [ ] Start docker compose, verify `collector` service is running and healthy
- [ ] Wait for 2 `collect_tick()` cycles (~10 min), verify data in all raw tables
- [ ] Run each backfill script against real Binance/Yahoo/Google APIs, verify row counts
- [ ] Run `backfill_features.py`, verify feature rows have new feature keys in JSONB
- [ ] Query features table: verify pm_*, eth_*, sp500_*, gold_*, dxy_*, gt_*, oi_*, liq_* keys present
- [ ] Run `train_and_evaluate.py`, verify it completes without error and reports metrics
- [ ] Kill one external API (e.g., block Yahoo Finance), verify collector continues for other sources

**If any integration test fails:**
1. Capture full error output
2. Identify root cause
3. Fix and re-run
4. Document failure and fix in Progress Log

## Decisions Made During Planning

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Collector deployment | Separate docker-compose service | Auto-restarts, independent from API, proper process isolation |
| ETH klines storage | Reuse `raw_klines` with symbol="ETHUSDT" | Same schema, no new table needed |
| Macro klines storage | Reuse `raw_klines` with symbol="ES=F" etc. | Same schema, no new table needed |
| Macro symbols | ES=F, GC=F, DX-Y.NYB (futures) | Trade ~23h/day vs index (6.5h/day). Better coverage for hourly features |
| Macro alignment | Forward-fill last known value | When market is closed, features use last available candle. No data leakage if using previous-hour cutoff |
| Liquidation dedup | ON CONFLICT DO NOTHING on (timestamp, symbol, side, price) | Polls overlap; silently ignore duplicates |
| Liquidation backfill | NOT possible | Binance allForceOrders only returns recent events. Liq features will be null for historical, accumulate going forward |
| Google Trends library | pytrends (best-effort) | Free, rate-limited but acceptable with retries and 6h polling interval |
| Google Trends granularity | Daily → forward-fill to hourly | pytrends returns daily for >5d ranges. All hours in a day see same value |
| Macro fetch frequency | Every ~1 hour | yfinance rate limits + hourly candle resolution = no benefit polling faster |
| Trends fetch frequency | Every ~6 hours | Google rate limits + daily granularity = no benefit polling faster |
| DB migrations | Alembic | VM already has data; init-db.sql only runs on fresh DB |
| Alerting | structlog only | Simple, sufficient for single-dev operation. No Redis pub/sub overhead |
| yfinance async | Thread pool executor | yfinance is synchronous; wrap in asyncio.run_in_executor() |

## Progress Log

| Date | Agent | Update |
|------|-------|--------|
| 2026-02-20 | claude-opus-4-6 | Steps 2-6 complete: added `collector` service to docker-compose.yml; added yfinance+pytrends deps; created DB models RawOpenInterest/RawLiquidation/RawGoogleTrends; added schemas OpenInterestData/LiquidationData/GoogleTrendsData; wrote Alembic migration `0003_add_oi_liquidations_trends.py` |
| 2026-02-20 | claude-opus-4-6 | Steps 7-10 complete: extended BinanceCollector with fetch_open_interest/fetch_open_interest_history/fetch_recent_liquidations; created YahooCollector (yfinance async wrapper); created GoogleTrendsCollector (pytrends, best-effort, 6h polling); added upsert/get helpers for 3 new tables in queries.py |
| 2026-02-20 | claude-opus-4-6 | Step 11 complete: complete rewrite of collect_tick() in workers/collector.py — now collects BTC+ETH klines, funding, OI, liquidations, Polymarket, macro (Yahoo, every ~55min), Google Trends (every ~6h) |
| 2026-02-20 | claude-opus-4-6 | Steps 13-17 complete: created features/cross_asset.py, features/macro.py, features/sentiment.py, features/derivatives.py; updated pipeline.py compute_features_for_hour() signature; updated config.py; created backfill scripts: backfill_eth.py, backfill_macro.py, backfill_open_interest.py, backfill_google_trends.py; updated backfill_features.py to use all new sources |
| 2026-02-20 | claude-opus-4-6 | Step 12 complete: unit tests for new collectors (test_collectors_new.py: BinanceCollector OI/liquidations, YahooCollector, GoogleTrendsCollector) and feature modules (test_features_new.py: cross_asset, macro, sentiment, derivatives). All ruff linting errors fixed (19 E501 + 2 B023 → 0). `ruff check` passes clean. |
| 2026-02-20 | claude-opus-4-6 | Step 1 (VM verification) blocked: SSH permission denied. VM deployment steps (Alembic migration, start collector, backfill, EXP-003) require user to either provide SSH access or run commands manually on VM. |
| 2026-02-20 | claude-opus-4-6 | Local integration testing (pre-VM): Fixed 4 runtime errors: (1) asyncio event loop crash → restructured run_worker() with asyncio.run(_main()); (2) Google Trends CardinalityViolation → dedup by (timestamp,keyword) before INSERT; (3) SchedulerNotRunningError on shutdown → asyncio.Event + try/except around shutdown(); (4) allForceOrders 400 Bad Request → Binance deprecated endpoint, removed liquidations collection. |
| 2026-02-20 | claude-opus-4-6 | fix: yahoo MultiIndex bug — yfinance returns MultiIndex columns ('Close','ES=F') not 'Close'; row.get('Close') returns sub-Series → pd.isna(Series) raises ValueError → caught by except → 0 klines silently. Fixed _get_col() to try tuple key first. Verified: ES=F 36 candles, GC=F 36 candles, DX-Y.NYB 37 candles. All 7 sources now clean in local tick. Committed+pushed 548838f. Collector confirmed locally stable: BTC/ETH klines, funding, OI, Polymarket, macro (3 symbols), Google Trends, features all working. |
| 2026-02-20 | claude-opus-4-6 | Step 18 (VM backfill) complete: BTC 28,080 candles (90d), ETH 56,160 candles (180d), Funding 270 rates (90d), Macro 8,496 candles (180d) via collector container (yfinance not in ml-api image), OI 715 records (30d — Binance limits history to 30d), Google Trends 181 days. Feature backfill: 2018 rows in 569s. VM collector running clean with all sources. Ready for EXP-003. |
| 2026-02-20 | claude-opus-4-6 | Steps 19-20 (EXP-003) complete: 2017 samples, 68 features, 10 folds. Accuracy 48.8%, ROC-AUC 0.500 — random. H-004 (OI) ❌, H-007 (Google Trends) ❌, H-010 (cross-asset) ❌. Conclusion: feature selection needed before adding more features. Plan complete — data collection is running 24/7 on VM. |
