# Architecture

## Domain Map

Prediction system for Bitcoin hourly contracts on Polymarket. Predicts whether BTC goes up or down in the next hour, compares with market price, and bets when there is positive expected value.

**Core principle:** We don't need to predict Bitcoin perfectly — just BETTER than the Polymarket consensus.

## Services

| Service | Stack | Port | Role |
|---------|-------|------|------|
| `web` | Next.js 16, React 19, Prisma | :3000 | Dashboard + BFF |
| `ml-api` | Python 3.11, FastAPI | :8000 | ML pipeline, inference, data collection |
| `db` | TimescaleDB (PG17) | :5432 | Time-series + relational storage |
| `redis` | Redis 7 | :6379 | Cache + pub/sub |

## Layer Architecture (ml-api)

```
src/
├── api/          → HTTP layer (FastAPI routes, deps, schemas)
├── data/         → Collectors, DB models, queries, Pydantic schemas
│   ├── collectors/  → Binance, Polymarket API clients
│   └── db/          → SQLAlchemy models, session, upsert queries
├── features/     → Feature engineering (Sprint 2)
├── models/       → ML models (Sprint 3)
├── decision/     → Betting logic (Sprint 4)
├── evaluation/   → Metrics + validation (Sprint 3-4)
└── workers/      → Background jobs (APScheduler)
```

### Dependency Rules

Imports flow **downward only** — enforced by structural tests:

```
data → features → models → decision → api
```

`workers/` sits outside the stack and may import from any layer.

## DB Ownership

| Owner | Tables |
|-------|--------|
| Prisma (web) | Bet, DailyMetric, UserSettings, SystemAlert |
| SQLAlchemy (ml-api) | raw_klines, raw_funding, raw_polymarket, features, predictions, model_registry |

Both connect to the same PostgreSQL database. No conflicts because tables are disjoint.

## Communication

- **Web → ML:** HTTP REST via `ML_API_URL=http://ml-api:8000`
- **Background tasks:** APScheduler (not Celery)
- **State management:** SWR with polling (not Redux)
