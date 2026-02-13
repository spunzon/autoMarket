# VERSIONES Y COMPATIBILIDAD — Polymarket BTC Predictor

> **INSTRUCCIÓN PARA CLAUDE CODE**: Este documento define las versiones exactas de todas las dependencias del proyecto. Úsalas siempre que generes package.json, pyproject.toml, Dockerfiles, o cualquier archivo de configuración. No uses versiones diferentes a las aquí especificadas salvo que haya un conflicto explícito.

---

## Stack Next.js (`apps/web/`)

### Core

| Paquete | Versión | Notas |
|---------|---------|-------|
| `next` | `^16.1` | Next.js 16.1+ es la versión estable actual (Active LTS). Turbopack es el bundler por defecto. |
| `react` | `^19.2` | React 19.2 viene con Next.js 16. Incluye View Transitions y useEffectEvent. |
| `react-dom` | `^19.2` | Misma versión que react. |
| `typescript` | `^5.7` | Compatibilidad completa con Next.js 16. |

### Instalación base

```bash
npx create-next-app@latest apps/web --typescript --tailwind --eslint --app --src-dir
# O manualmente:
npm install next@latest react@latest react-dom@latest
```

### ORM y Base de datos

| Paquete | Versión | Notas |
|---------|---------|-------|
| `prisma` (dev) | `^6.19` | Prisma 6.x es la versión actual. CLI como devDependency. |
| `@prisma/client` | `^6.19` | Client generado. Misma major que prisma CLI. |

### UI y Estilos

| Paquete | Versión | Notas |
|---------|---------|-------|
| `tailwindcss` | `^4.0` | Tailwind CSS v4. Next.js 16 tiene soporte nativo. NO usar v3. |
| `shadcn` (CLI) | `^3.5` | CLI para instalar componentes. Ejecutar: `npx shadcn@latest init` |
| `lucide-react` | `latest` | Iconos. Compatibles con React 19. |

### Gráficos y Data Fetching

| Paquete | Versión | Notas |
|---------|---------|-------|
| `recharts` | `^2.15` | Recharts v2.15+ es compatible con React 19. **No usar v3** todavía ya que está en beta/RC y puede dar problemas con SSR en Next.js 16. |
| `swr` | `^2.3` | SWR v2.x para data fetching con revalidación. Compatible con React 19. |

### Validación y Utilidades

| Paquete | Versión | Notas |
|---------|---------|-------|
| `zod` | `^3.24` | Validación de schemas. |
| `date-fns` | `^4.1` | Utilidades de fechas. v4 es la actual. |
| `redis` | `^4.7` | Cliente Redis para Node.js. |

### Configuración Next.js

```typescript
// next.config.ts
import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  output: 'standalone',  // Para Docker
  // Turbopack es default en Next.js 16, no hace falta habilitarlo
};

export default nextConfig;
```

### package.json completo orientativo

```json
{
  "name": "polymarket-btc-web",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "eslint",
    "lint:fix": "eslint --fix",
    "db:migrate": "prisma migrate dev",
    "db:push": "prisma db push",
    "db:studio": "prisma studio"
  },
  "dependencies": {
    "next": "^16.1",
    "react": "^19.2",
    "react-dom": "^19.2",
    "@prisma/client": "^6.19",
    "recharts": "^2.15",
    "swr": "^2.3",
    "zod": "^3.24",
    "date-fns": "^4.1",
    "lucide-react": "latest",
    "redis": "^4.7"
  },
  "devDependencies": {
    "typescript": "^5.7",
    "prisma": "^6.19",
    "@types/node": "^22",
    "@types/react": "^19",
    "@types/react-dom": "^19",
    "tailwindcss": "^4.0",
    "eslint": "^9",
    "eslint-config-next": "^16.1"
  }
}
```

---

## Stack Python ML (`apps/ml/`)

### Core API

