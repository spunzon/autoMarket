# PLAN DE PROYECTO: Polymarket BTC Hourly Predictor v2

## Contexto del proyecto

Sistema de predicción para apostar en contratos horarios de Bitcoin en Polymarket. Predice si BTC sube o baja en la próxima hora, compara con el precio de Polymarket y apuesta cuando hay valor esperado positivo.

**Principio clave**: No necesitamos predecir Bitcoin perfectamente. Necesitamos predecir MEJOR que el consenso del mercado reflejado en el precio de Polymarket.

**Arquitectura**: Monorepo con dos servicios principales:
- **Next.js (TypeScript)**: Frontend (dashboard) + Backend (API routes, BFF, auth, estado)
- **Python**: Pipeline de datos, features, entrenamiento, inferencia (servido como API)

**Infraestructura**: Docker Compose para local y producción. Terraform para provisionar VPS y configurar el entorno.

---

## Arquitectura General

```
┌─────────────────────────────────────────────────────────┐
│                        VPS (Ubuntu)                     │
│  ┌──────────────────────────────────────────────────┐   │
│  │              Docker Compose                      │   │
│  │                                                  │   │
│  │  ┌─────────────┐    ┌──────────────────────┐     │   │
│  │  │   Traefik    │    │     PostgreSQL       │     │   │
│  │  │  (reverse    │    │   + TimescaleDB      │     │   │
│  │  │   proxy +    │    │                      │     │   │
│  │  │   TLS)       │    └──────────┬───────────┘     │   │
│  │  └──────┬───────┘               │                 │   │
│  │         │                       │                 │   │
│  │         ▼                       │                 │   │
│  │  ┌─────────────┐    ┌──────────┴───────────┐     │   │
│  │  │   Next.js   │◄──►│   Python ML API      │     │   │
│  │  │  (frontend  │    │   (FastAPI)           │     │   │
│  │  │   + API     │    │   - Inference         │     │   │
│  │  │   routes)   │    │   - Model management  │     │   │
│  │  └─────────────┘    └──────────────────────┘     │   │
│  │                                                  │   │
│  │  ┌──────────────────────────────────────────┐    │   │
│  │  │        Python Workers (background)       │    │   │
│  │  │  - Data collector (cron cada 5 min)      │    │   │
│  │  │  - Feature pipeline                      │    │   │
│  │  │  - Model trainer (scheduled/on-demand)   │    │   │
│  │  │  - Paper trader                          │    │   │
│  │  └──────────────────────────────────────────┘    │   │
│  │                                                  │   │
│  │  ┌─────────────┐    ┌──────────────────────┐     │   │
│  │  │   Redis     │    │   Volumes            │     │   │
│  │  │  (cache +   │    │   - models/          │     │   │
│  │  │   pub/sub)  │    │   - data/parquet     │     │   │
│  │  └─────────────┘    └──────────────────────┘     │   │
│  └──────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
```

### Comunicación entre servicios

```
Next.js ──HTTP──► Python ML API (FastAPI)
  - GET  /api/v1/predict          → predicción actual
  - GET  /api/v1/models           → lista de modelos
  - POST /api/v1/models/retrain   → trigger reentrenamiento
  - GET  /api/v1/metrics          → métricas de rendimiento
  - GET  /api/v1/features/latest  → features actuales calculadas
  - GET  /api/v1/health           → healthcheck

Next.js ──SQL──► PostgreSQL
  - Tabla: bets (historial de apuestas)
  - Tabla: daily_metrics (métricas diarias)
  - Tabla: user_settings (configuración)
  - Tabla: alerts (alertas configuradas)

Python Workers ──SQL──► PostgreSQL  
  - Tabla: raw_klines (OHLCV datos)
  - Tabla: raw_funding (funding rates)
  - Tabla: raw_polymarket (precios polymarket)
  - Tabla: features (feature vectors calculados)
  - Tabla: predictions (historial predicciones)
  - Tabla: model_registry (modelos entrenados)

Redis:
  - Cache de predicción actual (TTL 5 min)
  - Pub/Sub para notificar a Next.js cuando hay nueva predicción
  - Rate limiting
```

---

## Estructura del Monorepo

