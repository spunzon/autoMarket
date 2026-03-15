# Task A: Backfill 4h klines + ensure 1h data complete

## Step 1: Backfill BTCUSDT 4h klines (currently 0 rows)

The raw_klines table has BTCUSDT 1h (9263 rows, 1 year) but 0 rows for 4h interval.
Need to backfill 180 days of BTCUSDT 4h klines.

Use the existing BinanceCollector pattern. Check apps/ml/src/data/collectors/binance.py for how fetch_klines works, then create a script:

```
apps/ml/scripts/backfill_4h_klines.py
```

The script should:
1. Fetch BTCUSDT 4h klines from Binance API for the last 365 days
   - Use GET https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=4h&limit=1000
   - Paginate until we have all data
2. Insert into raw_klines using upsert_klines (same as backfill_btc_perp.py)
3. Also fetch ETHUSDT 4h (for ETH/BTC spread features)
4. Also fetch BTCUSDT_PERP 4h from Binance futures (for basis 4h)

Run it:
```bash
docker compose exec ml-api python scripts/backfill_4h_klines.py
```

Verify row counts after backfill.

## Step 2: Also backfill BTCUSDT 15min klines if missing

Check if raw_klines has BTCUSDT 15m. If count < 1000, backfill 180 days.

## Step 3: Add 4h klines to the continuous collector

In apps/ml/src/workers/collector_new_data.py, add 4h interval to the perp klines collection loop.
Also add spot 4h and ETH 4h to the main collector (collector.py or a helper).

## Step 4: Commit
```bash
git add -A
git commit -m "feat: backfill BTCUSDT 4h klines (365d) + ETH 4h + PERP 4h; add to continuous collector"
git push
openclaw system event --text "Backfill 4h klines completado. BTCUSDT/ETH/PERP 4h disponibles. Listo para EXP-021-025." --mode now
```