| Paquete | Versión | Notas |
|---------|---------|-------|
| `fastapi[standard]` | `>=0.115,<1.0` | FastAPI con uvicorn incluido. El extra `[standard]` incluye uvicorn, httptools, etc. |
| `uvicorn[standard]` | `>=0.32` | Servidor ASGI. Incluido en fastapi[standard] pero declarar explícitamente para producción con gunicorn. |
| `pydantic` | `>=2.10,<3.0` | Validación de datos. FastAPI 0.115+ requiere Pydantic v2. |
| `pydantic-settings` | `>=2.7` | Carga de configuración desde .env |

### Base de datos

| Paquete | Versión | Notas |
|---------|---------|-------|
| `sqlalchemy` | `>=2.0,<3.0` | SQLAlchemy 2.0+ con estilo nuevo (select, etc). |
| `alembic` | `>=1.14` | Migraciones de base de datos para SQLAlchemy. |
| `psycopg[binary]` | `>=3.2` | Driver PostgreSQL async-ready. psycopg3, NO psycopg2. |
| `asyncpg` | `>=0.30` | Driver async para PostgreSQL (alternativa a psycopg3 async). |

### Machine Learning — Modelos Bayesianos

| Paquete | Versión | Notas |
|---------|---------|-------|
| `pymc` | `>=5.19` | Instalación recomendada via conda: `conda install -c conda-forge "pymc>=5"`. Si se instala con pip, necesita pytensor. |
| `arviz` | `>=0.20` | Diagnósticos y visualización bayesiana. Compañero de PyMC. |
| `pytensor` | `>=2.26` | Backend de PyMC (reemplazo de Theano). Se instala como dependencia de PyMC. |

**NOTA IMPORTANTE sobre PyMC**: La instalación más fiable de PyMC es via conda-forge, no pip. En Docker, usar:
```dockerfile
# Opción 1: conda (recomendado, más fiable)
RUN conda install -c conda-forge pymc>=5 arviz

# Opción 2: pip (funciona pero puede dar problemas con pytensor)
RUN pip install pymc>=5.19 arviz>=0.20
```

### Machine Learning — Otros modelos

| Paquete | Versión | Notas |
|---------|---------|-------|
| `lightgbm` | `>=4.6` | LightGBM v4.6.0 es la última release estable. Soporta Python 3.11-3.12. |
| `scikit-learn` | `>=1.6` | Calibración (CalibratedClassifierCV), métricas, preprocesamiento. |
| `hmmlearn` | `>=0.3.3` | Hidden Markov Models. API compatible con scikit-learn. |

### Data y Procesamiento

| Paquete | Versión | Notas |
|---------|---------|-------|
| `pandas` | `>=2.2` | DataFrames. v2.2+ tiene mejoras de rendimiento con PyArrow backend. |
| `numpy` | `>=1.26,<2.1` | NumPy. Mantener <2.1 para compatibilidad con PyMC/pytensor. |
| `pyarrow` | `>=18.0` | Backend Parquet y aceleración de pandas. |

### HTTP y Networking

| Paquete | Versión | Notas |
|---------|---------|-------|
| `httpx` | `>=0.28` | HTTP client async/sync. Reemplazo moderno de requests. |
| `tenacity` | `>=9.0` | Retry logic con backoff exponencial. |

### Scheduling y Background Tasks

| Paquete | Versión | Notas |
|---------|---------|-------|
| `apscheduler` | `>=3.10,<4.0` | Scheduler para background tasks. v3.x es estable. v4 es un rewrite completo aún en alpha, NO usar. |

### Logging y Observabilidad

| Paquete | Versión | Notas |
|---------|---------|-------|
| `structlog` | `>=24.4` | Logging estructurado. |

### Cache

| Paquete | Versión | Notas |
|---------|---------|-------|
| `redis` | `>=5.2` | Cliente Redis para Python (redis-py). |

### Visualización (notebooks)

| Paquete | Versión | Notas |
|---------|---------|-------|
| `matplotlib` | `>=3.9` | Gráficos estáticos. |
| `seaborn` | `>=0.13` | Gráficos estadísticos sobre matplotlib. |
| `jupyter` | `>=1.1` | Notebooks. |

### Testing

