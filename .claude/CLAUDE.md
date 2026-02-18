# autoMarket — Agent Context

## What is this
Polymarket BTC Hourly Predictor. Predicts BTC up/down in next hour, compares with Polymarket market price, bets when positive expected value.

**Core principle:** Predict BETTER than market consensus, not perfectly.

## Commands

| Action | Command |
|--------|---------|
| Start all | `docker compose up` |
| Rebuild | `DOCKER_BUILDKIT=0 docker compose build` |
| Test Python | `docker compose exec ml-api python -m pytest tests/ -v` |
| Lint web | `cd apps/web && npx eslint .` |
| Health ML | `curl http://localhost:8000/api/v1/health` |
| Health Web | `curl http://localhost:3000/api/health` |
| Backfill | `docker compose exec ml-api python scripts/backfill_history.py` |
| Prisma migrate | `docker compose exec web npx prisma migrate dev` |
| Alembic migrate | `docker compose exec ml-api alembic upgrade head` |

## Structure

```
apps/web/     → Next.js 16.1 (frontend + BFF), Prisma, Tailwind v4
apps/ml/      → FastAPI (ML pipeline + data collection), SQLAlchemy
infra/        → Docker Compose, future Terraform (Hetzner)
docs/         → Architecture, conventions, quality, decisions
```

## Key docs (read these for context)
- Architecture: `docs/ARCHITECTURE.md`
- Conventions: `docs/conventions.md`
- Quality state: `docs/quality.md`
- Decisions: `docs/decisions/`
- Sprint plan: `PLAN_PROYECTO_V2.md`
- Version pinning: `VERSIONES_COMPATIBILIDAD.md`

## Current state
- **Sprint 0-1:** Complete (scaffolding + data pipeline + dashboard)
- **Sprint 2-5:** Pending (features, models, evaluation, decision, deploy)
- **53 Python tests** passing
- **0 TypeScript tests**
- **No CI/CD** yet

## Critical constraints
- Docker Compose is the canonical environment — everything runs inside containers
- SQLAlchemy dialect: `postgresql+psycopg://` (v3), NOT `postgresql://`
- Prisma owns web tables, SQLAlchemy owns ML tables, same DB
- Tailwind v4: CSS-first config via `@theme`, no `tailwind.config.ts`
- APScheduler for background tasks, NOT Celery
- SWR for data fetching, NOT Redux
- Recharts 2.x, NOT v3
- See `VERSIONES_COMPATIBILIDAD.md` for all pinned versions
