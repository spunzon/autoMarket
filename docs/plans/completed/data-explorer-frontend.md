# Plan: Data Explorer Frontend

**Status:** completed  
**Sprint:** UX / Observability  
**Created:** 2026-02-21

## Goal

Construir una sección `/data` en el frontend que permita navegar, explorar y monitorear todos los datos capturados por el sistema. Cada fuente de datos tiene su propia vista adaptada a su naturaleza. El usuario puede ver el estado de salud del sistema de un vistazo.

---

## Contexto

### Stack existente
- **Next.js 16.1** + React 19, App Router
- **Tailwind v4** — CSS-first via `@theme` en `globals.css`. Sin `tailwind.config.ts`
- **Recharts 2.15+** (NO v3) para gráficas
- **SWR** para fetching de datos en cliente
- **DB:** SQLAlchemy → ML tables (raw_klines, raw_funding, raw_open_interest, raw_google_trends, raw_polymarket, features)

### Estructura actual
```
apps/web/src/
├── app/
│   ├── page.tsx           # Dashboard (BtcPriceCard + PriceChart + SystemStatus)
│   ├── models/page.tsx    # Modelos
│   └── api/               # BFF endpoints
├── components/
│   ├── dashboard/         # BtcPriceCard, PriceChart, SystemStatus
│   ├── layout/            # Header, Sidebar
│   └── models/            # CalibrationPlot, ModelPerformance, PredictionCard
```

### Datos disponibles en BD
| Tabla | Tipo | Frecuencia | ~Filas |
|-------|------|-----------|--------|
| raw_klines (1h) | OHLCV | Horaria | 2,197 |
| raw_klines (5m) | OHLCV | 5 min | 26,363 |
| raw_funding | Funding rate | 8h | 272 |
| raw_open_interest | OI futures | 5 min | 904 |
| raw_google_trends | Búsquedas | Diaria | 182 |
| raw_polymarket | Precios contrato | 5 min | 4,512 |
| features | Features ML | Horaria | 2,206 |

---

## Estructura de páginas a crear

```
/data                          → Hub: cards de cada sección + health summary
/data/price                    → Explorador OHLCV (precio BTC)
/data/derivatives              → Funding rate + Open Interest
/data/sentiment                → Google Trends + Polymarket
/data/features                 → Feature explorer
/data/health                   → Health & Quality dashboard
```

---

## Página por página

### `/data` — Hub central

**Layout:** Grid de 5 cards + mini health bar en la parte superior.

Cada card muestra:
- Nombre de la sección
- Último dato capturado (hace X min/h)
- Indicador visual de estado (verde/amarillo/rojo)
- Enlace a la vista detallada

Health bar superior:
```
● klines 5m (6 min) ● klines 1h (49 min) ● funding (1.8h) ● OI (2 min) ● polymarket (2 min) ● trends (9.8h)
```

---

### `/data/price` — Explorador OHLCV

**Propósito:** Navegar el histórico de precios BTC con candlesticks o línea.

**Componentes:**
- **Selector de intervalo:** tabs `5m` / `1h`
- **Selector de rango:** últimas 24h / 7d / 30d / 90d / todo
- **Gráfica principal:** candlestick o área (Recharts `ComposedChart`)
  - OHLC con color verde/rojo por dirección
  - Volumen en subplot inferior (barras)
- **Stats panel** (derecha o debajo):
  - Precio actual, cambio 24h, high/low 24h
  - Total velas en BD, primera/última captura
- **Tabla paginada** opcional: últimas N velas en formato tabular

**API endpoint:** `GET /api/data/klines?interval=1h&range=7d`  
Respuesta: `{ candles: [{timestamp, open, high, low, close, volume}], stats: {...} }`

---

### `/data/derivatives` — Funding Rate + Open Interest

**Propósito:** Ver evolución del mercado de futuros.

**Layout:** dos gráficas apiladas.

