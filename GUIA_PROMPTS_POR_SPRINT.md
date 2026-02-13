# GUÍA DE PROMPTS POR SPRINT — Polymarket BTC Predictor

## Documentos de referencia

- **PLAN_PROYECTO_V1.md** → Especificación detallada de features, modelos, métricas, Kelly, decisión
- **PLAN_PROYECTO_V2.md** → Arquitectura completa: Next.js, Python, Docker, Terraform, estructura de directorios
- **VERSIONES_COMPATIBILIDAD.md** → Versiones exactas de todas las dependencias (OBLIGATORIO)

## Bloque de versiones (INCLUIR EN TODOS LOS PROMPTS)

Copiar y pegar este bloque al inicio de CADA prompt a Claude Code:

```
VERSIONES OBLIGATORIAS (ver VERSIONES_COMPATIBILIDAD.md para detalles):
- Next.js 16.1+, React 19.2, TypeScript 5.7+
- Tailwind CSS v4, shadcn/ui (última versión)
- Prisma 6.19+
- Recharts 2.15+ (NO v3)
- SWR 2.3+
- Python 3.11, FastAPI 0.115+, Pydantic 2.10+
- SQLAlchemy 2.0+, Alembic 1.14+, psycopg 3.2+
- PyMC 5.19+, LightGBM 4.6+, scikit-learn 1.6+, hmmlearn 0.3.3+
- NumPy >=1.26,<2.1, pandas 2.2+
- Docker: node:22-alpine, python:3.11-slim, timescale/timescaledb:latest-pg17, redis:7-alpine, traefik:v3
- Terraform: hcloud ~>1.45, cloudflare ~>4.0

Usa estas versiones en todos los archivos de configuración.
```

---

## SPRINT 0: Scaffolding

### Prompt único

```
VERSIONES OBLIGATORIAS (ver VERSIONES_COMPATIBILIDAD.md para detalles):
- Next.js 16.1+, React 19.2, TypeScript 5.7+
- Tailwind CSS v4, shadcn/ui (última versión)
- Prisma 6.19+
- Python 3.11, FastAPI 0.115+, Pydantic 2.10+
- SQLAlchemy 2.0+, Alembic 1.14+, psycopg 3.2+
- Docker: node:22-alpine, python:3.11-slim, timescale/timescaledb:latest-pg17, redis:7-alpine
Usa estas versiones en todos los archivos de configuración (package.json, pyproject.toml, Dockerfile).

Estamos construyendo un sistema de predicción para contratos horarios de Bitcoin en Polymarket. Es un monorepo con Next.js (frontend + BFF) y Python (FastAPI + ML pipeline), todo dockerizado.

Crea el scaffolding completo del proyecto.

[PEGAR: de PLAN_PROYECTO_V2.md → "Estructura del Monorepo" — el árbol completo de directorios desde polymarket-btc-predictor/ hasta tests/]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección C.1 "Desarrollo (docker-compose.yml)" — la especificación completa del docker-compose de desarrollo]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.1 "Stack y dependencias" — el package.json de Next.js]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.2 "Schema de base de datos (Prisma)" — el schema.prisma completo]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.2 "Database Models (SQLAlchemy)" — los modelos SQLAlchemy completos]

Criterio de done: `docker compose up` levanta Next.js en :3000, FastAPI en :8000/docs, PostgreSQL en :5432, Redis en :6379. Ambos servicios tienen endpoint /health que responde OK.
```

**VERIFICAR ANTES DE CONTINUAR**: `docker compose up` funciona y los healthchecks pasan.

---

## SPRINT 1: Data Pipeline + Dashboard básico

### Prompt 1 — Collector de Binance

```
Contexto: monorepo con Next.js + Python (FastAPI), dockerizado. El scaffolding ya está montado.

Implementa el data collector de Binance.

[PEGAR: de PLAN_PROYECTO_V2.md → la estructura de directorios solo de apps/ml/]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.1 — el bloque de src/data/collectors/binance.py]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 1.2 "Schemas de datos"]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 1.3 "Recolector Binance" completa]

Incluye tests en tests/test_collectors.py con datos mockeados.
```

### Prompt 2 — Storage + Worker de recolección

```
Contexto: ya tenemos el collector de Binance implementado y funcionando.

Implementa el storage layer (DB) y el worker de recolección automática.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.2 "Database Models (SQLAlchemy)" completa]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.3 "Workers" — solo el bloque de src/workers/collector.py]

El worker debe correr cada 5 minutos usando APScheduler. Debe hacer upsert por timestamp para evitar duplicados. Retry con tenacity ante errores de red.
```

### Prompt 3 — Backfill histórico

