# Arquitectura

## Visión general

Sistema de predicción para contratos horarios de BTC en Polymarket. Predice si BTC sube o baja en la próxima hora, compara con el precio de mercado de Polymarket, y apuesta cuando hay valor esperado positivo.

**Principio core:** No necesitamos predecir Bitcoin perfectamente. Necesitamos predecir MEJOR que el consenso del mercado reflejado en el precio de Polymarket.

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

## Dominios de negocio

| Dominio | Directorio | Descripción |
|---------|-----------|-------------|
| Data Collection | `apps/ml/src/data/` | Recolección de datos de Binance y Polymarket |
| Feature Engineering | `apps/ml/src/features/` | Transformación de datos crudos en features para modelos |
| ML Models | `apps/ml/src/models/` | Modelos de predicción (Bayesian, HMM, LightGBM, Ensemble) |
| Evaluation | `apps/ml/src/evaluation/` | Walk-forward validation y métricas |
| Decision | `apps/ml/src/decision/` | Kelly criterion y estrategia de apuestas |
| Workers | `apps/ml/src/workers/` | Tareas en background (collector, trainer, predictor) |
| API | `apps/ml/src/api/` | Endpoints REST de la ML API |
| Dashboard | `apps/web/src/` | Frontend de visualización y control |

## Capas (ML service)

Dependencias fluyen hacia adelante:

```
Schemas → Collectors → DB/Queries → Features → Models → Evaluation → Decision → Workers → API
```

- **Schemas** (`data/schemas.py`): Pydantic models, validación en frontera
- **Collectors** (`data/collectors/`): Obtención de datos externos (Binance, Polymarket)
- **DB** (`data/db/`): Modelos SQLAlchemy, queries, session
- **Features** (`features/`): Pipeline de feature engineering
- **Models** (`models/`): Implementaciones de modelos ML
- **Evaluation** (`evaluation/`): Walk-forward validation, métricas
- **Decision** (`decision/`): Lógica de apuestas, Kelly criterion
- **Workers** (`workers/`): Orquestación de tareas periódicas
- **API** (`api/`): FastAPI endpoints, schemas de respuesta

## Capas (Web service)

```
Types → Lib → Hooks → Components → Pages → API Routes
```

- **Types** (`types/`): TypeScript interfaces
- **Lib** (`lib/`): Utilidades (DB client, API client)
- **Hooks** (`hooks/`): SWR hooks con auto-refresh
- **Components** (`components/`): React components (dashboard, layout, ui)
- **Pages** (`app/`): App Router pages
- **API Routes** (`app/api/`): BFF endpoints

## Comunicación entre servicios

- Next.js → FastAPI: HTTP REST via `ML_API_URL=http://ml-api:8000`
- Ambos → PostgreSQL: conexión directa (Prisma para web, SQLAlchemy para ML)
- Ambos → Redis: conexión directa

## Dependencias externas clave

| Servicio | Propósito | API |
|----------|----------|-----|
| Binance | Datos OHLCV, funding rates | REST (httpx + tenacity) |
| Polymarket Gamma | Market discovery, precios | REST (`gamma-api.polymarket.com`) |
| Polymarket CLOB | Orderbook, price history | REST (`clob.polymarket.com`) |
