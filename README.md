# Polymarket BTC Hourly Predictor

Prediction system for Bitcoin hourly contracts on Polymarket. Predicts whether BTC goes up or down in the next hour, compares with the Polymarket market price, and bets when there is positive expected value.

## Architecture

```
┌──────────────────────────────────────────────────┐
│                Docker Compose                     │
│                                                   │
│  ┌─────────────┐    ┌──────────────────────┐      │
│  │   Next.js   │◄──►│   Python ML API      │      │
│  │  (frontend  │    │   (FastAPI)           │      │
│  │   + BFF)    │    │   - Inference         │      │
│  │  :3000      │    │   - Model management  │      │
│  └──────┬──────┘    │   :8000               │      │
│         │           └──────────┬────────────┘      │
│         │                      │                   │
│         ▼                      ▼                   │
│  ┌─────────────────────────────────────────┐       │
│  │   PostgreSQL + TimescaleDB  :5432       │       │
│  └─────────────────────────────────────────┘       │
│  ┌─────────────────────────────────────────┐       │
│  │   Redis  :6379                          │       │
│  └─────────────────────────────────────────┘       │
└──────────────────────────────────────────────────┘
```

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 16.1, React 19.2, Tailwind CSS v4, shadcn/ui |
| BFF / API Routes | Next.js API Routes, Prisma 6.19 |
| ML API | FastAPI 0.115+, Pydantic 2.10+ |
| ML Models | PyMC 5.19+, LightGBM 4.6+, scikit-learn 1.6+, hmmlearn |
| Database | PostgreSQL 17 + TimescaleDB, SQLAlchemy 2.0+, Alembic |
| Cache | Redis 7 |
| Infrastructure | Docker Compose, Terraform (Hetzner) |

## Project Structure

```
├── apps/
│   ├── web/                    # Next.js app (frontend + BFF)
│   │   ├── prisma/             # Prisma schema (Bet, DailyMetric, UserSettings, SystemAlert)
│   │   └── src/
│   │       ├── app/            # App Router pages + API routes
│   │       ├── components/     # React components (dashboard, layout, ui)
│   │       ├── lib/            # Utilities (db client, api client)
│   │       └── types/          # TypeScript types
│   └── ml/                     # Python ML service
│       ├── alembic/            # Database migrations
│       └── src/
│           ├── api/            # FastAPI app + routes
│           ├── data/           # Collectors (Binance, Polymarket) + DB models
│           ├── features/       # Feature engineering pipeline
│           ├── models/         # ML models (Bayesian, HMM, LightGBM, Ensemble)
│           ├── evaluation/     # Walk-forward validation, metrics
│           ├── decision/       # Kelly criterion, betting strategy
│           └── workers/        # Background tasks (collector, trainer, predictor)
├── infra/                      # Terraform + deploy scripts
├── docker-compose.yml          # Development
└── docker-compose.prod.yml     # Production (with Traefik TLS)
```

## Quick Start

### Prerequisites

- Docker Desktop running

### Run

```bash
# Copy environment file
cp .env.example .env

# Start all services
docker compose up

# Verify
curl http://localhost:3000/api/health   # Next.js
curl http://localhost:8000/api/v1/health # FastAPI
```

| Service | URL |
|---------|-----|
| Dashboard | http://localhost:3000 |
| ML API Docs | http://localhost:8000/docs |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |

### Database Migrations

```bash
# Prisma (Next.js tables)
docker compose exec web npx prisma migrate dev

# Alembic (Python/ML tables)
docker compose exec ml-api alembic upgrade head
```

### Backfill Historical Data

```bash
# Default: 90 days of 5m + 1h klines
docker compose exec ml-api python scripts/backfill_history.py

# Custom: 30 days, only 1h
docker compose exec ml-api python scripts/backfill_history.py --days 30 --intervals 1h
```

## Current Status

**Sprint 0 (Scaffolding)** — Complete

- Docker Compose running with all 4 services
- Health endpoints on both Next.js and FastAPI
- Prisma schema defined (web tables)
- SQLAlchemy models defined (ML data tables)
- TimescaleDB extension enabled

**Sprint 1 (Data Pipeline + Dashboard)** — Complete

- Pydantic data schemas: OHLCVData, FundingRateData, PolymarketData, FeatureVector
- Binance collector: async OHLCV klines (paginated), funding rates, 24h stats with retry/backoff
- Polymarket collector: BTC hourly up/down contracts from Gamma API + CLOB API (orderbook, price history)
- DB storage layer: PostgreSQL upsert queries (ON CONFLICT DO UPDATE) for klines, funding rates, and Polymarket snapshots
- `RawKline` supports multiple intervals (5m, 1h, etc.) via composite PK `(timestamp, symbol, interval)`
- Collector worker: APScheduler loop every 5 min, fetches Binance + Polymarket, upserts all, resilient to transient errors
- Backfill script: `scripts/backfill_history.py` — downloads 90 days of 5m + 1h klines from Binance with pagination, progress bar, and idempotent upsert
- Next.js dashboard with dark theme, sidebar navigation, BTC price card, 24h price chart (Recharts), system status panel
- `/api/health` aggregated endpoint checking ML API, Database, and Redis
- SWR hooks with 30s auto-refresh for real-time data
- 53 Python tests passing (Binance collector, Polymarket collector, DB queries, worker)

## Documentation

| Document | Description |
|----------|-------------|
| `PLAN_PROYECTO_V1.md` | Feature specs, models, metrics, decision logic |
| `PLAN_PROYECTO_V2.md` | Full architecture, Docker, Terraform, sprint plan |
| `GUIA_PROMPTS_POR_SPRINT.md` | Prompts per sprint for Claude Code |
| `VERSIONES_COMPATIBILIDAD.md` | Verified dependency versions |