```
Contexto: collector y storage ya implementados.

Implementa scripts/backfill_history.py que descargue 90 días de datos históricos de Binance (par BTCUSDT, klines de 5min y 1h) y los guarde en PostgreSQL.

Notas:
- Binance devuelve máximo 1000 candles por request, hay que paginar.
- Rate limit de Binance: 1200 requests/min.
- Timestamps siempre en UTC.
- Mostrar progreso con barra o porcentaje.
- Hacer upsert para que sea idempotente (ejecutar dos veces no duplica datos).
```

### Prompt 4 — Collector de Polymarket

```
Contexto: ya recolectamos datos de Binance. Ahora necesitamos datos de Polymarket.

Implementa src/data/collectors/polymarket.py

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.1 — el bloque de src/data/collectors/polymarket.py]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 1.4 "Recolector Polymarket" completa]

Si la API de Polymarket es difícil de acceder o los contratos horarios de BTC no son fácilmente identificables, implementa un fallback que simule precios de Polymarket basándose en el precio real de BTC. Incluye tests.
```

### Prompt 5 — Dashboard básico Next.js

```
Contexto: el backend Python ya está recolectando datos de Binance cada 5 min.

Implementa el layout básico del dashboard en Next.js.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.3 "Dashboard Principal" — la descripción del layout completa]

Por ahora implementar solo:
- Layout con sidebar usando shadcn/ui (componentes Sidebar.tsx y Header.tsx)
- Dashboard principal (app/page.tsx) con:
  - Precio BTC actual (fetch a Binance public API desde el cliente)
  - Gráfico de precio últimas 24h con recharts (PriceChart.tsx)
  - Estado del sistema (SystemStatus.tsx que llama a /api/health)
- API route /api/health que agrega healthchecks de todos los servicios

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.4 — el bloque de /api/health/route.ts]

Usar SWR para data fetching con revalidación automática cada 30 segundos.
```

---

## SPRINT 2: Features + Análisis de Edge

### Prompt 1 — Price features

```
Contexto: monorepo Next.js + Python, dockerizado. Data pipeline de Binance ya funcionando y guardando OHLCV en PostgreSQL.

Implementa src/features/price_features.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 2.1 "Features de Price Action" COMPLETA con todos los comentarios]

Incluye tests en tests/test_features.py con datos sintéticos conocidos. Cada feature debe tener al menos un test que verifique el output con input conocido.
```

### Prompt 2 — Volume features

```
Contexto: price_features.py ya implementado y testeado.

Implementa src/features/volume_features.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 2.2 "Features de Volumen" COMPLETA]

Añade tests a tests/test_features.py.
```

### Prompt 3 — Temporal features + Pipeline completo

```
Contexto: price_features.py y volume_features.py ya implementados.

Implementa src/features/temporal_features.py y src/features/pipeline.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 2.3 "Features Temporales" COMPLETA]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 2.4 "Pipeline de Features" COMPLETA]

El pipeline debe:
- Leer datos de PostgreSQL (tablas raw_klines y raw_funding)
- Calcular todas las features de los tres grupos
- Escribir el resultado en la tabla features con los datos como JSONB
- El target se calcula retroactivamente (1 si close[t+1h] > close[t], 0 si no)

Incluye tests del pipeline end-to-end.
```

### Prompt 4 — Feature builder worker

```
Contexto: el pipeline de features está implementado y testeado.

Implementa src/workers/feature_builder.py

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.3 — el bloque de src/workers/feature_builder.py]

Debe ejecutarse cada 5 minutos (después del collector) y actualizar retroactivamente los targets cada hora.
```

### Prompt 5 — Análisis de edge (notebook)

```
Contexto: ya tenemos datos de Binance + Polymarket y features calculadas en PostgreSQL.

Crea el notebook notebooks/01_eda_polymarket.ipynb que analice si hay edge explotable en Polymarket.

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 4.3 "Análisis de Edge vs Polymarket" COMPLETA]

Este análisis es CRÍTICO. Si Polymarket está perfectamente calibrado, no hay edge y el proyecto necesita replantearse. El notebook debe concluir con una sección "Conclusiones" que diga claramente si hay sesgos explotables o no.

También crea notebooks/02_feature_analysis.ipynb que analice la correlación de cada feature con el target. Cualquier correlación >0.02-0.03 ya es interesante.
```

---

## SPRINT 3: Modelos + Evaluación

### Prompt 1 — Clase base + Modelo bayesiano