| Paquete | Versión | Notas |
|---------|---------|-------|
| `pytest` | `>=8.3` | Framework de testing. |
| `pytest-cov` | `>=6.0` | Coverage. |
| `pytest-asyncio` | `>=0.24` | Testing de código async. |

### pyproject.toml completo orientativo

```toml
[project]
name = "polymarket-btc-ml"
version = "0.1.0"
requires-python = ">=3.11,<3.13"
dependencies = [
    # API
    "fastapi[standard]>=0.115,<1.0",
    "pydantic>=2.10,<3.0",
    "pydantic-settings>=2.7",
    # Database
    "sqlalchemy>=2.0,<3.0",
    "alembic>=1.14",
    "psycopg[binary]>=3.2",
    # ML - Core
    "lightgbm>=4.6",
    "scikit-learn>=1.6",
    "hmmlearn>=0.3.3",
    # ML - Bayesian (PyMC puede requerir conda, ver nota)
    "pymc>=5.19",
    "arviz>=0.20",
    # Data
    "pandas>=2.2",
    "numpy>=1.26,<2.1",
    "pyarrow>=18.0",
    # HTTP
    "httpx>=0.28",
    "tenacity>=9.0",
    # Scheduling
    "apscheduler>=3.10,<4.0",
    # Logging
    "structlog>=24.4",
    # Cache
    "redis>=5.2",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-cov>=6.0",
    "pytest-asyncio>=0.24",
    "matplotlib>=3.9",
    "seaborn>=0.13",
    "jupyter>=1.1",
]
```

---

## Infraestructura

### Docker

| Imagen | Tag | Notas |
|--------|-----|-------|
| `node` | `22-alpine` | Node.js 22 LTS. Alpine para imagen mínima. |
| `python` | `3.11-slim` | Python 3.11. Usar slim, no alpine (compilación de PyMC/numpy problemática en musl). |
| `timescale/timescaledb` | `latest-pg17` | PostgreSQL 17 + TimescaleDB. |
| `redis` | `7-alpine` | Redis 7.x. |
| `traefik` | `v3` | Traefik v3 para reverse proxy con TLS automático. |
| `prom/prometheus` | `latest` | Monitoring (opcional). |
| `grafana/grafana` | `latest` | Dashboards (opcional). |

### Terraform

| Provider | Versión | Source |
|----------|---------|--------|
| `hcloud` | `~> 1.45` | `hetznercloud/hcloud` |
| `cloudflare` | `~> 4.0` | `cloudflare/cloudflare` |

```hcl
terraform {
  required_version = ">= 1.9"
  required_providers {
    hcloud = {
      source  = "hetznercloud/hcloud"
      version = "~> 1.45"
    }
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 4.0"
    }
  }
}
```

---

## Compatibilidad Python — Nota importante

**Python 3.11 es la versión recomendada** para este proyecto porque:
- PyMC 5.x funciona estable en 3.11
- LightGBM 4.6 soporta 3.11-3.12
- hmmlearn 0.3.3 soporta 3.11
- NumPy <2.1 es estable en 3.11

Python 3.12 es una alternativa viable pero puede dar problemas con pytensor (backend de PyMC). Si decides usar 3.12, testea PyMC antes de comprometerte.

Python 3.13 NO está recomendado aún por posibles incompatibilidades con el ecosistema de ML.

---

## Compatibilidad NumPy — Nota importante

NumPy 2.0+ introdujo breaking changes. Mantener `numpy>=1.26,<2.1` garantiza compatibilidad con:
- PyMC / pytensor (que aún puede tener problemas con numpy 2.x)
- LightGBM (compatible con numpy 2.x desde v4.4)
- scikit-learn (compatible con numpy 2.x desde v1.5)

Si todos los tests pasan con numpy 2.x, puedes relajar esta restricción.

---

## Notas para los prompts de Claude Code

Incluir al inicio de CADA prompt de sprint:

```
VERSIONES OBLIGATORIAS:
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

Usa estas versiones en todos los archivos de configuración (package.json, pyproject.toml, Dockerfile, terraform).
Consulta el documento VERSIONES_COMPATIBILIDAD.md para detalles.
```