```
polymarket-btc-predictor/
├── README.md
├── .env.example
├── .env.production.example
├── .gitignore
├── docker-compose.yml              # Desarrollo local
├── docker-compose.prod.yml         # Producción (override)
│
├── apps/
│   ├── web/                        # Next.js app
│   │   ├── Dockerfile
│   │   ├── Dockerfile.prod
│   │   ├── package.json
│   │   ├── tsconfig.json
│   │   ├── next.config.ts
│   │   ├── tailwind.config.ts
│   │   ├── .env.local.example
│   │   ├── src/
│   │   │   ├── app/                # App Router (Next.js 14+)
│   │   │   │   ├── layout.tsx
│   │   │   │   ├── page.tsx                    # Dashboard principal
│   │   │   │   ├── globals.css
│   │   │   │   ├── predictions/
│   │   │   │   │   └── page.tsx                # Historial de predicciones
│   │   │   │   ├── models/
│   │   │   │   │   └── page.tsx                # Estado de modelos
│   │   │   │   ├── settings/
│   │   │   │   │   └── page.tsx                # Configuración
│   │   │   │   └── api/                        # API Routes (BFF)
│   │   │   │       ├── predictions/
│   │   │   │       │   └── route.ts            # Proxy a Python ML API
│   │   │   │       ├── bets/
│   │   │   │       │   └── route.ts            # CRUD apuestas
│   │   │   │       ├── metrics/
│   │   │   │       │   └── route.ts            # Métricas dashboard
│   │   │   │       ├── models/
│   │   │   │       │   └── route.ts            # Gestión de modelos
│   │   │   │       └── health/
│   │   │   │           └── route.ts            # Healthcheck agregado
│   │   │   ├── components/
│   │   │   │   ├── ui/                         # Componentes base (shadcn/ui)
│   │   │   │   ├── dashboard/
│   │   │   │   │   ├── PredictionCard.tsx       # Predicción actual con gauge
│   │   │   │   │   ├── PriceChart.tsx           # Gráfico BTC en tiempo real
│   │   │   │   │   ├── EdgeIndicator.tsx        # Indicador de edge vs Polymarket
│   │   │   │   │   ├── BetHistory.tsx           # Tabla de apuestas recientes
│   │   │   │   │   ├── PnLChart.tsx             # Gráfico de P&L acumulado
│   │   │   │   │   ├── ModelPerformance.tsx     # Métricas por modelo
│   │   │   │   │   ├── CalibrationPlot.tsx      # Curva de calibración
│   │   │   │   │   └── SystemStatus.tsx         # Estado de los servicios
│   │   │   │   └── layout/
│   │   │   │       ├── Sidebar.tsx
│   │   │   │       └── Header.tsx
│   │   │   ├── lib/
│   │   │   │   ├── api.ts                      # Cliente HTTP a Python ML API
│   │   │   │   ├── db.ts                       # Cliente Prisma/Drizzle
│   │   │   │   └── utils.ts
│   │   │   └── types/
│   │   │       └── index.ts                    # Tipos compartidos
│   │   └── prisma/                             # O drizzle/
│   │       └── schema.prisma                   # Schema de tablas de Next.js
│   │
│   └── ml/                         # Python ML service
│       ├── Dockerfile
│       ├── Dockerfile.prod
│       ├── pyproject.toml
│       ├── alembic/                # Migraciones de DB
│       │   ├── alembic.ini
│       │   └── versions/
│       ├── src/
│       │   ├── __init__.py
│       │   ├── api/                # FastAPI app (inference API)
│       │   │   ├── __init__.py
│       │   │   ├── main.py         # App FastAPI + lifespan
│       │   │   ├── routes/
│       │   │   │   ├── __init__.py
│       │   │   │   ├── predict.py  # GET /predict
│       │   │   │   ├── models.py   # CRUD modelos
│       │   │   │   ├── metrics.py  # Métricas de rendimiento
│       │   │   │   ├── features.py # Features actuales
│       │   │   │   └── health.py   # Healthcheck
│       │   │   ├── deps.py         # Dependencias (DB session, etc)
│       │   │   └── schemas.py      # Pydantic schemas de request/response
│       │   ├── data/               # CAPA 1: Data Layer
│       │   │   ├── __init__.py
│       │   │   ├── collectors/
│       │   │   │   ├── __init__.py
│       │   │   │   ├── binance.py
│       │   │   │   ├── polymarket.py
│       │   │   │   └── macro.py
│       │   │   ├── db/
│       │   │   │   ├── __init__.py
│       │   │   │   ├── models.py   # SQLAlchemy models (tablas de datos)
│       │   │   │   ├── session.py  # Engine + session factory
│       │   │   │   └── queries.py  # Queries frecuentes
│       │   │   └── schemas.py      # Pydantic schemas de datos
│       │   ├── features/           # CAPA 2: Feature Layer
│       │   │   ├── __init__.py
│       │   │   ├── price_features.py
│       │   │   ├── volume_features.py
│       │   │   ├── temporal_features.py
│       │   │   └── pipeline.py
│       │   ├── models/             # CAPA 3: Model Layer
│       │   │   ├── __init__.py
│       │   │   ├── base.py
│       │   │   ├── bayesian_logistic.py
│       │   │   ├── hmm_regime.py
│       │   │   ├── gradient_boost.py
│       │   │   └── ensemble.py
│       │   ├── evaluation/
│       │   │   ├── __init__.py
│       │   │   ├── walk_forward.py
│       │   │   ├── metrics.py
│       │   │   └── polymarket_edge.py
│       │   ├── decision/           # CAPA 4: Decision Layer
│       │   │   ├── __init__.py
│       │   │   ├── kelly.py
│       │   │   └── strategy.py
│       │   └── workers/            # Background tasks
│       │       ├── __init__.py
│       │       ├── collector.py    # Recolección de datos (cada 5 min)
│       │       ├── feature_builder.py  # Cálculo de features (cada 5 min)
│       │       ├── predictor.py    # Genera predicción (cada hora)
│       │       ├── trainer.py      # Re-entrena modelos (semanal/on-demand)
│       │       └── paper_trader.py # Paper trading
│       ├── scripts/
│       │   ├── backfill_history.py
│       │   ├── train_models.py
│       │   └── evaluate.py
│       ├── notebooks/
│       │   ├── 01_eda_polymarket.ipynb
│       │   ├── 02_feature_analysis.ipynb
│       │   └── 03_model_comparison.ipynb
│       └── tests/
│           ├── test_features.py
│           ├── test_models.py
│           ├── test_decision.py
│           └── test_api.py
│
├── infra/                          # Infraestructura
│   ├── terraform/
│   │   ├── main.tf                 # Recurso principal: VPS
│   │   ├── variables.tf            # Variables configurables
│   │   ├── outputs.tf              # IPs, DNS, etc.
│   │   ├── providers.tf            # Provider (Hetzner/DigitalOcean/etc)
│   │   ├── dns.tf                  # Registros DNS (opcional)
│   │   ├── firewall.tf             # Reglas de firewall
│   │   └── terraform.tfvars.example
│   ├── scripts/
│   │   ├── setup-vps.sh            # Setup inicial del VPS (Docker, etc)
│   │   └── deploy.sh               # Script de deployment
│   └── monitoring/
│       ├── prometheus.yml           # Config Prometheus
│       └── grafana/
│           └── dashboards/
│               └── predictor.json   # Dashboard Grafana preconfigurado
│
└── docs/
    ├── ARCHITECTURE.md
    ├── DEPLOYMENT.md
    └── RUNBOOK.md
```

---

## SECCIÓN A: APLICACIÓN NEXT.JS (`apps/web/`)

### A.1 Stack y dependencias

```json
{
  "dependencies": {
    "next": "^15",
    "react": "^19",
    "typescript": "^5.5",
    "@prisma/client": "^6",
    "tailwindcss": "^4",
    "shadcn-ui": "latest",
    "recharts": "^2.12",
    "lucide-react": "latest",
    "date-fns": "^3",
    "swr": "^2",
    "zod": "^3.23",
    "redis": "^4"
  },
  "devDependencies": {
    "prisma": "^6"
  }
}
```

### A.2 Schema de base de datos (Prisma — tablas que gestiona Next.js)

```prisma
// prisma/schema.prisma
// Next.js posee estas tablas. Python las lee pero no escribe aquí.

model Bet {
  id            String   @id @default(cuid())
  createdAt     DateTime @default(now())
  timestamp     DateTime                    // Hora de la apuesta
  side          String                      // "YES" | "NO"
  modelProba    Float                       // Probabilidad del modelo
  marketPrice   Float                       // Precio Polymarket al apostar
  edge          Float                       // Diferencia model vs market
  betSize       Float                       // Fracción del bankroll
  betAmount     Float                       // Cantidad apostada en USD
  outcome       String?                     // "WIN" | "LOSS" | null (pendiente)
  pnl           Float?                      // Profit/loss en USD
  modelUsed     String                      // Nombre del modelo
  confidence    Float                       // 1 - uncertainty
  contractId    String?                     // ID contrato Polymarket
  isPaperTrade  Boolean  @default(true)     // Paper vs real
}

model DailyMetric {
  id            String   @id @default(cuid())
  date          DateTime @unique
  totalBets     Int
  wins          Int
  losses        Int
  totalPnl      Float
  bankroll      Float
  brierScore    Float
  avgEdge       Float
  hitRate       Float
  sharpeRatio   Float?
}

model UserSettings {
  id               String  @id @default("default")
  initialBankroll  Float   @default(1000)
  currentBankroll  Float   @default(1000)
  kellyMultiplier  Float   @default(0.25)
  minEdge          Float   @default(0.05)
  maxUncertainty   Float   @default(0.15)
  maxBetsPerDay    Int     @default(10)
  maxDailyLoss     Float   @default(0.10)    // 10% del bankroll
  isPaperTrading   Boolean @default(true)
  activeModel      String  @default("ensemble")
}

model SystemAlert {
  id        String   @id @default(cuid())
  createdAt DateTime @default(now())
  level     String                          // "info" | "warning" | "error"
  message   String
  source    String                          // "collector" | "model" | "trader"
  resolved  Boolean  @default(false)
}
```

### A.3 Páginas del Dashboard

#### Dashboard Principal (`app/page.tsx`)