```
Contexto: data pipeline y features funcionando. Tenemos datos históricos en PostgreSQL.

Implementa src/models/base.py y src/models/bayesian_logistic.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 3.1 "Clase base" COMPLETA]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 3.2 "Modelo 1: Regresión Logística Bayesiana" COMPLETA]

Incluye tests que verifiquen:
- fit() no lanza errores con datos sintéticos
- predict_proba() devuelve valores entre 0 y 1
- predict_with_uncertainty() devuelve (media, std) con shapes correctos
```

### Prompt 2 — LightGBM calibrado

```
Contexto: clase base y modelo bayesiano ya implementados.

Implementa src/models/gradient_boost.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 3.4 "Modelo 3: LightGBM Calibrado" COMPLETA]

Debe implementar la interfaz BasePredictor. Calibración post-hoc con CalibratedClassifierCV. Incluye tests.
```

### Prompt 3 — Métricas + Walk-Forward

```
Contexto: dos modelos implementados (bayesian y lightgbm).

Implementa src/evaluation/metrics.py y src/evaluation/walk_forward.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 4.1 "Métricas" COMPLETA]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 4.2 "Walk-Forward Validation" COMPLETA]

IMPORTANTE: el feature pipeline se debe re-fit en cada fold para evitar data leakage. Incluye tests con datos sintéticos.
```

### Prompt 4 — API de predicción

```
Contexto: modelos y evaluación implementados.

Implementa las rutas de la API FastAPI para predicción y modelos.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.1 — src/api/main.py con lifespan]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.1 — src/api/routes/predict.py con response schema completo]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.1 — src/api/routes/models.py]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.1 — src/api/routes/metrics.py]

Los modelos se cargan en memoria al arrancar (lifespan). La inferencia debe tardar <200ms.
```

### Prompt 5 — Notebook de comparación + Dashboard de modelos

```
Contexto: modelos, métricas y API de predicción funcionando.

1. Crea notebooks/03_model_comparison.ipynb que:
   - Ejecute walk-forward validation con ambos modelos
   - Compare Brier scores, calibración y expected value vs Polymarket
   - Genere gráficos de calibración y P&L simulado
   - Concluya cuál modelo es mejor y si el ensemble aporta

2. Implementa en Next.js la página de modelos:

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.3 "Página de Modelos" completa]

Componentes: ModelPerformance.tsx (tabla comparativa) y CalibrationPlot.tsx (curva de calibración con recharts). Los datos vienen de la API Python vía /api/models/route.ts como proxy.
```

---

## SPRINT 4: Decision Layer + Paper Trading

### Prompt 1 — Kelly + Strategy

```
Contexto: modelos entrenados y API de predicción funcionando.

Implementa src/decision/kelly.py y src/decision/strategy.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 5.1 "Criterio de Kelly" COMPLETA]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 5.2 "Estrategia de Decisión" COMPLETA]

La estrategia lee la configuración de la tabla UserSettings de PostgreSQL. Incluye tests exhaustivos para kelly (verificar edge negativo → no apostar, cap de 5%, etc.) y para strategy (todas las condiciones de filtrado).
```

### Prompt 2 — HMM + Ensemble

```
Contexto: dos modelos base funcionando (bayesian + lightgbm), decision layer implementado.

Implementa src/models/hmm_regime.py y src/models/ensemble.py

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 3.3 "Modelo 2: HMM + Logística por Régimen" COMPLETA]

[PEGAR: de PLAN_PROYECTO_V1.md → Sección 3.5 "Ensemble" COMPLETA]

Ambos deben implementar la interfaz BasePredictor. El ensemble usa media ponderada con pesos actualizados por Brier score reciente. Incluye tests.
```

### Prompt 3 — Workers de predicción y paper trading

```
Contexto: modelos, decision layer y ensemble implementados.

Implementa src/workers/predictor.py y src/workers/paper_trader.py

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.3 — bloque de src/workers/predictor.py completo]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.3 — bloque de src/workers/paper_trader.py (incluido en la descripción del worker)]

El predictor se ejecuta a los minutos XX:50 de cada hora. Lee UserSettings de la DB para parámetros. Publica en Redis pub/sub para notificar al dashboard. Si should_bet=True y paper_trading=True, registra la apuesta en la tabla bets.

Implementa también src/workers/trainer.py para re-entrenamiento semanal.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.3 — bloque de src/workers/trainer.py completo]
```

### Prompt 4 — Dashboard completo Next.js

