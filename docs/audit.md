# Auditoría — autoMarket (Polymarket BTC Hourly Predictor)

**Fecha:** 2026-02-18
**Auditor:** Fulcrum (agente)

## Stack

| Capa | Tecnología |
|------|-----------|
| Frontend | Next.js 16.1, React 19.2, Tailwind CSS v4, shadcn/ui |
| BFF | Next.js API Routes, Prisma 6.19 |
| ML API | FastAPI 0.115+, Pydantic 2.10+ |
| ML Models | PyMC 5.19+, LightGBM 4.6+, scikit-learn 1.6+, hmmlearn (pendiente) |
| Base de datos | PostgreSQL 17 + TimescaleDB, SQLAlchemy 2.0+, Alembic |
| Cache | Redis 7 |
| Infra | Docker Compose (dev + prod), Terraform (Hetzner) — pendiente |
| Test runner | pytest 8.3+ (Python), sin test runner para TypeScript |
| Linter | ESLint 9 (web), sin linter Python explícito |
| CI/CD | No configurado |

## Estructura actual

Monorepo con 2 apps:
- `apps/web/` — Frontend + BFF (Next.js/TypeScript)
- `apps/ml/` — ML pipeline + API (Python/FastAPI)
- `infra/` — Scripts de inicialización DB + futuro Terraform
- `.claude/CLAUDE.md` — Contexto para Claude Code (bien mantenido)

**66 archivos** en total. Proyecto joven, estructura limpia.

## Dominios de negocio

| Dominio | Directorio | Estado |
|---------|-----------|--------|
| Data Collection | `apps/ml/src/data/` | ✅ Completo (Binance + Polymarket) |
| Feature Engineering | `apps/ml/src/features/` | ❌ Solo __init__.py |
| ML Models | `apps/ml/src/models/` | ❌ Solo __init__.py |
| Evaluation | `apps/ml/src/evaluation/` | ❌ Solo __init__.py |
| Decision/Betting | `apps/ml/src/decision/` | ❌ Solo __init__.py |
| Workers | `apps/ml/src/workers/` | ✅ Collector worker |
| API | `apps/ml/src/api/` | ✅ Health endpoint |
| Dashboard | `apps/web/src/` | ✅ Layout + BTC price + chart + status |

## Estado de documentación

- [x] README útil y completo
- [x] Instrucciones de build/run/test (docker compose)
- [ ] ~~Documentación de arquitectura~~ (existe en PLAN_PROYECTO pero no en formato `docs/ARCHITECTURE.md`)
- [ ] ~~ADRs~~ (decisiones en CLAUDE.md pero no formalizadas)
- [x] Versiones pinneadas (VERSIONES_COMPATIBILIDAD.md)
- [x] CLAUDE.md como contexto de agente

## Estado de calidad

- [x] Tests existentes: 53 tests Python (collectors, queries, worker)
- [ ] ~~Tests TypeScript~~: ninguno
- [x] Linter configurado: ESLint (web)
- [ ] ~~Linter Python~~: no configurado (no ruff/flake8)
- [x] Formatter: implícito vía ESLint
- [ ] ~~CI configurado~~: no hay GitHub Actions
- [x] Type checking: TypeScript (web), Pydantic (ML)
- [x] Docker Compose funcional

## Deuda técnica visible

1. **Sin CI/CD** — no hay pipeline de GitHub Actions
2. **Sin tests TypeScript** — frontend completamente sin tests
3. **Sin linter Python** — no ruff ni flake8 configurado
4. **Prisma migration no aplicada** — schema definido pero sin migrar
5. **Alembic migration no generada** — modelos definidos pero sin migración
6. **Sin comando `validate` unificado** — no hay forma de verificar todo con un comando
7. **Sprints 2-5 vacíos** — features/, models/, evaluation/, decision/ solo tienen __init__.py
8. **CLAUDE_CONVERSATION.md** — log de conversación, probablemente debería estar en .gitignore

## Comandos críticos

| Acción | Comando |
|--------|---------|
| Build & run | `docker compose up` |
| Test Python | `docker compose exec ml-api python -m pytest tests/ -v` |
| Test Web | ❌ No configurado |
| Lint Web | `cd apps/web && npm run lint` |
| Lint Python | ❌ No configurado |
| Backfill data | `docker compose exec ml-api python scripts/backfill_history.py` |
| Health check | `curl localhost:3000/api/health && curl localhost:8000/api/v1/health` |

## Evaluación para sistema agéntico

**Fortalezas:**
- Arquitectura clara y bien documentada
- Docker Compose funcional = entornos efímeros viables
- Tests Python existentes = base para scenarios
- CLAUDE.md bien mantenido = buen punto de partida para agent entry point
- Stack "aburrido" (PostgreSQL, Redis, FastAPI) = predecible para agentes

**Gaps a cubrir:**
1. CI/CD (GitHub Actions) — obligatorio para el pipeline agéntico
2. Comando `validate` unificado
3. Tests TypeScript
4. Linter Python (ruff)
5. Scenarios externos (holdout sets)
6. docs/ARCHITECTURE.md formal