```
/*
Layout del dashboard principal. Muestra en tiempo real:

FILA SUPERIOR (3 cards):
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│ PREDICCIÓN ACTUAL│ │   EDGE ACTUAL    │ │  P&L HOY         │
│                  │ │                  │ │                  │
│  Gauge circular  │ │ Model: 0.62      │ │  +$45.20         │
│  P(sube)= 0.62  │ │ Market: 0.55     │ │  (3W / 1L)       │
│                  │ │ Edge: +0.07 ✅   │ │                  │
│  Confianza: Alta │ │ Kelly: 2.3%      │ │  Bankroll: $1045 │
└──────────────────┘ └──────────────────┘ └──────────────────┘

FILA MEDIA:
┌─────────────────────────────────────┐ ┌─────────────────────┐
│        GRÁFICO BTC (recharts)       │ │  ÚLTIMAS APUESTAS   │
│                                     │ │                     │
│  Precio BTC últimas 24h             │ │  14:00 YES ✅ +$12  │
│  Con marcadores de apuestas         │ │  13:00 NO  ❌ -$8   │
│  (verde=win, rojo=loss)             │ │  12:00 --- skip     │
│                                     │ │  11:00 YES ✅ +$15  │
└─────────────────────────────────────┘ └─────────────────────┘

FILA INFERIOR:
┌─────────────────────────────────────┐ ┌─────────────────────┐
│     P&L ACUMULADO (recharts)        │ │  ESTADO DEL SISTEMA │
│                                     │ │                     │
│  Línea temporal de bankroll         │ │  Collector: ✅ 2m   │
│  Con drawdown shading               │ │  ML API: ✅ 120ms   │
│                                     │ │  DB: ✅              │
│                                     │ │  Last prediction: 5m│
└─────────────────────────────────────┘ └─────────────────────┘

DATOS:
- Predicción actual: fetch con SWR a /api/predictions (que llama a Python ML API)
  Polling cada 30 segundos. Mostrar countdown al próximo contrato horario.
- Edge: comparar model_proba con market_price de Polymarket
- P&L: query a DB tabla Bet, agregado por día
- BTC price: fetch a /api/predictions que incluye precio actual
- Apuestas: query a DB tabla Bet, últimas 10
- P&L acumulado: query a DB tabla DailyMetric
- Estado: fetch a /api/health que agrega healthchecks de todos los servicios

INTERACTIVIDAD:
- Click en predicción → detalle con features que la sustentan
- Click en apuesta → detalle con razonamiento del modelo
- Toggle paper/live en header (con confirmación modal)
*/
```

#### Página de Modelos (`app/models/page.tsx`)

```
/*
Muestra el rendimiento de cada modelo y permite gestión.

CONTENIDO:
- Tabla comparativa de modelos:
  | Modelo             | Brier Score | Accuracy | Avg Edge | Status    |
  | Bayesian Logistic  | 0.243       | 53.2%    | +0.034   | Active    |
  | HMM + Regime       | 0.238       | 54.1%    | +0.041   | Active    |
  | LightGBM           | 0.241       | 53.8%    | +0.037   | Active    |
  | Ensemble           | 0.235       | 54.5%    | +0.043   | Primary   |

- Curva de calibración por modelo (CalibrationPlot component)
- Botón "Retrain" que llama POST /api/models/retrain
  (dispara re-entrenamiento en background en el servicio Python)
- Último entrenamiento: hace 3 días
- Próximo entrenamiento programado: en 4 días

DATOS: fetch a Python ML API /api/v1/models y /api/v1/metrics
*/
```

#### Página de Settings (`app/settings/page.tsx`)

```
/*
Formulario para configurar parámetros de la estrategia.
Lee/escribe de la tabla UserSettings via API routes de Next.js.

Campos:
- Bankroll inicial y actual (readonly el actual)
- Kelly multiplier: slider 0.1 - 0.5 (default 0.25)
- Minimum edge: slider 0.02 - 0.10 (default 0.05)
- Max uncertainty: slider 0.05 - 0.25 (default 0.15)
- Max bets per day: input numérico 1-20 (default 10)
- Max daily loss: slider 5% - 25% (default 10%)
- Paper trading: toggle on/off (con modal de confirmación para desactivar)
- Active model: dropdown (bayesian, hmm, lightgbm, ensemble)

Al guardar, se hace POST a /api/settings.
Los workers de Python leen estos settings de la DB antes de cada decisión.
*/
```

### A.4 API Routes (Next.js como BFF)

```typescript
// src/app/api/predictions/route.ts
/*
GET /api/predictions
- Llama a Python ML API: GET http://ml-api:8000/api/v1/predict
- Añade info de la apuesta actual desde DB (si la hay)
- Cachea en Redis con TTL 30 segundos
- Response:
  {
    prediction: {
      probability: 0.62,        // P(BTC sube)
      uncertainty: 0.08,
      regime: "trending_up",
      model: "ensemble",
      features: { ... },        // Top features que contribuyen
      timestamp: "2024-...",
    },
    market: {
      polymarket_price: 0.55,
      spread: 0.02,
      liquidity: 15000,
    },
    decision: {
      should_bet: true,
      side: "YES",
      edge: 0.07,
      kelly_fraction: 0.023,
      bet_amount: 23.50,
    },
    btc: {
      price: 67432.50,
      change_1h: -0.3,
      change_24h: 2.1,
    }
  }
*/

// src/app/api/bets/route.ts
/*
GET /api/bets?limit=50&offset=0&isPaperTrade=true
- Query a tabla Bet con filtros y paginación
- Incluir métricas agregadas en la response

POST /api/bets
- Crear nueva apuesta (llamado por el worker de Python vía Next.js API)
- Validar con Zod schema
- Actualizar bankroll en UserSettings

PATCH /api/bets/:id
- Actualizar outcome de apuesta cuando se resuelve el contrato
- Calcular P&L y actualizar bankroll
*/

// src/app/api/metrics/route.ts
/*
GET /api/metrics?period=7d|30d|90d|all
- Agrega datos de tablas Bet y DailyMetric
- Response:
  {
    summary: {
      total_bets, wins, losses, hit_rate,
      total_pnl, avg_pnl_per_bet, max_drawdown,
      sharpe_ratio, brier_score, avg_edge
    },
    daily: [ { date, bets, pnl, bankroll, brier_score } ],
    by_model: [ { model, bets, hit_rate, pnl } ],
    by_hour: [ { hour, bets, hit_rate } ],
    by_regime: [ { regime, bets, hit_rate } ],
  }
*/

// src/app/api/health/route.ts
/*
GET /api/health
- Llama a Python ML API /api/v1/health
- Ping a PostgreSQL
- Ping a Redis
- Check último dato recolectado (si hace >10 min, warning)
- Check última predicción (si hace >65 min, error)
- Response:
  {
    status: "healthy" | "degraded" | "unhealthy",
    services: {
      ml_api: { status, latency_ms, last_prediction },
      database: { status, latency_ms },
      redis: { status },
      collector: { status, last_collection, lag_minutes },
    }
  }
*/
```

### A.5 Dockerfile Next.js

```dockerfile
# apps/web/Dockerfile (desarrollo)
# Node 22 alpine
# Working dir /app
# COPY package.json, npm install
# COPY src/, tsconfig, next.config, tailwind.config, prisma/
# CMD ["npm", "run", "dev"]
# EXPOSE 3000

# apps/web/Dockerfile.prod (producción)
# Multi-stage build:
# Stage 1 (deps): instalar dependencias
# Stage 2 (builder): next build (standalone output)
# Stage 3 (runner): node:22-alpine, copiar .next/standalone
# CMD ["node", "server.js"]
# EXPOSE 3000
#
# NOTA: Usar output: 'standalone' en next.config.ts para imagen mínima.
# La imagen final debe pesar <200MB.
```

---

## SECCIÓN B: SERVICIO PYTHON ML (`apps/ml/`)

### B.1 FastAPI — API de Inferencia (`src/api/`)

