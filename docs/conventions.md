# Conventions

## Pinned Versions

### Python (ml-api)
- Python 3.11 (required for PyMC compatibility)
- FastAPI 0.115+, Pydantic 2.10+
- SQLAlchemy 2.0+, Alembic 1.14+, psycopg 3.2+ (NOT psycopg2)
- NumPy >=1.26,<2.1, pandas 2.2+
- APScheduler 3.10+

### Web
- Next.js 16.1+, React 19.2, TypeScript 5.7+
- Tailwind CSS v4 (CSS-first config via `@theme`)
- Prisma 6.19+, SWR 2.3+
- Recharts 2.15+ (NOT v3)

### Docker
- `node:22-alpine`, `python:3.11-slim`
- `timescale/timescaledb:latest-pg17`, `redis:7-alpine`

See `VERSIONES_COMPATIBILIDAD.md` in repo root for full compatibility matrix.

## Code Style

### Python
- **Linter:** ruff (E/W/F/I/N/UP/B/SIM/RUF), line-length=100
- **Formatter:** ruff format
- **Types:** mypy (permissive, ignore-missing-imports)
- **SQLAlchemy dialect:** `postgresql+psycopg://` (psycopg v3)

### Web
- **Linter:** ESLint (next config)
- **Formatter:** Prettier (semi, double quotes, tabWidth 2, printWidth 100)
- **Types:** strict TypeScript (`tsc --noEmit`)
- **Tailwind v4:** No `tailwind.config.ts`. Config via CSS `@theme` in `globals.css`.

## Golden Principles

| # | Rule | Enforcement |
|---|---|---|
| 1 | No Python file >300 lines | Structural test |
| 2 | No `from x import *` | Structural test |
| 3 | Dependency direction: data→features→models→decision→api | Structural test |
| 4 | Collectors return Pydantic models | Structural test |
| 5 | No direct SessionLocal in routes | Structural test |
| 6 | `tsc --noEmit` passes | CI + Makefile |
| 7 | ruff + prettier pass | CI + pre-commit |

## Agent Workflow

```
1. Read CLAUDE.md
2. Check docs/plans/active/ for current plan
3. Read relevant docs/domains/ for context
4. Execute plan steps
5. Run `make validate`
6. Open PR
7. If escalation needed → create GitHub Issue
```

## Escalation Protocol

Agents must stop and escalate via GitHub Issue when:
- Design decisions affect multiple domains
- Breaking dependency upgrades are needed
- Test failures cannot be resolved
- Open questions exist in plans

Format: Issue with options, tradeoffs, and agent recommendation.
