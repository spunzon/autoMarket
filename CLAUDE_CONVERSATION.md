Buena pregunta. Te lo simplifico al máximo — el documento es largo y si lo pasas entero a Claude Code lo vas a saturar. La clave es ir módulo a módulo dentro de cada sprint.

## Cómo proceder

**Tienes dos documentos:**
- **Plan v1** → especificación detallada de features, modelos, métricas, Kelly, etc.
- **Plan v2** → arquitectura completa con Next.js, Docker, Terraform, estructura de directorios

**Regla general**: a Claude Code le pasas siempre la estructura de directorios completa (para que sepa dónde va cada cosa) + solo la sección específica del módulo que estás implementando.

---

## Sprint 0: Scaffolding

Este es el más importante porque sienta las bases. Pásale esto en **un solo prompt**:

> Estamos construyendo un sistema de predicción para contratos horarios de Bitcoin en Polymarket. Es un monorepo con Next.js (frontend + BFF) y Python (FastAPI + ML pipeline), todo dockerizado.
>
> **Crea el scaffolding completo del proyecto.**
>
> [PEGAR: la estructura de directorios completa de la Sección B del plan v2, desde `polymarket-btc-predictor/` hasta el último archivo]
>
> [PEGAR: la sección C.1 — docker-compose.yml de desarrollo]
>
> [PEGAR: la sección A.1 — stack Next.js]
>
> [PEGAR: la sección A.2 — schema Prisma]
>
> [PEGAR: la sección B.2 — SQLAlchemy models]
>
> **Criterio de done**: `docker compose up` levanta Next.js en :3000, FastAPI en :8000/docs, PostgreSQL en :5432, Redis en :6379. Ambos servicios tienen endpoint /health que responde OK.

Después de esto, verifica que todo arranca. Si hay problemas, itéralos con Claude Code antes de seguir.

---

## Sprint 1: Data Pipeline + Dashboard básico

Aquí lo partes en **3-4 prompts separados**:

**Prompt 1 — Collectors:**
> Contexto: [pegar estructura de directorios solo de `apps/ml/`]
>
> Implementa el data collector de Binance.
>
> [PEGAR: sección B.3 del plan v2 — el bloque de `src/data/collectors/binance.py`]
>
> [PEGAR: del plan v1 — la sección 1.2 Schemas de datos y 1.3 Recolector Binance]
>
> Incluye tests en `tests/test_collectors.py`.

**Prompt 2 — Storage + Worker:**
> Contexto: ya tenemos el collector de Binance implementado.
>
> Implementa el storage layer y el worker de recolección.
>
> [PEGAR: sección B.2 del v2 — SQLAlchemy models completo]
>
> [PEGAR: sección B.3 del v2 — el bloque de `src/workers/collector.py`]
>
> El worker debe correr cada 5 minutos con APScheduler.

**Prompt 3 — Backfill:**
> Implementa `scripts/backfill_history.py` que descarga 90 días de datos históricos de Binance (BTCUSDT, klines 1h y 5min) y los guarda en PostgreSQL.
>
> [PEGAR: notas relevantes del collector sobre paginación y rate limits]

**Prompt 4 — Dashboard básico:**
> Contexto: [pegar estructura de `apps/web/`]
>
> Implementa el layout básico del dashboard con sidebar usando shadcn/ui y un dashboard principal que muestre:
>
> [PEGAR: la primera mitad de sección A.3 — Dashboard Principal, solo la descripción del layout]
>
> Por ahora solo el precio de BTC (fetch a Binance public API), el gráfico de 24h con recharts, y el SystemStatus que hace fetch a /api/health.

---

## Sprint 2: Features

**Prompt 1 — Price features:**
> Implementa `src/features/price_features.py`
>
> [PEGAR: del plan v1 — sección 2.1 Features de Price Action COMPLETA]
>
> Incluye tests con datos sintéticos conocidos.

**Prompt 2 — Volume features:**
> Implementa `src/features/volume_features.py`
>
> [PEGAR: del plan v1 — sección 2.2 Features de Volumen COMPLETA]

**Prompt 3 — Temporal features + Pipeline:**
> Implementa `src/features/temporal_features.py` y `src/features/pipeline.py`
>
> [PEGAR: del plan v1 — secciones 2.3 y 2.4 completas]
>
> El pipeline debe leer de PostgreSQL y escribir features en la tabla features como JSONB.

**Prompt 4 — Análisis de edge (notebook):**
> Crea el notebook `notebooks/01_eda_polymarket.ipynb` que analice si hay edge explotable.
>
> [PEGAR: del plan v1 — sección 4.3 Análisis de Edge vs Polymarket]

---

## Sprint 3: Modelos

**Prompt 1 — Base + Bayesian:**
> [PEGAR: del plan v1 — secciones 3.1 (base) y 3.2 (bayesian logistic) COMPLETAS]
>
> [PEGAR: del plan v2 — la ruta de la API `/api/v1/predict` con el response schema]

**Prompt 2 — LightGBM + Métricas:**
> [PEGAR: del plan v1 — secciones 3.4 (gradient boost) y 4.1 (métricas)]

**Prompt 3 — Walk-forward:**
> [PEGAR: del plan v1 — sección 4.2 Walk-Forward Validation COMPLETA]

**Prompt 4 — Dashboard de modelos:**
> [PEGAR: sección A.3 del v2 — página de Modelos + componentes CalibrationPlot y ModelPerformance]

---

## Sprint 4: Decision + Paper Trading

**Prompt 1 — Kelly + Strategy:**
> [PEGAR: del plan v1 — secciones 5.1 Kelly y 5.2 Strategy COMPLETAS]

**Prompt 2 — Workers de predicción y paper trading:**
> [PEGAR: del plan v2 — sección B.3 workers `predictor.py` y `paper_trader.py`]

**Prompt 3 — Dashboard completo:**
> [PEGAR: sección A.3 del v2 — componentes que faltan: PredictionCard, EdgeIndicator, BetHistory, PnLChart]
>
> [PEGAR: sección A.4 del v2 — API routes /api/bets y /api/metrics]

---

## Sprint 5: Infra + Deploy

**Prompt 1 — Terraform:**
> [PEGAR: sección D completa del v2 — todo Terraform]

**Prompt 2 — Docker producción:**
> [PEGAR: sección C.2 del v2 — docker-compose.prod.yml]
>
> [PEGAR: secciones A.5 y B.5 — Dockerfiles de producción]

**Prompt 3 — Deploy scripts:**
> [PEGAR: secciones D.6 y D.7 — setup-vps.sh y deploy.sh]

---

## Consejos prácticos

**Antes de cada prompt**, asegúrate de que lo anterior funciona. No avances al Sprint 2 si el collector del Sprint 1 no está guardando datos correctamente.

**Si Claude Code genera algo que no funciona**, no pases al siguiente módulo. Itera en el mismo prompt: "El test falla porque X, arréglalo".

**El documento v1 lo necesitas** principalmente en los Sprints 2, 3 y 4 porque tiene la especificación detallada de features y modelos. El v2 lo necesitas para todo lo que es arquitectura, Docker, Next.js y Terraform.

**El Sprint 2 tiene un checkpoint crítico**: el notebook de análisis de edge. Si ese análisis muestra que Polymarket está perfectamente calibrado, los Sprints 3-5 cambian significativamente (quizás necesitéis features diferentes o un approach distinto). No lo saltéis.

¿Quieres que te prepare el primer prompt literal del Sprint 0 listo para copiar y pegar en Claude Code?