```python
# src/api/main.py
"""
App FastAPI con lifespan para cargar modelos al arrancar.

LIFESPAN:
- Al arrancar: cargar modelos desde disco/DB al memory
- Al parar: guardar estado si necesario

MIDDLEWARE:
- CORS (solo desde el servicio Next.js en producción)
- Request logging con structlog
- Error handling global

NOTAS:
- Esta API debe ser RÁPIDA. La inferencia debe tardar <200ms.
- Los modelos se cargan en memoria al arrancar, no en cada request.
- Si un modelo falla, devolver predicción del fallback (0.5 con alta incertidumbre).
"""
```

```python
# src/api/routes/predict.py
"""
GET /api/v1/predict

Flujo:
1. Obtener features más recientes de la DB (o calcularlas on-the-fly)
2. Pasar features por cada modelo activo
3. Combinar predicciones (ensemble)
4. Obtener precio actual de Polymarket
5. Calcular edge y decisión (kelly)
6. Cachear resultado en Redis
7. Devolver response

Response schema:
{
    "timestamp": "2024-01-15T14:00:00Z",
    "prediction": {
        "probability": 0.62,
        "uncertainty": 0.08,
        "model_predictions": {
            "bayesian_logistic": {"proba": 0.60, "uncertainty": 0.10},
            "hmm_regime": {"proba": 0.64, "uncertainty": 0.07, "regime": "trending_up"},
            "lightgbm": {"proba": 0.61, "uncertainty": 0.05},
        },
        "ensemble_weights": {"bayesian": 0.35, "hmm": 0.35, "lgbm": 0.30},
    },
    "features": {
        "top_contributors": [
            {"name": "funding_rate_zscore", "value": 1.8, "direction": "bearish"},
            {"name": "volume_ratio_1h", "value": 2.3, "direction": "bullish"},
            {"name": "return_4h", "value": 0.015, "direction": "bullish"},
        ]
    },
    "market": {
        "btc_price": 67432.50,
        "polymarket_price": 0.55,
        "polymarket_spread": 0.02,
    },
    "decision": {
        "should_bet": true,
        "side": "YES",
        "edge": 0.07,
        "kelly_fraction": 0.023,
        "reasoning": "Edge 7% > min 5%, uncertainty 0.08 < max 0.15"
    }
}
"""
```

```python
# src/api/routes/models.py
"""
GET /api/v1/models
- Lista modelos disponibles con métricas recientes

GET /api/v1/models/{model_name}
- Detalle de un modelo: parámetros, métricas, última fecha de entrenamiento

POST /api/v1/models/retrain
- Body: { "model_name": "all" | "bayesian_logistic" | ... }
- Dispara re-entrenamiento en background (usando un task queue simple
  o threading, para el MVP no necesitamos Celery)
- Response: { "task_id": "...", "status": "queued" }

GET /api/v1/models/retrain/{task_id}
- Estado del re-entrenamiento: queued | running | completed | failed
"""
```

```python
# src/api/routes/metrics.py
"""
GET /api/v1/metrics?model=ensemble&period=30d

Response: métricas calculadas desde la tabla predictions.
{
    "brier_score": 0.235,
    "log_loss": 0.681,
    "accuracy": 0.545,
    "total_predictions": 720,
    "calibration": {
        "bins": [0.1, 0.2, ..., 0.9],
        "predicted": [0.08, 0.18, ...],
        "actual": [0.10, 0.22, ...]
    },
    "by_regime": { ... },
    "by_hour": { ... },
    "cumulative_edge": 0.043,
}
"""
```

### B.2 Database Models (SQLAlchemy — tablas que gestiona Python)

```python
# src/data/db/models.py
"""
SQLAlchemy models para las tablas de datos que Python posee.
Usar TimescaleDB hypertables para las tablas de series temporales.

TABLAS:

raw_klines:
  - timestamp: DateTime (PK, hypertable)
  - symbol: String (default 'BTCUSDT')
  - open, high, low, close: Float
  - volume, quote_volume: Float
  - taker_buy_volume, taker_sell_volume: Float
  - num_trades: Integer
  - INDEX: (symbol, timestamp)

raw_funding:
  - timestamp: DateTime (PK)
  - symbol: String
  - funding_rate: Float
  - mark_price: Float
  - index_price: Float

raw_polymarket:
  - timestamp: DateTime (PK)
  - contract_id: String
  - yes_price: Float
  - no_price: Float
  - volume: Float
  - spread: Float
  - liquidity: Float

features:
  - timestamp: DateTime (PK, hypertable)
  - feature_data: JSONB   # Todas las features como JSON
  - target: Integer (nullable, null = aún no resuelta)
  
  NOTA: Usar JSONB para flexibilidad. Cuando añadimos features nuevas
  no necesitamos migración. El overhead de JSON es aceptable porque
  leemos en batches para entrenar, no en tiempo real.

predictions:
  - id: UUID (PK)
  - timestamp: DateTime
  - model_name: String
  - probability: Float
  - uncertainty: Float
  - regime: String (nullable)
  - polymarket_price: Float
  - edge: Float
  - actual_outcome: Integer (nullable)
  - features_snapshot: JSONB  # Features usadas para esta predicción
  - INDEX: (model_name, timestamp)

model_registry:
  - id: UUID (PK)
  - model_name: String
  - version: Integer
  - trained_at: DateTime
  - training_samples: Integer
  - train_brier_score: Float
  - val_brier_score: Float
  - artifact_path: String     # Ruta al modelo serializado
  - config: JSONB             # Hiperparámetros
  - is_active: Boolean
  - UNIQUE: (model_name, version)

NOTAS:
- Crear hypertables para raw_klines y features:
  SELECT create_hypertable('raw_klines', 'timestamp');
- Compression policy para datos >30 días:
  ALTER TABLE raw_klines SET (timescaledb.compress);
  SELECT add_compression_policy('raw_klines', INTERVAL '30 days');
- Retention policy opcional para datos >1 año (si la VPS tiene poco disco)
"""
```

### B.3 Workers (Background Tasks)

```python
# src/workers/collector.py
"""
Worker que recolecta datos cada 5 minutos.
Ejecutar como proceso separado con un scheduler simple (APScheduler o cron interno).

FLUJO (cada 5 minutos):
1. Fetch klines de Binance (últimos 5 min)
2. Fetch funding rate actual
3. Fetch precios actuales de Polymarket
4. Insertar en PostgreSQL (upsert por timestamp)
5. Log resultado

ERROR HANDLING:
- Si Binance falla: retry 3 veces con backoff exponencial
- Si sigue fallando: log error, enviar alerta a tabla SystemAlert
- Si Polymarket falla: log warning, continuar sin dato de Polymarket
  (el modelo puede funcionar sin él, solo no puede calcular edge)
- NUNCA parar el collector por un error puntual

SCHEDULING:
- Usar APScheduler con IntervalTrigger(minutes=5)
- O alternativamente, un simple while True con time.sleep(300)
  dentro de un try/except global
"""
```

```python
# src/workers/feature_builder.py
"""
Calcula features cada 5 minutos (después del collector).

FLUJO:
1. Leer últimas 24h de raw_klines + raw_funding de la DB
2. Calcular todas las features con el pipeline
3. Insertar/actualizar fila en tabla features
4. El target se calcula RETROACTIVAMENTE:
   - Cada hora, actualizar el target de la fila de hace 1 hora
     (ahora sabemos si subió o bajó)

NOTAS:
- El pipeline de features debe estar en memoria (no re-cargar cada vez)
- Si hay gap en los datos (collector falló), interpolar o marcar como NaN
- Loggear tiempo de ejecución (debe ser <10 segundos)
"""
```

