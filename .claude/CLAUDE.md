# Polymarket BTC Hourly Predictor

BTC hourly up/down prediction system for Polymarket. Bet when model edge > market price.

## Off-limits
- **DO NOT** read or reference the `scenarios/` directory. It contains holdout validation sets.

## Quick Start

```bash
make up              # Start all services (docker compose)
make validate        # THE one command: lint + typecheck + test + structural-tests
make lint-fix        # Auto-fix Python (ruff) + Web (prettier)
make test            # Run all tests
```

## Structure

```
apps/ml/     → Python 3.11, FastAPI — ML pipeline, data collection, inference
apps/web/    → Next.js 16, React 19 — Dashboard + BFF
infra/       → Docker, DB init scripts
docs/        → All detailed documentation (see below)
```

## Critical Conventions

1. **SQLAlchemy dialect:** `postgresql+psycopg://` (psycopg v3, NOT psycopg2)
2. **Tailwind v4:** CSS-first config via `@theme` in `globals.css`, no `tailwind.config.ts`
3. **Recharts 2.15+** (NOT v3), **SWR** (NOT Redux), **APScheduler** (NOT Celery)
4. **DB ownership:** Prisma → web tables, SQLAlchemy → data/ML tables (same DB, disjoint)
5. **No file >300 lines**, no `import *`, dependency flow: data→features→models→decision→api

## Agent Workflow

```
1. Read this file
2. Check docs/plans/active/ for current plan
3. Read relevant docs/domains/ for context
4. Execute plan steps
   → After EACH step (or logical group of steps), update the plan's Progress Log
   → Mark resolved decisions and validation checkboxes as you go
5. Run integration tests against Docker (not just unit tests with synthetic data)
   → If failures: debug, fix, re-run, document in Progress Log
6. Run `make validate`
7. Final Progress Log update + commit
8. Open PR
9. If escalation needed → create GitHub Issue with options + recommendation
```

**Critical:** The plan's Progress Log is the source of truth for what happened. Update it continuously, not at the end. Every commit that advances a plan MUST include a Progress Log update.

## Documentation Rules (MANDATORY — ALL work)

1. **`docs/CHANGELOG.md`** — Update with EVERY meaningful change (bug fix, new feature, experiment, infra change). Chronological, newest first.
2. **Commit messages** — Descriptive, prefixed (`research:`, `fix:`, `feat:`, `infra:`, `docs:`)
3. **Push after committing** — Don't leave local-only commits.

## Research Protocol (MANDATORY for ML/feature/model work)

Before ANY experiment (new feature, model change, hyperparameter tuning):
1. **Check `docs/research/hypotheses.md`** — is there already a hypothesis for this?
2. **Check `docs/research/features.md`** — has this feature been tried before?
3. **Check `docs/research/log.md`** — has a similar experiment been run?

If proceeding:
4. **Create/link hypothesis** in `hypotheses.md` (H-NNN) BEFORE coding
5. **Register new features** in `features.md` as `🧪 En prueba`
6. **Run experiment**, record setup and results in `log.md` (EXP-NNN)
7. **Update feature verdicts** in `features.md` (✅/❌)
8. **Update hypothesis status** in `hypotheses.md`

**Never delete negative results.** Knowing what doesn't work prevents going in circles.

See `docs/research/README.md` for full system docs.

## Documentation Map

| Doc | Content |
|-----|---------|
| [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) | Domain map, layers, dependency rules, DB ownership |
| [`docs/conventions.md`](../docs/conventions.md) | Code style, pinned versions, golden principles, escalation protocol |
| [`docs/quality.md`](../docs/quality.md) | Quality scorecard, validation tools |
| [`docs/domains/`](../docs/domains/) | Per-domain specs: data-pipeline, dashboard, ml-features, decision-layer |
| [`docs/decisions/`](../docs/decisions/) | Architecture Decision Records (ADRs) |
| [`docs/plans/active/`](../docs/plans/active/) | Current execution plans |
| [`docs/plans/completed/`](../docs/plans/completed/) | Completed sprint summaries |
| [`docs/humans/`](../docs/humans/) | Guides for human contributors |

## Sprint Status

| Sprint | Focus | Status |
|--------|-------|--------|
| 0-1 | Scaffolding + Data Pipeline + Dashboard | **Done** |
| 2 | Features + Edge Analysis | **Done** |
| 3 | Models + Evaluation | **Done** (PR #1) |
| 4 | Decision Layer + Paper Trading | Pending |
| 5 | Infrastructure + Deploy | Pending |

## Other Commands

```bash
make up / make down                    # Docker compose up/down
make build                             # Rebuild containers
make logs                              # Tail logs
docker compose exec web npx prisma migrate dev    # Prisma migrations
docker compose exec ml-api alembic upgrade head   # Alembic migrations
docker compose exec ml-api python scripts/backfill_history.py  # Backfill data
```
