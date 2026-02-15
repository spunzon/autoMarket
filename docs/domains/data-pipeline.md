# Data Pipeline

## Overview

Collects market data from Binance and Polymarket, stores in TimescaleDB for feature engineering.

## Collectors

### Binance (`src/data/collectors/binance.py`)
- `fetch_klines()` — OHLCV candlesticks with interval support (5m, 1h)
- `fetch_klines_paginated()` — Auto-pagination for large date ranges
- `fetch_funding_rate()` / `fetch_funding_rate_history()` — Funding rates
- `fetch_24h_stats()` — 24h rolling statistics
- Retry/backoff via tenacity

### Polymarket (`src/data/collectors/polymarket.py`)
- `fetch_active_btc_markets()` — Active contracts from Gamma API (series_id=10114)
- `fetch_orderbook()` — CLOB orderbook depth
- `fetch_market_history()` — Price history from CLOB API

### API Reference
- **Gamma API** (`https://gamma-api.polymarket.com`): market discovery, prices, metadata
- **CLOB API** (`https://clob.polymarket.com`): orderbook depth, price history
- **BTC Hourly Series**: `series_id=10114`, outcomes "Up"/"Down", resolves on Binance BTC/USDT 1h candle

## Storage

### SQLAlchemy Models (`src/data/db/models.py`)
- `RawKline` — Composite PK `(timestamp, symbol, interval)` supports 5m + 1h in same table
- `RawFunding` — Funding rate snapshots
- `RawPolymarket` — Contract price snapshots
- `Feature`, `Prediction`, `ModelRegistry` — For ML pipeline

### Queries (`src/data/db/queries.py`)
- `upsert_klines()` — PostgreSQL ON CONFLICT DO UPDATE
- `upsert_funding_rates()`, `upsert_polymarket()` — Same pattern
- `get_latest_kline_timestamp()` — With optional interval filter

## Pydantic Schemas (`src/data/schemas.py`)
- `OHLCVData` (with `interval` field)
- `FundingRateData`
- `PolymarketData`
- `FeatureVector`

## Background Worker (`src/workers/collector.py`)
- APScheduler loop every 5 minutes
- Fetches klines (5m) + funding + Polymarket, upserts to DB
- Isolated error handling — never stops on transient failures

## Scripts
- `scripts/backfill_history.py` — 90 days of historical Binance klines (5m + 1h)
- `scripts/backfill_polymarket.py` — Historical Polymarket contract data