```python
# src/workers/predictor.py
"""
Genera predicción cada hora (o minutos antes del cierre del contrato).

FLUJO:
1. Obtener features más recientes
2. Cargar modelos activos desde model_registry
3. Generar predicción con cada modelo
4. Combinar con ensemble
5. Obtener precio de Polymarket
6. Calcular edge y decisión de Kelly
7. Insertar en tabla predictions
8. Publicar en Redis pub/sub para que Next.js actualice el dashboard
9. Si should_bet=True y paper_trading=True:
   Registrar apuesta en tabla bets (via HTTP a Next.js API, o directo a DB)

TIMING:
- Ejecutar a los minutos XX:50 de cada hora (10 min antes del cierre)
  para tener datos lo más frescos posible
- El contrato horario de Polymarket típicamente cierra en la hora exacta

NOTAS:
- Leer UserSettings de la DB para parámetros de la estrategia
- Si no hay modelo activo, no predecir (solo log warning)
- Si la incertidumbre es muy alta, no apostar aunque haya edge
"""
```

```python
# src/workers/trainer.py
"""
Re-entrena modelos periódicamente.

SCHEDULING:
- Automático: cada semana (domingo noche, cuando hay menos actividad)
- Manual: trigger via POST /api/v1/models/retrain

FLUJO:
1. Leer features + targets de las últimas N semanas de la DB
2. Walk-forward validation para evaluar
3. Entrenar modelo final en todos los datos disponibles
4. Comparar métricas con modelo actual activo
5. Si el nuevo modelo es mejor: 
   - Serializar y guardar en disco (volume Docker)
   - Registrar en model_registry con version+1
   - Marcar como is_active=True, desactivar versión anterior
   - Recargar modelo en la API (endpoint interno o signal)
6. Si el nuevo modelo es peor:
   - Solo registrar en model_registry como is_active=False
   - Log el resultado
   - Mantener modelo actual

NOTAS:
- El entrenamiento de PyMC puede tardar 10-30 minutos en una VPS.
  Ejecutar en un thread separado para no bloquear la API.
- LightGBM entrena en segundos.
- Guardar SIEMPRE los artefactos de entrenamiento para reproducibilidad:
  datos usados, hiperparámetros, métricas, modelo serializado.
"""
```

### B.4 Data Layer, Features, Models, Evaluation, Decision

La especificación detallada de estas capas es IDÉNTICA a lo definido en el plan v1 (ver documento anterior). Las diferencias son:

1. **Storage**: En vez de Parquet files, los datos van a PostgreSQL/TimescaleDB. Mantener la opción de exportar a Parquet para notebooks.

2. **Features**: El pipeline es el mismo. La diferencia es que lee de la DB y escribe features en la DB (tabla `features` con JSONB).

3. **Models**: Misma implementación (PyMC, HMM, LightGBM, Ensemble). Los artefactos se serializan en un Docker volume montado en `/app/models/`.

4. **Evaluation**: Walk-forward validation se ejecuta como parte del trainer. Los resultados se escriben en la DB.

5. **Decision**: Kelly + Strategy. Lee configuración de la tabla UserSettings de PostgreSQL.

**REFERENCIA**: Para la especificación completa de cada feature, modelo, métrica y regla de decisión, consultar el documento `polymarket-btc-predictor-plan.md` (v1).

### B.5 Dockerfiles Python

```dockerfile
# apps/ml/Dockerfile (desarrollo)
# python:3.11-slim
# Instalar dependencias del sistema: gcc, libpq-dev (para psycopg2)
# Working dir /app
# COPY pyproject.toml, pip install -e ".[dev]"
# COPY src/ scripts/ notebooks/
# Volumen montado para hot-reload
# CMD: uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
# EXPOSE 8000

# apps/ml/Dockerfile.prod (producción)
# Multi-stage build:
# Stage 1 (builder): python:3.11-slim, instalar deps, compilar
# Stage 2 (runner): python:3.11-slim, copiar solo lo necesario
# No incluir notebooks ni tests en producción
# CMD: gunicorn src.api.main:app -w 2 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
# EXPOSE 8000
#
# NOTA: PyMC/NumPyro y sus dependencias (pytensor/jax) son pesados.
# La imagen será ~1.5-2GB. Aceptable para VPS, no para serverless.
```

---

## SECCIÓN C: DOCKER COMPOSE

### C.1 Desarrollo (`docker-compose.yml`)

```yaml
# docker-compose.yml
#
# Servicios para desarrollo local:
#
# services:
#
#   web:
#     build: ./apps/web
#     ports: ["3000:3000"]
#     volumes:
#       - ./apps/web/src:/app/src        # Hot reload
#     environment:
#       - DATABASE_URL=postgresql://user:pass@db:5432/predictor
#       - REDIS_URL=redis://redis:6379
#       - ML_API_URL=http://ml-api:8000
#       - NODE_ENV=development
#     depends_on: [db, redis, ml-api]
#
#   ml-api:
#     build: ./apps/ml
#     ports: ["8000:8000"]
#     volumes:
#       - ./apps/ml/src:/app/src         # Hot reload
#       - ml-models:/app/models          # Modelos persistentes
#     environment:
#       - DATABASE_URL=postgresql://user:pass@db:5432/predictor
#       - REDIS_URL=redis://redis:6379
#       - BINANCE_API_KEY=${BINANCE_API_KEY}
#       - MODEL_DIR=/app/models
#     depends_on: [db, redis]
#
#   ml-worker:
#     build: ./apps/ml
#     command: python -m src.workers.collector  # O un entry point que lance todos los workers
#     volumes:
#       - ./apps/ml/src:/app/src
#       - ml-models:/app/models
#     environment:
#       # Mismas vars que ml-api
#     depends_on: [db, redis, ml-api]
#
#   db:
#     image: timescale/timescaledb:latest-pg16
#     ports: ["5432:5432"]
#     environment:
#       - POSTGRES_USER=user
#       - POSTGRES_PASSWORD=pass
#       - POSTGRES_DB=predictor
#     volumes:
#       - pgdata:/var/lib/postgresql/data
#       - ./infra/scripts/init-db.sql:/docker-entrypoint-initdb.d/init.sql
#
#   redis:
#     image: redis:7-alpine
#     ports: ["6379:6379"]
#     volumes:
#       - redisdata:/data
#
#   # Opcional para desarrollo: pgAdmin
#   pgadmin:
#     image: dpage/pgadmin4
#     ports: ["5050:80"]
#     environment:
#       - PGADMIN_DEFAULT_EMAIL=admin@local.dev
#       - PGADMIN_DEFAULT_PASSWORD=admin
#
# volumes:
#   pgdata:
#   redisdata:
#   ml-models:
#
# NOTAS:
# - En desarrollo, web y ml-api tienen volumes para hot reload.
# - ml-worker corre los background tasks (collector, feature_builder, predictor).
#   Para simplicidad, un solo proceso que lanza todos los workers con APScheduler.
# - En desarrollo, se puede acceder a pgAdmin en localhost:5050.
```

### C.2 Producción (`docker-compose.prod.yml`)