```
Contexto: el backend Python genera predicciones cada hora y registra paper trades.

Completa el dashboard de Next.js con todos los componentes restantes.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.3 "Dashboard Principal" — descripción completa del layout]

Componentes a implementar:
- PredictionCard.tsx: gauge circular con P(sube), confianza, countdown al cierre
- EdgeIndicator.tsx: model vs market price, edge, kelly fraction
- BetHistory.tsx: tabla de apuestas recientes con side, outcome, P&L
- PnLChart.tsx: gráfico de bankroll acumulado con recharts

API routes a implementar:

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.4 — bloques de /api/predictions/route.ts, /api/bets/route.ts, /api/metrics/route.ts]

Usar SWR con polling cada 30 segundos para predicciones y cada 5 minutos para métricas.
```

### Prompt 5 — Página de Settings

```
Contexto: dashboard principal completo.

Implementa la página de settings en Next.js.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.3 "Página de Settings" completa]

Formulario con validación Zod. Al guardar hace POST a /api/settings. Los workers de Python leen estos settings de la DB antes de cada decisión. Incluir modal de confirmación para desactivar paper trading.
```

---

## SPRINT 5: Infraestructura + Deploy

### Prompt 1 — Terraform

```
Contexto: aplicación completa funcionando en local con Docker Compose.

Implementa la infraestructura con Terraform para desplegar en Hetzner Cloud.

[PEGAR: de PLAN_PROYECTO_V2.md → Sección D completa: D.1 Provider, D.2 Variables, D.3 Main, D.4 DNS, D.5 Outputs]

Usar Hetzner Cloud con cx31 (4 vCPU, 8GB RAM). Crear VPS + volume de 50GB + firewall (solo puertos 22, 80, 443) + DNS en Cloudflare.
```

### Prompt 2 — Docker producción + Traefik

```
Contexto: terraform implementado, VPS provisionada.

Implementa los archivos de producción:

1. Dockerfiles de producción (multi-stage builds):

[PEGAR: de PLAN_PROYECTO_V2.md → Sección A.5 "Dockerfile Next.js" — ambos dockerfiles]

[PEGAR: de PLAN_PROYECTO_V2.md → Sección B.5 "Dockerfiles Python" — ambos dockerfiles]

2. Docker Compose de producción:

[PEGAR: de PLAN_PROYECTO_V2.md → Sección C.2 "Producción" COMPLETA]

Traefik debe gestionar TLS automáticamente con Let's Encrypt. Next.js es el único servicio expuesto al exterior. Python ML API solo es accesible internamente.
```

### Prompt 3 — Scripts de setup y deploy

```
Contexto: dockerfiles y docker-compose de producción listos.

Implementa los scripts de infraestructura:

1. infra/scripts/setup-vps.sh — setup inicial del servidor:

[PEGAR: de PLAN_PROYECTO_V2.md → Sección D.6 "Cloud-Init / Setup Script" COMPLETA]

2. infra/scripts/deploy.sh — deployment de actualizaciones:

[PEGAR: de PLAN_PROYECTO_V2.md → Sección D.7 "Deploy Script" COMPLETA]

El deploy debe ser ejecutable con un solo comando: ./infra/scripts/deploy.sh <server_ip>
Incluir rollback automático si el health check falla.
```

---

## NOTAS IMPORTANTES

### Regla de oro
NUNCA avances al siguiente prompt si el anterior no funciona. Itera con Claude Code hasta que cada pieza esté estable.

### Qué documento usar en cada sprint
- **Bloque de versiones**: SIEMPRE (copiar al inicio de cada prompt)
- **Sprint 0**: Solo PLAN_PROYECTO_V2.md + VERSIONES_COMPATIBILIDAD.md
- **Sprint 1**: PLAN_PROYECTO_V2.md (arquitectura, docker, workers) + PLAN_PROYECTO_V1.md (specs de collectors)
- **Sprint 2**: Principalmente PLAN_PROYECTO_V1.md (specs de features) + PLAN_PROYECTO_V2.md (workers, estructura)
- **Sprint 3**: PLAN_PROYECTO_V1.md (specs de modelos, métricas, walk-forward) + PLAN_PROYECTO_V2.md (API routes, dashboard)
- **Sprint 4**: PLAN_PROYECTO_V1.md (Kelly, strategy) + PLAN_PROYECTO_V2.md (workers, dashboard, settings)
- **Sprint 5**: Solo PLAN_PROYECTO_V2.md (secciones C y D) + VERSIONES_COMPATIBILIDAD.md (Docker, Terraform)

### Checkpoint crítico
Al final del Sprint 2, el notebook de análisis de edge determina si el proyecto tiene sentido económico. Si no hay edge explotable en Polymarket, hay que replantear antes de invertir en los Sprints 3-5.

### Si Claude Code genera errores
Copia el error y pásalo directamente: "Al ejecutar X obtengo este error: [error]. Arréglalo." No intentes diagnosticar tú — deja que Claude Code lo resuelva.