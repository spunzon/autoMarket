# Task: EXP-018 Data Collectors

Read docs/plans/exp018-new-data-collectors.md for the full spec first.

## What to implement

1. **Alembic migration** `apps/ml/alembic/versions/new_data_001_orderbook_deribit.py`
   - New table `raw_orderbook`: id SERIAL PK, timestamp TIMESTAMPTZ, symbol VARCHAR(20) DEFAULT 'BTCUSDT', mid_price FLOAT, bid_vol_05pct FLOAT, ask_vol_05pct FLOAT, imbalance_05pct FLOAT, bid_vol_1pct FLOAT, ask_vol_1pct FLOAT, imbalance_1pct FLOAT, bid_vol_2pct FLOAT, ask_vol_2pct FLOAT, imbalance_2pct FLOAT, bid_levels_05pct INTEGER, ask_levels_05pct INTEGER, created_at TIMESTAMPTZ DEFAULT NOW()
   - New table `raw_deribit_options`: id SERIAL PK, timestamp TIMESTAMPTZ, currency VARCHAR(10) DEFAULT 'BTC', put_call_ratio FLOAT, iv_skew_25d FLOAT, atm_iv FLOAT, total_open_interest FLOAT, put_volume FLOAT, call_volume FLOAT, raw_json JSONB, created_at TIMESTAMPTZ DEFAULT NOW()
   - Check existing migrations for correct down_revision

2. **Order Book Collector** `apps/ml/src/data/collectors/orderbook.py`
   - `async def fetch_orderbook_snapshot()` via httpx
   - GET https://api.binance.com/api/v3/depth?symbol=BTCUSDT&limit=500
   - Compute: mid_price = (best_bid + best_ask) / 2
   - For each band (0.5%, 1%, 2%): sum bid qty where price >= mid*(1-band), sum ask qty where price <= mid*(1+band)
   - imbalance = (bid_vol - ask_vol) / (bid_vol + ask_vol)
   - `def save_orderbook_snapshot(db, snapshot)` inserts into raw_orderbook

3. **Deribit Options Collector** `apps/ml/src/data/collectors/deribit.py`
   - `async def fetch_deribit_options()` via httpx
   - GET https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=option
   - Extract put_call_ratio, iv_skew_25d, atm_iv from response
   - For skew: find puts and calls near 25-delta, compute put_iv - call_iv
   - For ATM IV: find instrument with strike nearest to current BTC price, shortest expiry
   - `def save_deribit_snapshot(db, snapshot)` inserts into raw_deribit_options

4. **BTCUSDT_PERP klines** - extend existing klines collector
   - Find where BTCUSDT 5m spot is collected
   - Add BTCUSDT_PERP using https://fapi.binance.com/fapi/v1/klines endpoint
   - Store in raw_klines with symbol='BTCUSDT_PERP', same intervals: 5m, 15m, 1h

5. **Liquidations Collector** `apps/ml/src/data/collectors/liquidations.py`
   - `async def fetch_recent_liquidations()` via httpx
   - GET https://fapi.binance.com/fapi/v1/forceOrders?symbol=BTCUSDT&limit=1000
   - Add header: X-MBX-APIKEY from env BINANCE_API_KEY
   - Deduplicate before insert
   - `def save_liquidations(db, liquidations)` bulk insert into raw_liquidations

6. **Backfill script** `apps/ml/scripts/backfill_btc_perp.py`
   - Backfill 180 days of BTCUSDT_PERP klines (5m, 15m, 1h)
   - Same pattern as existing backfill scripts

7. **Wire into collector** - find the main async collect loop (collector.py or collect_tick.py)
   - Add orderbook + liquidations every tick
   - Add deribit every 5 ticks
   - Add perp klines every tick

8. **Tests**: test_orderbook_collector.py, test_deribit_collector.py (mock APIs)

## Important
- Use httpx for async HTTP (already in deps)
- Follow existing collector patterns exactly
- Graceful error handling — log and return None, never crash the main loop
- SQLAlchemy sessions for all DB ops

## After implementing

Run in order:
```bash
docker compose exec ml-api alembic -c alembic/alembic.ini upgrade head
docker compose exec ml-api python scripts/backfill_btc_perp.py
docker compose restart collector
docker compose exec ml-api python -c "from src.data.db.session import SessionLocal; from sqlalchemy import text; db=SessionLocal(); print('orderbook rows:', db.execute(text('SELECT COUNT(*) FROM raw_orderbook')).scalar())"
git add -A && git commit -m "feat: EXP-018 collectors — orderbook, perp klines, liquidations, deribit options"
git push
openclaw system event --text "EXP-018 collectors done: orderbook, perp klines, liquidaciones, deribit. Acumulando datos." --mode now
```