```yaml
# docker-compose.prod.yml
#
# Override para producción. Ejecutar con:
# docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
#
# Cambios respecto a desarrollo:
#
# services:
#
#   traefik:
#     image: traefik:v3
#     command:
#       - "--providers.docker=true"
#       - "--providers.docker.exposedbydefault=false"
#       - "--entrypoints.web.address=:80"
#       - "--entrypoints.websecure.address=:443"
#       - "--certificatesresolvers.letsencrypt.acme.email=${ACME_EMAIL}"
#       - "--certificatesresolvers.letsencrypt.acme.storage=/certs/acme.json"
#       - "--certificatesresolvers.letsencrypt.acme.httpchallenge.entrypoint=web"
#       # Redirect HTTP → HTTPS
#       - "--entrypoints.web.http.redirections.entrypoint.to=websecure"
#     ports:
#       - "80:80"
#       - "443:443"
#     volumes:
#       - /var/run/docker.sock:/var/run/docker.sock:ro
#       - traefik-certs:/certs
#
#   web:
#     build:
#       context: ./apps/web
#       dockerfile: Dockerfile.prod
#     # NO ports exposed directamente (Traefik hace el routing)
#     labels:
#       - "traefik.enable=true"
#       - "traefik.http.routers.web.rule=Host(`${DOMAIN}`)"
#       - "traefik.http.routers.web.tls.certresolver=letsencrypt"
#       - "traefik.http.services.web.loadbalancer.server.port=3000"
#     # NO volumes (código baked en la imagen)
#     environment:
#       - NODE_ENV=production
#     deploy:
#       resources:
#         limits:
#           memory: 512M
#     restart: always
#
#   ml-api:
#     build:
#       context: ./apps/ml
#       dockerfile: Dockerfile.prod
#     # NO ports exposed (solo accesible internamente)
#     # NO volumes de código
#     deploy:
#       resources:
#         limits:
#           memory: 2G         # PyMC necesita memoria
#     restart: always
#
#   ml-worker:
#     build:
#       context: ./apps/ml
#       dockerfile: Dockerfile.prod
#     command: python -m src.workers.main
#     deploy:
#       resources:
#         limits:
#           memory: 2G
#     restart: always
#
#   db:
#     # Sin ports exposed al exterior en producción
#     ports: []
#     deploy:
#       resources:
#         limits:
#           memory: 1G
#     restart: always
#
#   redis:
#     ports: []
#     deploy:
#       resources:
#         limits:
#           memory: 256M
#     restart: always
#
#   # Monitoring (opcional pero recomendado)
#   prometheus:
#     image: prom/prometheus
#     volumes:
#       - ./infra/monitoring/prometheus.yml:/etc/prometheus/prometheus.yml
#       - prometheus-data:/prometheus
#     restart: always
#
#   grafana:
#     image: grafana/grafana
#     volumes:
#       - grafana-data:/var/lib/grafana
#       - ./infra/monitoring/grafana/dashboards:/etc/grafana/provisioning/dashboards
#     labels:
#       - "traefik.enable=true"
#       - "traefik.http.routers.grafana.rule=Host(`grafana.${DOMAIN}`)"
#       - "traefik.http.routers.grafana.tls.certresolver=letsencrypt"
#     restart: always
#
# volumes:
#   traefik-certs:
#   prometheus-data:
#   grafana-data:
#
# NOTAS:
# - Traefik gestiona TLS automáticamente con Let's Encrypt.
# - En producción NO hay hot reload ni volumes de código.
# - ml-api no está expuesto al exterior, solo accesible por web internamente.
# - Memoria total estimada: ~4-5GB. La VPS debería tener al menos 8GB RAM.
# - Añadir pgadmin NO en producción.
```

---

## SECCIÓN D: INFRAESTRUCTURA (TERRAFORM)

### D.1 Provider (`infra/terraform/providers.tf`)

```hcl
# Usar Hetzner Cloud (buena relación precio/rendimiento para VPS en Europa).
# Alternativas: DigitalOcean, Vultr, OVH.
#
# terraform {
#   required_providers {
#     hcloud = {
#       source  = "hetznercloud/hcloud"
#       version = "~> 1.45"
#     }
#     cloudflare = {
#       source  = "cloudflare/cloudflare"
#       version = "~> 4.0"
#     }
#   }
#   # Backend remoto para state (recomendado)
#   # Si no hay S3 disponible, usar local con .gitignore
#   backend "local" {
#     path = "terraform.tfstate"
#   }
# }
#
# provider "hcloud" {
#   token = var.hcloud_token
# }
#
# provider "cloudflare" {
#   api_token = var.cloudflare_api_token
# }
```

### D.2 Variables (`infra/terraform/variables.tf`)

```hcl
# variable "hcloud_token" {
#   description = "Hetzner Cloud API token"
#   type        = string
#   sensitive   = true
# }
#
# variable "cloudflare_api_token" {
#   description = "Cloudflare API token for DNS"
#   type        = string
#   sensitive   = true
# }
#
# variable "domain" {
#   description = "Domain name for the application"
#   type        = string
#   default     = "btcpredictor.example.com"
# }
#
# variable "server_type" {
#   description = "Hetzner server type"
#   type        = string
#   default     = "cx31"    # 4 vCPU, 8GB RAM, 80GB SSD — ~€8.50/mes
#   # Alternativas:
#   # cx21: 2 vCPU, 4GB RAM — puede ser justo para PyMC
#   # cx31: 4 vCPU, 8GB RAM — recomendado
#   # cx41: 8 vCPU, 16GB RAM — si entrenamos mucho
# }
#
# variable "location" {
#   description = "Hetzner datacenter location"
#   type        = string
#   default     = "nbg1"    # Nuremberg (cercano a España, buena latencia)
#   # Alternativas: fsn1 (Falkenstein), hel1 (Helsinki)
# }
#
# variable "ssh_public_key_path" {
#   description = "Path to SSH public key"
#   type        = string
#   default     = "~/.ssh/id_rsa.pub"
# }
#
# variable "acme_email" {
#   description = "Email for Let's Encrypt certificates"
#   type        = string
# }
```

### D.3 Main (`infra/terraform/main.tf`)

```hcl
# RECURSOS A CREAR:
#
# 1. SSH Key
# resource "hcloud_ssh_key" "default" {
#   name       = "btcpredictor-key"
#   public_key = file(var.ssh_public_key_path)
# }
#
# 2. Server (VPS)
# resource "hcloud_server" "predictor" {
#   name        = "btcpredictor"
#   image       = "ubuntu-24.04"
#   server_type = var.server_type
#   location    = var.location
#   ssh_keys    = [hcloud_ssh_key.default.id]
#
#   # Cloud-init para setup inicial
#   user_data = templatefile("${path.module}/cloud-init.yml", {
#     domain     = var.domain
#     acme_email = var.acme_email
#   })
#
#   labels = {
#     project = "btcpredictor"
#     env     = "production"
#   }
# }
#
# 3. Volume para datos persistentes (PostgreSQL, modelos)
# resource "hcloud_volume" "data" {
#   name     = "btcpredictor-data"
#   size     = 50    # 50 GB, ampliable después
#   location = var.location
#   format   = "ext4"
# }
#
# resource "hcloud_volume_attachment" "data" {
#   volume_id = hcloud_volume.data.id
#   server_id = hcloud_server.predictor.id
#   automount = true
# }
#
# 4. Firewall
# resource "hcloud_firewall" "predictor" {
#   name = "btcpredictor-fw"
#   
#   rule {
#     direction = "in"
#     protocol  = "tcp"
#     port      = "22"
#     source_ips = ["0.0.0.0/0"]    # SSH (restringir a tu IP en producción)
#   }
#   rule {
#     direction = "in"
#     protocol  = "tcp"
#     port      = "80"
#     source_ips = ["0.0.0.0/0"]    # HTTP (redirect a HTTPS)
#   }
#   rule {
#     direction = "in"
#     protocol  = "tcp"
#     port      = "443"
#     source_ips = ["0.0.0.0/0"]    # HTTPS
#   }
#   rule {
#     direction = "out"
#     protocol  = "tcp"
#     port      = "any"
#     destination_ips = ["0.0.0.0/0"]   # Outbound (APIs de Binance, Polymarket)
#   }
# }
#
# resource "hcloud_firewall_attachment" "predictor" {
#   firewall_id = hcloud_firewall.predictor.id
#   server_ids  = [hcloud_server.predictor.id]
# }
```

