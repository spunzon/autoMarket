# Polymarket BTC Hourly Predictor — Claude Code Context

## Project Overview

Prediction system for Bitcoin hourly contracts on Polymarket. Predicts whether BTC goes up or down in the next hour, compares with Polymarket's market price, and bets when there is positive expected value.

**Core principle**: We don't need to predict Bitcoin perfectly. We need to predict BETTER than the market consensus reflected in the Polymarket price.

## Architecture

Monorepo with two main services, fully dockerized:

- **apps/web/** — Next.js (TypeScript): Frontend dashboard + BFF (API routes)
- **apps/ml/** — Python (FastAPI): ML pipeline, inference API, data collection, background workers

Infrastructure: Docker Compose (dev + prod), PostgreSQL/TimescaleDB, Redis.

## Current State (Sprint 1 — Complete)

All services are running via `docker compose up`:

| Service | Port | Status |
|---------|------|--------|
| Next.js | :3000 | Running, dashboard + health endpoint OK |
| FastAPI | :8000/docs | Running, health endpoint OK |
| PostgreSQL + TimescaleDB | :5432 | Healthy, extension v2.25.0 |
| Redis | :6379 | Healthy |

### What's done (Sprint 0 + Sprint 1)
- Full directory structure for the monorepo
- Docker Compose with healthchecks for db and redis (+ tests/scripts volume mount for ml-api)
- Next.js app with Tailwind v4, Prisma schema (Bet, DailyMetric, UserSettings, SystemAlert)
- FastAPI app with SQLAlchemy models (RawKline, RawFunding, RawPolymarket, Feature, Prediction, ModelRegistry)
- Alembic migration setup
- Health endpoints on both services (`/api/health` and `/api/v1/health`)
- **Pydantic data schemas** (`src/data/schemas.py`): OHLCVData (with `interval` field), FundingRateData, PolymarketData, FeatureVector
- **Binance collector** (`src/data/collectors/binance.py`): async OHLCV klines (with pagination + interval support), funding rates (current + history), 24h stats — all with retry/backoff via tenacity
- **DB queries** (`src/data/db/queries.py`): upsert_klines (PK includes interval), upsert_funding_rates, upsert_polymarket (PostgreSQL ON CONFLICT DO UPDATE), get_latest_kline_timestamp (optional interval filter)
- **RawKline model**: composite PK `(timestamp, symbol, interval)` — supports storing 5m and 1h candles in the same table without conflicts
- **Polymarket collector** (`src/data/collectors/polymarket.py`): fetches active BTC hourly up/down contracts from Gamma API (series_id=10114), orderbook from CLOB API, price history — with retry/backoff via tenacity
- **Collector worker** (`src/workers/collector.py`): APScheduler-based loop every 5 min — fetches klines + funding + Polymarket, upserts to DB, never stops on transient errors
- **Backfill script** (`scripts/backfill_history.py`): downloads 90 days of historical Binance klines (5m + 1h), paginates through 1000-candle limit, ASCII progress bar, idempotent upsert, 100ms rate-limit delay
- **Dashboard layout** (`components/layout/`): dark theme sidebar with navigation (lucide-react icons), sticky header with live BTC price ticker, mobile-responsive with hamburger menu overlay
- **Dashboard components** (`components/dashboard/`): BtcPriceCard (live price + 24h change/high/low), PriceChart (Recharts AreaChart, 24h hourly candles, green/red dynamic coloring), SystemStatus (ML API + Database + Redis health with color-coded dots)
- **SWR hooks** (`hooks/`): use-btc-price, use-btc-klines, use-health — all with 30s auto-refresh (`refreshInterval: 30_000`)
- **Aggregated health endpoint** (`/api/health`): checks ML API (3s timeout), Database (Prisma singleton), Redis (connect + ping) — returns overall healthy/degraded/unhealthy
- **Dark theme** (`globals.css`): CSS variables with `@theme inline` for Tailwind v4 + shadcn/ui compatibility, green primary (#22c55e), zinc-based dark palette
- **Tests**: 53 total — 16 Binance collector, 20 Polymarket collector, 11 DB queries, 3 worker, 3 schema

### Polymarket API Reference
- **Gamma API** (`https://gamma-api.polymarket.com`): market discovery, prices, metadata
- **CLOB API** (`https://clob.polymarket.com`): orderbook depth, price history
- **BTC Hourly Series**: `series_id=10114`, outcomes are "Up"/"Down", resolves on Binance BTC/USDT 1h candle

### What's NOT done yet
- Prisma migration not yet applied (run `npx prisma migrate dev` inside web container)
- Alembic migration not yet generated (run `alembic revision --autogenerate` inside ml container)
- No ML dependencies installed (pymc, lightgbm, etc. are in `[ml]` optional group)
- No features, models, or decision layer implemented
- Dashboard pages for models, settings, and predictions not yet built

## Mandatory Versions

**Always use these versions in all config files:**

- Next.js 16.1+, React 19.2, TypeScript 5.7+
- Tailwind CSS v4 (CSS-first config, `@import "tailwindcss"`)
- Prisma 6.19+
- Recharts 2.15+ (NOT v3)
- SWR 2.3+
- Python 3.11, FastAPI 0.115+, Pydantic 2.10+
- SQLAlchemy 2.0+, Alembic 1.14+, psycopg 3.2+ (NOT psycopg2)
- NumPy >=1.26,<2.1, pandas 2.2+
- Docker images: node:22-alpine, python:3.11-slim, timescale/timescaledb:latest-pg17, redis:7-alpine

See `VERSIONES_COMPATIBILIDAD.md` for full version details.

## Key Technical Decisions

- **SQLAlchemy dialect**: Use `postgresql+psycopg://` (psycopg v3), NOT `postgresql://` (which defaults to psycopg2)
- **DB ownership**: Prisma owns web tables (Bet, DailyMetric, UserSettings, SystemAlert). SQLAlchemy owns data tables (raw_klines, raw_funding, raw_polymarket, features, predictions, model_registry). Both point to the same DB, no conflicts.
- **Communication**: Next.js calls FastAPI via HTTP REST (`ML_API_URL=http://ml-api:8000`)
- **Background tasks**: APScheduler (NOT Celery)
- **State management**: SWR with polling (NOT Redux/Zustand)
- **Charts**: Recharts (NOT D3)
- **Tailwind v4**: No `tailwind.config.ts` needed. Config via CSS `@theme` directive in `globals.css`.

## Sprint Plan

| Sprint | Focus | Status |
|--------|-------|--------|
| 0 | Scaffolding + Docker | **DONE** |
| 1 | Data Pipeline + Dashboard basico | **DONE** |
| 2 | Features + Edge Analysis | Pending |
| 3 | Models + Evaluation | Pending |
| 4 | Decision Layer + Paper Trading | Pending |
| 5 | Infrastructure + Deploy (Terraform + VPS) | Pending |

## Development Commands

```bash
# Start all services
docker compose up

# Rebuild after Dockerfile changes
DOCKER_BUILDKIT=0 docker compose build

# Run Prisma migrations (inside web container)
docker compose exec web npx prisma migrate dev

# Run Alembic migrations (inside ml container)
docker compose exec ml-api alembic upgrade head

# Run Python tests
docker compose exec ml-api python -m pytest tests/ -v

# Backfill historical data (90 days, 5m + 1h klines)
docker compose exec ml-api python scripts/backfill_history.py

# Check logs
docker compose logs web --tail 50
docker compose logs ml-api --tail 50

# Test health endpoints
curl http://localhost:3000/api/health
curl http://localhost:8000/api/v1/health
```

## File Structure Reference

See `PLAN_PROYECTO_V2.md` section "Estructura del Monorepo" for the complete directory tree.

## Plan Documents

- `PLAN_PROYECTO_V1.md` — Feature specs, models, metrics, decision logic
- `PLAN_PROYECTO_V2.md` — Architecture, Docker, Terraform, sprint breakdown
- `GUIA_PROMPTS_POR_SPRINT.md` — Prompts per sprint
- `VERSIONES_COMPATIBILIDAD.md` — Exact verified versions for all dependencies