**Gráfica 1 — Funding Rate:**
- `LineChart` con línea de color dinámica (verde si positivo, rojo si negativo)
- Línea horizontal en 0 como referencia
- Tooltip con valor exacto + fecha
- Indicador: "Actualmente {valor}% — indica {estado}" (positivo = mercado largo/apalancado, negativo = corto)
- Rango selector: 7d / 30d / todo

**Gráfica 2 — Open Interest:**
- `AreaChart` con gradiente
- OI en USD o en BTC (toggle)
- Superpuesto al precio de BTC (eje dual, `ComposedChart`)

**API endpoints:**
- `GET /api/data/funding?range=30d`
- `GET /api/data/oi?range=7d`

---

### `/data/sentiment` — Google Trends + Polymarket

**Propósito:** Visualizar datos de sentimiento y predicción del mercado.

**Layout:** dos secciones.

**Sección 1 — Google Trends:**
- `AreaChart` del interés de búsqueda "Bitcoin" en el tiempo
- Normalizado 0-100
- Granularidad: diaria
- Texto explicativo: "Interés relativo de búsqueda en Google. 100 = pico histórico en el período."

**Sección 2 — Polymarket:**
- Lista de contratos disponibles (cards con nombre del contrato)
- Al seleccionar un contrato: `LineChart` de precio YES/NO en el tiempo
- Stats: precio actual YES, volumen 24h, spread
- Badge de estado: ¿activo? ¿vence cuándo?

**API endpoints:**
- `GET /api/data/trends?range=90d`
- `GET /api/data/polymarket/contracts` → lista de contratos únicos
- `GET /api/data/polymarket/[contractId]?range=7d` → serie temporal

---

### `/data/features` — Feature Explorer

**Propósito:** Inspeccionar las features que usa el modelo de ML.

**Layout:** tres visualizaciones.

**Viz 1 — Evolución temporal de features:**
- Selector de feature (dropdown con los 68 nombres)
- `LineChart` de la feature seleccionada en el tiempo
- Útil para detectar valores anómalos o cambios de régimen

**Viz 2 — Distribución:**
- Histograma de la feature seleccionada (`BarChart` con buckets)
- Media, mediana, std, min, max en panel lateral

**Viz 3 — Matriz de correlación (simplificada):**
- Top 15 features por importancia (de EXP-003)
- Grid de colores (heatmap simulado con celdas coloreadas)
- Correlación de Pearson entre features
- Útil para detectar features redundantes

**API endpoints:**
- `GET /api/data/features?range=30d` → últimas N filas con feature_data JSON
- `GET /api/data/features/names` → lista de feature names disponibles

---

### `/data/health` — Health & Quality Dashboard

**Propósito:** Ver de un vistazo si el sistema de captura funciona correctamente.

**Layout:** panel principal + tabla de gaps.

**Panel de estado por fuente:**
```
┌─────────────────────────────────────────────────────┐
│ Fuente         │ Estado │ Último dato  │ Filas  │ Gaps│
├─────────────────────────────────────────────────────┤
│ klines 1h      │  ✅    │ hace 23 min  │ 2,197  │  0  │
│ klines 5m      │  ✅    │ hace 6 min   │ 26,363 │  0  │
│ funding rate   │  ✅    │ hace 1.8h    │  272   │  0  │
│ open interest  │  ✅    │ hace 2 min   │  904   │  0  │
│ polymarket     │  ✅    │ hace 2 min   │ 4,512  │  0  │
│ google trends  │  ⚠️    │ hace 9.8h   │  182   │  0  │
│ features       │  ✅    │ hace 2 min   │ 2,206  │  0  │
└─────────────────────────────────────────────────────┘
```

**Lógica de estado:**
- ✅ Verde: último dato dentro del umbral esperado
- ⚠️ Amarillo: degradado pero no crítico
- ❌ Rojo: sin datos en mucho tiempo o gaps detectados

**Umbrales por fuente:**
| Fuente | ⚠️ (h) | ❌ (h) |
|--------|--------|--------|
| klines 5m | 0.5 | 2 |
| klines 1h | 2 | 4 |
| funding | 10 | 16 |
| open interest | 1 | 4 |
| polymarket | 1 | 4 |
| google trends | 26 | 72 |
| features | 2 | 6 |