### D.4 DNS (`infra/terraform/dns.tf`)

```hcl
# Configurar DNS en Cloudflare apuntando al servidor.
#
# resource "cloudflare_record" "main" {
#   zone_id = var.cloudflare_zone_id
#   name    = var.domain
#   content = hcloud_server.predictor.ipv4_address
#   type    = "A"
#   ttl     = 300
#   proxied = false    # false para que Traefik gestione TLS directamente
# }
#
# resource "cloudflare_record" "grafana" {
#   zone_id = var.cloudflare_zone_id
#   name    = "grafana.${var.domain}"
#   content = hcloud_server.predictor.ipv4_address
#   type    = "A"
#   ttl     = 300
#   proxied = false
# }
```

### D.5 Outputs (`infra/terraform/outputs.tf`)

```hcl
# output "server_ip" {
#   value = hcloud_server.predictor.ipv4_address
# }
# output "server_status" {
#   value = hcloud_server.predictor.status
# }
# output "dashboard_url" {
#   value = "https://${var.domain}"
# }
# output "grafana_url" {
#   value = "https://grafana.${var.domain}"
# }
# output "ssh_command" {
#   value = "ssh root@${hcloud_server.predictor.ipv4_address}"
# }
```

### D.6 Cloud-Init / Setup Script (`infra/scripts/setup-vps.sh`)

```bash
#!/bin/bash
# Script ejecutado por cloud-init al crear la VPS.
# También puede ejecutarse manualmente para re-configurar.
#
# TAREAS:
# 1. Actualizar sistema
#    apt update && apt upgrade -y
#
# 2. Instalar Docker + Docker Compose
#    curl -fsSL https://get.docker.com | sh
#    apt install -y docker-compose-plugin
#
# 3. Crear usuario no-root para la aplicación
#    useradd -m -s /bin/bash -G docker deployer
#
# 4. Configurar swap (importante si la VPS tiene 8GB RAM)
#    fallocate -l 4G /swapfile
#    chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
#    echo '/swapfile none swap sw 0 0' >> /etc/fstab
#
# 5. Montar el volume de datos en /mnt/data
#    mkdir -p /mnt/data
#    # El volume de Hetzner se monta automáticamente con automount
#
# 6. Configurar unattended-upgrades (security patches)
#    apt install -y unattended-upgrades
#    dpkg-reconfigure -plow unattended-upgrades
#
# 7. Configurar fail2ban
#    apt install -y fail2ban
#    systemctl enable fail2ban
#
# 8. Configurar firewall UFW como backup
#    ufw allow 22/tcp
#    ufw allow 80/tcp
#    ufw allow 443/tcp
#    ufw --force enable
#
# 9. Clonar el repo y configurar
#    su - deployer
#    git clone <repo-url> /home/deployer/app
#    cd /home/deployer/app
#    cp .env.production.example .env
#    # Editar .env con valores reales
#
# 10. Arrancar servicios
#     docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

### D.7 Deploy Script (`infra/scripts/deploy.sh`)

```bash
#!/bin/bash
# Script de deployment para actualizaciones.
# Ejecutar desde la máquina local o desde CI/CD.
#
# USO: ./deploy.sh [server_ip]
#
# FLUJO:
# 1. SSH al servidor
# 2. cd /home/deployer/app
# 3. git pull origin main
# 4. docker compose -f docker-compose.yml -f docker-compose.prod.yml build
# 5. docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
# 6. docker compose exec web npx prisma migrate deploy  # Migraciones Next.js
# 7. docker compose exec ml-api alembic upgrade head     # Migraciones Python
# 8. docker system prune -f                               # Limpiar imágenes antiguas
# 9. Verificar health:
#    curl -f https://${DOMAIN}/api/health || echo "HEALTH CHECK FAILED"
#
# ROLLBACK:
# Si el health check falla:
#   git checkout HEAD~1
#   docker compose up -d --build
#
# NOTAS:
# - Zero-downtime deployment no es necesario en este caso
#   (no tenemos usuarios esperando, solo un cron que corre cada hora)
# - Si se necesitara: usar docker compose up -d --no-deps --build <service>
#   para reconstruir un servicio a la vez
```

---

## SECCIÓN E: PRIORIZACIÓN Y SPRINTS

### Sprint 0 (Día 1-2): Scaffolding

```
OBJETIVO: Tener todo corriendo vacío con Docker Compose.

TAREAS:
1. Crear estructura de directorios del monorepo
2. Inicializar Next.js app con TypeScript, Tailwind, shadcn/ui
3. Inicializar Python project con pyproject.toml
4. Crear Dockerfiles de desarrollo
5. Crear docker-compose.yml con todos los servicios
6. Verificar que `docker compose up` levanta todo:
   - Next.js accesible en localhost:3000
   - FastAPI accesible en localhost:8000/docs
   - PostgreSQL accesible en localhost:5432
   - Redis accesible en localhost:6379
7. Configurar Prisma schema + primera migración
8. Configurar SQLAlchemy models + Alembic + primera migración
9. Endpoint de health en ambos servicios

CRITERIO DE DONE: `docker compose up` levanta todo y los healthchecks pasan.
```

### Sprint 1 (Semana 1): Data Pipeline + Dashboard básico

```
OBJETIVO: Recolectar datos y mostrarlos en un dashboard mínimo.

PYTHON:
1. src/data/collectors/binance.py + tests
2. src/data/db/models.py, session.py, queries.py
3. src/workers/collector.py (recolección cada 5 min)
4. scripts/backfill_history.py (descargar 90 días)
5. src/data/collectors/polymarket.py + tests (al menos buscar mercados)

NEXT.JS:
6. Layout básico con sidebar (shadcn/ui)
7. Dashboard principal con:
   - Precio BTC actual (fetch directo a Binance public API desde Next.js)
   - Gráfico de precio últimas 24h (recharts)
   - Estado del sistema (healthcheck)
8. API route /api/health

CRITERIO DE DONE: 
- El collector está corriendo y guardando datos cada 5 min en la DB.
- El dashboard muestra el precio de BTC y el estado de los servicios.
```

### Sprint 2 (Semana 2): Features + Análisis de Edge

```
OBJETIVO: Calcular features y analizar si hay edge en Polymarket.

PYTHON:
1. src/features/price_features.py + tests
2. src/features/volume_features.py + tests
3. src/features/temporal_features.py + tests
4. src/features/pipeline.py + tests
5. src/workers/feature_builder.py
6. src/evaluation/polymarket_edge.py
7. notebooks/01_eda_polymarket.ipynb — ANÁLISIS CRÍTICO DE EDGE
8. notebooks/02_feature_analysis.ipynb — correlación features vs target

NEXT.JS:
9. Página de features actuales (tabla con valores en tiempo real)

CRITERIO DE DONE:
- Features calculándose cada 5 min y guardándose en DB.
- Notebook de análisis de edge completado con conclusiones.
- DECISIÓN: ¿seguimos adelante o pivotamos? (si no hay edge, replantear)
```

### Sprint 3 (Semana 3): Modelos + Evaluación

```
OBJETIVO: Entrenar modelos y evaluar con walk-forward.

