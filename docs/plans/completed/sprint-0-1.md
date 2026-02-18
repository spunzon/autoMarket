# Sprint 0-1: Scaffolding + Data Pipeline + Dashboard

**Status:** completed

## What was done

### Sprint 0 — Scaffolding
- Full monorepo directory structure
- Docker Compose with healthchecks (db, redis)
- Next.js app with Tailwind v4, Prisma schema
- FastAPI app with SQLAlchemy models
- Alembic migration setup
- Health endpoints on both services

### Sprint 1 — Data Pipeline + Basic Dashboard
- Pydantic data schemas (OHLCVData, FundingRateData, PolymarketData, FeatureVector)
- Binance collector (klines, funding rates, 24h stats, pagination, retry/backoff)
- Polymarket collector (Gamma API markets, CLOB orderbook, price history)
- DB upsert queries (PostgreSQL ON CONFLICT DO UPDATE)
- RawKline composite PK (timestamp, symbol, interval)
- Collector worker (APScheduler, every 5 min)
- Backfill scripts (Binance 90d history, Polymarket historical)
- Dashboard layout (dark theme sidebar, sticky header, mobile responsive)
- Dashboard components (BtcPriceCard, PriceChart, SystemStatus)
- SWR hooks with 30s auto-refresh
- Aggregated health endpoint
- 53 tests (16 Binance, 20 Polymarket, 11 DB, 3 worker, 3 schema)