**Sección de gaps:**
- Tabla de huecos detectados en klines 1h (si los hay)
- Fecha inicio / fecha fin / duración del gap
- Botón "Ver en gráfica" que lleva a `/data/price` en ese rango

**Calidad de datos:**
- % de filas con valores null por columna (klines)
- Distribución de retornos: detectar outliers (>±10% en 1h)
- Últimas 24h de anomalías detectadas

**API endpoint:**
- `GET /api/data/health` → objeto con estado de todas las fuentes + gaps

---

## Cambios de navegación

Añadir "Data Explorer" al `Sidebar.tsx` existente:

```
🏠 Dashboard
📊 Data Explorer    ← nuevo
  ├── Precio
  ├── Derivados
  ├── Sentimiento
  ├── Features
  └── Health
🤖 Modelos
```

---

## Implementación — Orden de desarrollo

**Paso 1 — API endpoints (BFF)**
Crear en `apps/web/src/app/api/data/`:
- `health/route.ts` — consulta a PostgreSQL vía fetch al ml-api o directo
- `klines/route.ts`
- `funding/route.ts`
- `oi/route.ts`
- `trends/route.ts`
- `polymarket/route.ts` + `polymarket/[contractId]/route.ts`
- `features/route.ts` + `features/names/route.ts`

Nota: Los endpoints de web hacen proxy al ml-api (FastAPI) o consultan PostgreSQL directamente via `DATABASE_URL`. Usar el patrón existente en `apps/web/src/app/api/`.

**Paso 2 — Health dashboard** (`/data/health`)
Primera vista a construir. Simple, sin gráficas complejas. Valida que los endpoints funcionan.

**Paso 3 — Price explorer** (`/data/price`)
Segunda prioridad — más útil para diagnóstico diario.

**Paso 4 — Derivatives** (`/data/derivatives`)

**Paso 5 — Sentiment** (`/data/sentiment`)

**Paso 6 — Features** (`/data/features`)
Más compleja (correlación matrix). Dejar para el final.

**Paso 7 — Hub** (`/data`)
Cards que agregan lo ya construido. Fácil una vez existen las subpáginas.

---

## Convenciones a respetar

- **Sin markdown tables** en componentes React — usar `<table>` nativo o divs con grid
- **Tailwind v4** — usar clases CSS directamente, sin config JS
- **Recharts 2.15+** — no importar de v3
- **SWR** para todos los fetches en cliente con auto-refresh cada 60s
- **No file >300 lines** — dividir componentes grandes
- **Skeleton loaders** en todos los componentes que fetchean datos
- **Error states** explícitos cuando la API falla
- Actualizar `Sidebar.tsx` para incluir las nuevas rutas

---

## Criterios de éxito

- [x] `/data/health` muestra estado en tiempo real de las 7 fuentes
- [x] `/data/price` permite explorar velas 5m y 1h con zoom temporal
- [x] `/data/derivatives` muestra funding rate + OI con contexto interpretativo
- [x] `/data/sentiment` navega contratos de Polymarket y Google Trends
- [x] `/data/features` permite inspeccionar cualquier feature individualmente
- [x] `/data` hub con overview de todo y alertas visibles
- [x] Auto-refresh cada 60s en todas las vistas
- [x] Skeleton loaders y error states en todos los componentes

## Progress Log

### Step 1 — API endpoints (BFF) ✅
**Date:** 2026-02-21

Created 10 BFF route handlers + shared utility:
- `src/lib/data-utils.ts` — `parseRange()` + `serializeRows()` utilities
- `src/app/api/data/health/route.ts` — proxies ml-api, enriches with gap detection + quality metrics
- `src/app/api/data/klines/route.ts` — OHLCV candles with interval (5m/1h) + range filtering + stats
- `src/app/api/data/funding/route.ts` — funding rate history
- `src/app/api/data/oi/route.ts` — open interest history
- `src/app/api/data/trends/route.ts` — Google Trends search interest
- `src/app/api/data/polymarket/route.ts` — list unique contracts with latest prices
- `src/app/api/data/polymarket/[contractId]/route.ts` — contract time series
- `src/app/api/data/features/route.ts` — feature vectors with JSONB data
- `src/app/api/data/features/names/route.ts` — feature names from latest row