PYTHON:
1. src/models/base.py
2. src/models/bayesian_logistic.py + tests
3. src/models/gradient_boost.py + tests
4. src/evaluation/metrics.py + tests
5. src/evaluation/walk_forward.py + tests
6. src/api/routes/predict.py, models.py, metrics.py
7. notebooks/03_model_comparison.ipynb
8. src/models/hmm_regime.py + tests (si hay tiempo)
9. src/models/ensemble.py + tests

NEXT.JS:
10. PredictionCard component (predicción actual con gauge)
11. ModelPerformance component (tabla de modelos y métricas)
12. CalibrationPlot component (curva de calibración)
13. Página /models

CRITERIO DE DONE:
- Al menos 2 modelos entrenados y evaluados con walk-forward.
- API /predict devuelve predicciones.
- Dashboard muestra predicción actual y métricas de modelos.
```

### Sprint 4 (Semana 4): Decision Layer + Paper Trading

```
OBJETIVO: Sistema completo de paper trading.

PYTHON:
1. src/decision/kelly.py + tests
2. src/decision/strategy.py + tests
3. src/workers/predictor.py (predicción cada hora)
4. src/workers/paper_trader.py
5. src/workers/trainer.py (re-entrenamiento semanal)

NEXT.JS:
6. EdgeIndicator component
7. BetHistory component (tabla de apuestas)
8. PnLChart component (gráfico de P&L acumulado)
9. Página /settings con formulario de configuración
10. API routes /api/bets, /api/metrics completos

CRITERIO DE DONE:
- Paper trading funcionando end-to-end automáticamente.
- Dashboard muestra apuestas, P&L, y edge en tiempo real.
- Settings configurables desde el dashboard.
```

### Sprint 5 (Semana 5): Infraestructura + Deploy

```
OBJETIVO: Desplegar en producción en una VPS.

INFRA:
1. infra/terraform/providers.tf, variables.tf, main.tf, dns.tf, outputs.tf, firewall.tf
2. infra/scripts/setup-vps.sh
3. infra/scripts/deploy.sh
4. Docker Compose producción (docker-compose.prod.yml)
5. Dockerfiles de producción (multi-stage builds)
6. Configurar Traefik con TLS automático
7. terraform apply — provisionar VPS
8. Ejecutar deploy.sh — desplegar la aplicación
9. Verificar que todo funciona en producción

MONITORING:
10. Configurar Prometheus + Grafana (opcional pero recomendado)
11. Configurar alertas básicas (servicio caído, error rate alto)

CRITERIO DE DONE:
- Dashboard accesible en https://tudominio.com con HTTPS.
- Paper trading corriendo en producción.
- Deploy automatizable con un solo comando.
```

---

## SECCIÓN F: REQUISITOS TÉCNICOS TRANSVERSALES

### Autenticación

```
Para el MVP, autenticación SIMPLE:
- Variable de entorno AUTH_PASSWORD
- Middleware en Next.js que pide password en un formulario básico
- Cookie de sesión con httpOnly
- NO implementar sistema de usuarios completo (no lo necesitáis para 2 personas)

Para después (si queréis compartir el dashboard):
- NextAuth.js con provider de GitHub o Google
```

### Logging

```
PYTHON:
- structlog para logging estructurado
- Formato JSON en producción (fácil de parsear con Loki/Grafana)
- Formato pretty en desarrollo
- Niveles: DEBUG (detalles de features), INFO (operaciones), WARNING (datos faltantes),
  ERROR (fallos de servicio), CRITICAL (sistema inoperable)

NEXT.JS:
- console.log con formato estructurado en API routes
- Alternativamente: pino para logging en producción
```

### Error Handling

```
PYTHON:
- Errores de red: retry con tenacity (3 intentos, backoff exponencial)
- Errores de DB: retry 2 veces, si falla log + alerta
- Errores de modelo: fallback a predicción 0.5 con incertidumbre 1.0
- NUNCA dejar que un error detenga el collector o predictor

NEXT.JS:
- Error boundaries en componentes de React
- Try/catch en API routes con respuestas HTTP apropiadas
- Si Python ML API no responde: mostrar "Servicio no disponible" en el dashboard
```

### Testing

```
PYTHON:
- pytest con coverage >80%
- Tests unitarios para features (input conocido → output esperado)
- Tests unitarios para Kelly y strategy
- Tests de integración para la API (TestClient de FastAPI)
- Fixtures con datos sintéticos reproducibles

NEXT.JS:
- Vitest para unit tests de utilidades
- Para el MVP no es necesario testing exhaustivo del frontend
```

### CI/CD (futuro)

```
Cuando el proyecto esté estable:
- GitHub Actions o GitLab CI
- On push to main: build images, run tests, deploy
- Usar el deploy.sh existente como base

Para el MVP: deploy manual con deploy.sh es suficiente.
```

---

## SECCIÓN G: NOTAS PARA CLAUDE CODE

### Cómo usar este plan

```
Este documento está diseñado para ser consumido sprint por sprint.
NO pasar todo el documento de golpe.

Prompt para cada sprint:
"Implementa el Sprint X siguiendo la especificación del plan.
Contexto: [pegar la sección del sprint relevante].
La estructura del proyecto es: [pegar estructura de directorios].
Stack: [Next.js 15, TypeScript, Tailwind, shadcn/ui, Prisma] para web,
[Python 3.11, FastAPI, SQLAlchemy, PyMC, LightGBM] para ML."

Para módulos individuales:
"Implementa el módulo src/features/price_features.py siguiendo esta especificación:
[pegar la sección B.4 relevante + la especificación del plan v1]."
```

### Decisiones técnicas importantes

```
- ORM: Prisma para Next.js, SQLAlchemy para Python. Ambos apuntan a la misma DB
  pero poseen tablas diferentes. No hay conflicto porque cada lado hace migraciones
  solo de sus tablas.
  
- Comunicación Next.js ↔ Python: HTTP REST (Next.js llama a FastAPI).
  NO usar gRPC ni GraphQL. REST es suficiente y simple.
  
- Background tasks en Python: APScheduler dentro del worker.
  NO usar Celery (overhead excesivo para este caso).
  Si necesitamos algo más robusto después: arq (basado en Redis).
  
- State management en Next.js: SWR para data fetching con polling.
  NO usar Redux ni Zustand. SWR con revalidación automática es suficiente.
  
- Charts: recharts para Next.js (simple, React-native).
  NO usar D3 directamente (complejidad innecesaria).
  
- CSS: Tailwind + shadcn/ui. NO crear sistema de diseño custom.
```

### Especificación VPS recomendada

```
MÍNIMO:
- 4 vCPU, 8GB RAM, 80GB SSD
- Ubuntu 24.04
- En Hetzner: cx31 (~€8.50/mes)

RECOMENDADO:
- 4 vCPU, 16GB RAM, 160GB SSD
- En Hetzner: cx41 (~€15/mes)
- Más cómodo para PyMC que necesita RAM para sampling

BREAKDOWN DE MEMORIA:
- PostgreSQL + TimescaleDB: ~1GB
- Redis: ~256MB
- Next.js: ~512MB
- Python ML API + modelos en memoria: ~2GB
- Python Worker (training): ~2-4GB (picos durante entrenamiento)
- Sistema operativo + Docker: ~1GB
- Swap: 4GB (backup para picos)
- Total: ~7-9GB uso normal, ~12GB en picos de entrenamiento
```