All routes use Prisma `$queryRaw` with `::float8` casts. Numeric→float8, timestamps→ISO, BigInts→Number.

### Step 2 — Health dashboard ✅
**Date:** 2026-02-21

- `src/hooks/use-data-health.ts` — SWR hook with 60s auto-refresh
- `src/components/data/HealthTable.tsx` — source status table with dots (green/yellow/red), last data, records, gaps
- `src/components/data/GapTable.tsx` — klines 1h gap detection table with "View" links
- `src/components/data/QualityPanel.tsx` — null %, outlier count/rate for klines 1h
- `src/app/data/health/page.tsx` — health page composing all 3 components
- `Sidebar.tsx` updated — collapsible "Data Explorer" group with 6 sub-pages
- `Header.tsx` updated — mobile nav includes all data pages

### Step 3 — Price explorer ✅
**Date:** 2026-02-21

- `src/hooks/use-data-klines.ts` — SWR hook with interval + range params, 60s refresh
- `src/components/data/PriceExplorer.tsx` — interval tabs (5m/1h), range selector (24h/7d/30d/90d/all), AreaChart with gradient
- `src/components/data/VolumeChart.tsx` — volume bars with green/red coloring by candle direction
- `src/components/data/PriceStats.tsx` — current price (live Binance), range high/low, total candles, capture dates
- `src/app/data/price/page.tsx` — price page with 3-column layout (chart + volume left, stats right)

### Step 4 — Derivatives ✅
**Date:** 2026-02-21

- `src/hooks/use-data-derivatives.ts` — SWR hooks for funding rates + open interest
- `src/components/data/FundingChart.tsx` — LineChart with ReferenceLine at 0, dynamic color, interpretive text
- `src/components/data/OIChart.tsx` — AreaChart with gradient, USD/BTC toggle, range selector
- `src/app/data/derivatives/page.tsx` — stacked layout with both charts

### Step 5 — Sentiment ✅
**Date:** 2026-02-21

- `src/hooks/use-data-sentiment.ts` — SWR hooks for Google Trends + Polymarket (contracts list + individual contract)
- `src/components/data/TrendsChart.tsx` — AreaChart with gradient, 0-100 scale, range selector, explanatory text
- `src/components/data/PolymarketExplorer.tsx` — contract cards + LineChart for YES/NO prices, spread stats
- `src/app/data/sentiment/page.tsx` — stacked layout with TrendsChart + PolymarketExplorer

### Step 6 — Features explorer ✅
**Date:** 2026-02-21

- `src/hooks/use-data-features.ts` — SWR hooks for feature data + feature names
- `src/components/data/FeatureTimeline.tsx` — LineChart of selected feature over time
- `src/components/data/FeatureDistribution.tsx` — histogram with buckets + stats (mean, median, std, min, max)
- `src/components/data/CorrelationMatrix.tsx` — Pearson correlation heatmap for top 15 features, colored cells
- `src/app/data/features/page.tsx` — feature selector dropdown, range tabs, all 3 visualizations

### Step 7 — Hub page ✅
**Date:** 2026-02-21

- `src/components/data/HealthBar.tsx` — mini health bar with colored dots + time since last data
- `src/components/data/DataSourceCard.tsx` — reusable card component with status indicator + stats
- `src/app/data/page.tsx` — hub page with 5 cards (Price, Derivatives, Sentiment, Features, Health) + HealthBar

### Validation ✅
**Date:** 2026-02-21

- TypeScript: clean (tsc --noEmit)
- Prettier: clean (all files formatted)
- Tests: 1/1 passed (smoke test)
- All 35 new files under 300 lines (max: 207 lines)
- All criteria de éxito marked as complete
