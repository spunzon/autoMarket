# Informe Exhaustivo de Fuentes de Datos — autoMarket

> **Generado:** 2026-02-22
> **Base:** Análisis del código fuente completo (modelos, colectores, workers, features, resultados experimentales)
> **Objetivo:** Documentar todas las fuentes de datos capturadas, su estructura, utilidad real y problemas detectados

---

## Índice

1. [Arquitectura de Captura](#1-arquitectura-de-captura)
2. [Fuentes de Datos — Detalle por Tabla](#2-fuentes-de-datos--detalle-por-tabla)
   - 2.1 [raw_klines (BTC)](#21-raw_klines-btcusdt)
   - 2.2 [raw_klines (ETH)](#22-raw_klines-ethusdt)
   - 2.3 [raw_klines (Macro: ES=F, GC=F, DX-Y.NYB)](#23-raw_klines-macro)
   - 2.4 [raw_funding](#24-raw_funding)
   - 2.5 [raw_open_interest](#25-raw_open_interest)
   - 2.6 [raw_liquidations](#26-raw_liquidations)
   - 2.7 [raw_polymarket](#27-raw_polymarket)
   - 2.8 [raw_google_trends](#28-raw_google_trends)
3. [Tablas Derivadas](#3-tablas-derivadas)
   - 3.1 [features](#31-features)
   - 3.2 [predictions](#32-predictions)
   - 3.3 [model_registry](#33-model_registry)
   - 3.4 [data_health](#34-data_health)
4. [Resumen de Features por Fuente](#4-resumen-de-features-por-fuente)
5. [Análisis Crítico](#5-análisis-crítico)

---

## 1. Arquitectura de Captura

### Dos servicios independientes

| Servicio | Rol | Frecuencia | Fichero |
|----------|-----|------------|---------|
| **Collector** | Captura datos crudos desde APIs externas | Cada 5 min (APScheduler `interval`) | `src/workers/collector.py` |
| **Data Worker** | Detección de gaps, auto-relleno, cómputo de features, health reporting | Diario a las 02:00 UTC (APScheduler `CronTrigger`) | `src/workers/data_worker.py` |

### Principios de diseño
- **Idempotencia**: Todas las inserciones usan `ON CONFLICT DO UPDATE` (o `DO NOTHING` para liquidaciones)
- **Aislamiento de fallos**: Cada fuente va en su propio `try/except`; un fallo nunca afecta a las demás
- **Rate limiting por software**: Macro se captura cada ~55 min, Trends cada ~6h (variables globales `_last_macro_fetch`, `_last_trends_fetch`)
- **Retry automático**: Todos los colectores usan `tenacity` con backoff exponencial (3 intentos)
- **Chunked upserts**: Klines se insertan en bloques de 250 filas para respetar el límite de 65535 parámetros de PostgreSQL

---

## 2. Fuentes de Datos — Detalle por Tabla

### 2.1 `raw_klines` (BTCUSDT)

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `timestamp` | `DateTime(tz)` | PK. Inicio de la vela (UTC) |
| `symbol` | `String` | PK. Siempre `"BTCUSDT"` |
| `interval` | `String` | PK. `"5m"` o `"1h"` |
| `open` | `Float` | Precio de apertura (USD) |
| `high` | `Float` | Precio máximo |
| `low` | `Float` | Precio mínimo |
| `close` | `Float` | Precio de cierre |
| `volume` | `Float` | Volumen total en BTC |
| `quote_volume` | `Float` | Volumen en USDT |
| `taker_buy_volume` | `Float` | Volumen de compra agresiva (taker buys) |
| `taker_sell_volume` | `Float` | Volumen de venta agresiva (calculado: `volume - taker_buy_volume`) |
| `num_trades` | `Integer` | Número de trades en la vela |

- **Fuente**: Binance REST API — `GET /api/v3/klines` (spot, sin auth)
- **Frecuencia**: Cada 5 min se capturan las últimas 2 velas de 5m (lookback 10 min) y las últimas 2h de velas de 1h
- **Backfill**: 180 días vía `fetch_klines_paginated()` (paginación automática, 1000 velas/request)
- **PK**: `(timestamp, symbol, interval)` — upsert con `ON CONFLICT DO UPDATE`
- **Señal para el modelo**: Fuente **primaria**. Genera 15 features de precio (returns, volatilidad, rango, medias móviles) + 10 features de volumen (ratios, buy/sell pressure, actividad, funding)
- **Problemas detectados**:
  - `taker_sell_volume` se calcula como resta (`volume - taker_buy_volume`), no viene directamente de la API. Si Binance reporta volúmenes inconsistentes, este campo puede ser negativo
  - `quote_volume` se almacena pero **no se usa en ninguna feature** — campo redundante
  - Las velas de 5m y 1h comparten la misma tabla con `interval` como discriminador, lo cual es correcto pero genera una tabla muy grande
- **Utilidad real (EXP-001/003)**: Features derivadas (buy_sell_divergence, trades_per_minute, volume_ratio_4h) tienen importancia relativa alta en el modelo pero **accuracy = 49.4%, AUC = 0.505** — indistinguible del azar. Las señales técnicas estándar están completamente arbitradas en BTC 1h

### 2.2 `raw_klines` (ETHUSDT)

Misma estructura que BTC. Se almacena en la misma tabla `raw_klines` con `symbol="ETHUSDT"`.

- **Fuente**: Binance REST API — `GET /api/v3/klines`
- **Frecuencia**: Cada 5 min (5m) y cada 5 min con lookback 2h (1h)
- **Backfill**: 180 días (56,160 filas)
- **Señal para el modelo**: Genera 5 features cross-asset (`eth_return_1h/4h/24h`, `eth_volatility_1h`, `eth_btc_return_diff_1h`)
- **Utilidad real (EXP-003)**: Importancia marginal. `eth_btc_return_diff_1h` y `eth_return_1h` aparecen con importancia pequeña pero **no mejoran la accuracy del modelo**. H-010 refutada
- **Problemas detectados**:
  - Solo se capturan 5m y 1h para ETH, pero en el feature pipeline solo se usa `eth_klines_1h`. Las velas ETH 5m se capturan pero **nunca se consumen** — desperdicio de almacenamiento y llamadas API
  - No hay health reporting para `eth_klines_5m` (no aparece en `ALL_SOURCES`)

### 2.3 `raw_klines` (Macro)

Misma tabla `raw_klines`, con `symbol` = `"ES=F"`, `"GC=F"`, `"DX-Y.NYB"`.

| Símbolo | Activo | Prefijo feature |
|---------|--------|-----------------|
| `ES=F` | S&P 500 E-mini futures | `sp500_` |
| `GC=F` | Gold futures | `gold_` |
| `DX-Y.NYB` | US Dollar Index (DXY) | `dxy_` |

- **Fuente**: Yahoo Finance vía `yfinance` (wrapper no oficial, sin auth)
- **Frecuencia**: Cada ~55 min (rate-limited por software). Solo se captura `interval="1h"`
- **Backfill**: Hasta 730 días vía `fetch_hourly_klines_bulk_range()`. Real: ~180 días, 8,496 filas (solo horario de mercado)
- **Market hours**: Solo L-V, 14:30-21:00 UTC (horario regular NYSE). Gap detection los excluye
- **Señal para el modelo**: Genera 9 features macro (3 por activo: `return_1h`, `return_24h`, `volatility_24h`)
- **Utilidad real (EXP-003)**: `gold_return_1h` y `sp500_volatility_24h` muestran importancia pequeña pero **sin efecto positivo en accuracy**. H-010 refutada
- **Problemas detectados**:
  - `yfinance` es un wrapper no oficial — puede romperse sin aviso si Yahoo cambia la interfaz
  - Campos `quote_volume`, `taker_buy_volume`, `taker_sell_volume`, `num_trades` se graban como `0.0` para macro — Yahoo no proporciona estos datos. Se desperdicia espacio almacenando zeros
  - El `_get_col()` helper maneja MultiIndex de yfinance que a veces devuelve DataFrames con columnas multi-nivel — parche frágil
  - Forward-fill durante mercado cerrado: si el mercado lleva cerrado 60+ horas (fin de semana), las features macro repiten el mismo valor viernes. Esto inyecta ruido en la señal de retorno

### 2.4 `raw_funding`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `timestamp` | `DateTime(tz)` | PK. Momento del settlement |
| `symbol` | `String` | PK. Siempre `"BTCUSDT"` |
| `funding_rate` | `Float` | Tasa de financiación del perpetual (%) |
| `mark_price` | `Float` | Precio mark al momento del settlement |
| `index_price` | `Float` | Precio index (siempre `0.0` — no disponible en el endpoint usado) |

- **Fuente**: Binance Futures API — `GET /fapi/v1/fundingRate`
- **Frecuencia**: Cada 5 min se captura el funding rate más reciente (`limit=1`). El funding rate cambia cada 8 horas (00:00, 08:00, 16:00 UTC)
- **Backfill**: 180 días, ~270 filas (3 rates/día × 90 días reales)
- **PK**: `(timestamp, symbol)` — upsert
- **Señal para el modelo**: Genera 6 features: `funding_rate`, `funding_rate_zscore`, `funding_rate_ma`, `funding_rate_change`, `funding_extreme`, `funding_cumulative_3d`
- **Utilidad real (EXP-002/003)**: **Importancia = 0 para todas las features de funding**. H-002 refutada. El funding rate opera en ciclo de 8h y no tiene señal predictiva para movimientos de 1h
- **Problemas detectados**:
  - `index_price` siempre es `0.0` — el endpoint `fundingRate` no lo incluye. Campo inútil
  - Se hace fetch cada 5 minutos pero el dato solo cambia cada 8 horas — 95 de cada 96 fetches son redundantes (misma row upserted). No causa error pero es ineficiente
  - `mark_price` se almacena pero **no se usa en ninguna feature**

### 2.5 `raw_open_interest`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `timestamp` | `DateTime(tz)` | PK. Momento de la snapshot |
| `symbol` | `String` | PK. Siempre `"BTCUSDT"` |
| `open_interest` | `Float` | Número total de contratos abiertos |
| `sum_open_interest_value` | `Float` | Valor total en USD (siempre `0.0` en captura live) |

- **Fuente**: Binance Futures API — `GET /fapi/v1/openInterest` (live) y `GET /futures/data/openInterestHist` (histórico)
- **Frecuencia**: Cada 5 min (captura live del OI actual)
- **Backfill**: Limitado a ~30 días por restricción de la API de Binance. ~715 filas
- **PK**: `(timestamp, symbol)` — upsert
- **Señal para el modelo**: Genera 4 features: `oi_current`, `oi_change_1h`, `oi_change_4h`, `oi_change_24h`
- **Utilidad real (EXP-003)**: **Importancia = 0**. H-004 refutada. El OI agregado no predice dirección horaria
- **Problemas detectados**:
  - `sum_open_interest_value` es `0.0` en captura live (el endpoint `/fapi/v1/openInterest` no lo devuelve). Solo se llena en backfill histórico vía `/futures/data/openInterestHist`. Campo inconsistente
  - El endpoint live devuelve una sola snapshot; con captura cada 5 min se genera granularidad excesiva (12 puntos/hora) pero las features solo usan cambios horarios. Las 11 snapshots intermedias no se aprovechan
  - Backfill limitado a 30 días = las features OI tienen muchos nulls en el dataset histórico

### 2.6 `raw_liquidations`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `id` | `UUID` | PK. Generado automáticamente |
| `timestamp` | `DateTime(tz)` | Momento de la liquidación |
| `symbol` | `String` | Siempre `"BTCUSDT"` |
| `side` | `String` | `"BUY"` (short liquidado) o `"SELL"` (long liquidado) |
| `qty` | `Float` | Cantidad de contratos liquidados |
| `price` | `Float` | Precio de ejecución |
| `notional` | `Float` | Valor nocional (qty × price) |

- **Fuente**: Binance Futures API — `GET /fapi/v1/allForceOrders`
- **Frecuencia**: **DESHABILITADA**. El endpoint fue retirado por Binance ("endpoint out of maintenance"). El código en `collector.py` líneas 184-187 está comentado. La función `fetch_recent_liquidations()` existe en `binance.py` pero ya no se invoca
- **Backfill**: **No disponible**. El endpoint solo devolvía eventos recientes, sin histórico
- **Unique constraint**: `(timestamp, symbol, side, price)` — insert con `ON CONFLICT DO NOTHING`
- **Señal para el modelo**: Generaría 3 features: `liq_volume_1h`, `liq_buy_ratio_1h`, `liq_count_1h`
- **Utilidad real**: **Sin datos**. Las features `liq_*` son siempre `None`. Se descartan del modelo por nulls
- **Problemas detectados**:
  - **Fuente completamente muerta**. La tabla existe pero no recibe datos nuevos
  - No hay alternativa implementada (WebSocket stream u otro proveedor)
  - El feature pipeline sigue intentando leer esta tabla y procesarla — código muerto que consume tiempo de cómputo
  - La unique constraint por `(timestamp, symbol, side, price)` podría causar colisiones si dos liquidaciones ocurren al mismo milisegundo con el mismo precio y lado (poco probable pero posible)

### 2.7 `raw_polymarket`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `timestamp` | `DateTime(tz)` | PK. `datetime.now(UTC)` al momento de la captura |
| `contract_id` | `String` | PK. `conditionId` del contrato en Polymarket |
| `yes_price` | `Float` | Precio "Up" (probabilidad implícita de que BTC suba) |
| `no_price` | `Float` | Precio "Down" (probabilidad implícita de que baje) |
| `volume` | `Float` | Volumen 24h del contrato |
| `spread` | `Float` | Bid-ask spread (bestAsk - bestBid) |
| `liquidity` | `Float` | Liquidez total del contrato |

- **Fuente**: Polymarket Gamma API — `GET /events` con `series_id=10114` ("BTC Up or Down Hourly")
- **Frecuencia**: Cada 5 min. Se capturan todos los contratos activos (hasta 24)
- **Backfill**: No hay backfill automático. Solo datos forward desde que el collector empezó (~30 días)
- **PK**: `(timestamp, contract_id)` — upsert
- **Señal para el modelo**: Genera 5 features: `pm_market_price`, `pm_spread`, `pm_volume_24h`, `pm_price_momentum`, `pm_market_vs_naive`
- **Utilidad real (EXP-003)**: **Importancia = 0**. Pero evaluación prematura — solo ~30 días de datos reales. Pendiente de re-evaluación (⏳)
- **Problemas detectados**:
  - El `timestamp` es `datetime.now(UTC)` en el colector, **no** un timestamp canónico del grid horario. Esto causa que los timestamps no se alineen con el grid de gap detection. En `health_queries.py` se necesita `_align_to_grid()` y se extiende la ventana de query por un intervalo para compensar
  - `yes_price + no_price` no necesariamente suman 1.0 (por el spread). Esto es correcto pero no está documentado como invariante
  - Cada hora hay un contrato diferente (cambia `contract_id`). No hay continuidad en la serie temporal de un solo contrato → `pm_price_momentum` mide momentum cruzando contratos distintos, lo cual puede no tener sentido
  - `fillable: False` en la config de salud — los gaps de Polymarket no se auto-rellenan
  - Los datos de la Gamma API no se validan contra la CLOB API (solo se usa Gamma para captura)

### 2.8 `raw_google_trends`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `timestamp` | `DateTime(tz)` | PK. Fecha (midnight UTC) |
| `keyword` | `String` | PK. Siempre `"Bitcoin"` |
| `interest` | `Integer` | Índice de interés relativo (0-100) |

- **Fuente**: Google Trends vía `pytrends` (wrapper no oficial)
- **Frecuencia**: Cada ~6 horas (330 min). Fetches los últimos 7 días de datos diarios
- **Backfill**: 180 días en chunks de 30 días con 5s sleep entre chunks. ~181 filas
- **PK**: `(timestamp, keyword)` — upsert con deduplicación previa en Python
- **Señal para el modelo**: Genera 3 features: `gt_interest`, `gt_interest_ma7`, `gt_interest_zscore`
- **Utilidad real (EXP-003)**: **Importancia = 0**. H-007 refutada. Datos diarios no predicen movimiento horario
- **Problemas detectados**:
  - **Granularidad mismatch fundamental**: Google Trends devuelve datos **diarios** para períodos >5 días. Se forward-fill a horario, pero un solo dato al día no puede predecir 24 movimientos horarios distintos
  - `pytrends` es no oficial y Google rate-limita agresivamente. El colector usa `wait_fixed(30)` pero en producción puede fallar durante horas/días
  - El campo `interest` es relativo al período consultado (no absoluto). Cada fetch de 7 días normaliza los valores independientemente → las series no son comparables entre consultas
  - Deduplicación en Python antes del upsert (líneas 339-341 en `queries.py`) sugiere que hubo problemas previos con duplicados (`CardinalityViolation`) — parche reactivo

---

## 3. Tablas Derivadas

### 3.1 `features`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `timestamp` | `DateTime(tz)` | PK. Hora UTC para la que se computan features |
| `feature_data` | `JSONB` | Diccionario con ~68 features (clave: nombre, valor: float o null) |
| `target` | `Integer` | `1` = precio subió, `0` = bajó, `None` = no resuelto aún |

- **Generado por**: `data_worker.py` → `FeaturePipeline.compute_features_for_hour()`
- **Frecuencia**: Diario (batch) + inicialmente por backfill
- **Dependencias**: Requiere 168 horas (7 días) de BTC klines 1h previos mínimo
- **Total**: ~2,018 filas (180 días - 168h lookback)
- **Target**: Calculado comparando `close[t+1]` >= `close[t]` (función `compute_target()`)

### 3.2 `predictions`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `id` | `UUID` | PK |
| `timestamp` | `DateTime(tz)` | Momento de la predicción |
| `model_name` | `String` | Nombre del modelo |
| `probability` | `Float` | P(BTC sube) |
| `uncertainty` | `Float` | Incertidumbre del modelo |
| `regime` | `String` | Régimen de mercado detectado |
| `polymarket_price` | `Float` | Precio Polymarket al momento |
| `edge` | `Float` | Edge calculado (probability - polymarket_price) |
| `actual_outcome` | `Integer` | Resultado real (rellenado post-facto) |
| `features_snapshot` | `JSONB` | Snapshot de features usadas |

### 3.3 `model_registry`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `id` | `UUID` | PK |
| `model_name` | `String` | Nombre (`lightgbm`, `bayesian_logistic`) |
| `version` | `Integer` | Versión auto-incrementada |
| `trained_at` | `DateTime(tz)` | Momento de entrenamiento |
| `training_samples` | `Integer` | Muestras usadas |
| `train_brier_score` | `Float` | Brier score en train |
| `val_brier_score` | `Float` | Brier score en validación |
| `artifact_path` | `String` | Ruta al archivo pickle |
| `config` | `JSONB` | Configuración del modelo |
| `is_active` | `Boolean` | Si es el modelo activo para predicciones live |

### 3.4 `data_health`

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `source` | `String` | PK. Nombre de la fuente (e.g., `btc_klines_1h`) |
| `status` | `String` | `healthy`, `gaps_detected`, `stale`, `unknown` |
| `last_success_at` | `DateTime(tz)` | Última captura exitosa |
| `last_check_at` | `DateTime(tz)` | Último health check |
| `total_records` | `Integer` | Total de filas |
| `gap_count` | `Integer` | Gaps detectados en últimos 30 días |
| `gap_hours` | `JSONB` | Lista de timestamps con gaps (máx 100) |
| `details` | `JSONB` | Metadata adicional |

**Fuentes monitorizadas** (10 total):

| Nombre | Intervalo esperado | Auto-relleno | Market hours |
|--------|--------------------|--------------|--------------|
| `btc_klines_1h` | 1h | Sí | No |
| `btc_klines_5m` | 5m | Sí | No |
| `eth_klines_1h` | 1h | Sí | No |
| `funding` | 8h | Sí | No |
| `open_interest` | 1h | Sí (máx 30d) | No |
| `polymarket` | 1h | **No** | No |
| `macro_es` | 1h | Sí (máx 730d) | Sí (L-V 14:30-21:00 UTC) |
| `macro_gc` | 1h | Sí (máx 730d) | Sí |
| `macro_dxy` | 1h | Sí (máx 730d) | Sí |
| `google_trends` | 1d | Sí | No |

---

## 4. Resumen de Features por Fuente

| Fuente de datos | N° Features | Features | Resultado experimental |
|-----------------|-------------|----------|----------------------|
| BTC klines 1h | 15 | return_1h/4h/12h/24h/7d, volatility_1h/4h/24h, volatility_ratio, distance_to_high/low_24h, range_position_24h, sma_ratio_20/50, ema_crossover | ❌ Sin edge (49.4% acc) |
| BTC klines 5m | 3 | volatility_1h/4h/24h (calculados desde 5m) | ❌ Incluidos arriba |
| BTC klines 1h (vol) | 10 | volume_ratio_1h/4h, volume_trend, buy_sell_ratio/ma/divergence, trades_per_minute, trades_ratio | ❌ Importancia relativa alta pero sin edge |
| Funding rates | 6 | funding_rate, funding_rate_zscore/ma/change, funding_extreme, funding_cumulative_3d | ❌ Importancia = 0 |
| Open Interest | 4 | oi_current, oi_change_1h/4h/24h | ❌ Importancia = 0 |
| Liquidations | 3 | liq_volume_1h, liq_buy_ratio_1h, liq_count_1h | ⛔ Sin datos (endpoint muerto) |
| ETH klines | 5 | eth_return_1h/4h/24h, eth_volatility_1h, eth_btc_return_diff_1h | ❌ Importancia marginal |
| Macro (ES=F, GC=F, DXY) | 9 | sp500/gold/dxy_return_1h/24h, sp500/gold/dxy_volatility_24h | ❌ Importancia marginal |
| Google Trends | 3 | gt_interest, gt_interest_ma7, gt_interest_zscore | ❌ Importancia = 0 |
| Polymarket | 5 | pm_market_price, pm_spread, pm_volume_24h, pm_price_momentum, pm_market_vs_naive | ⏳ Datos insuficientes |
| Temporal | 10 | hour_sin/cos, dow_sin/cos, is_us/europe/asia_market_hours, is_market_open/close_hour, is_weekend | ❌ Importancia ~0 |
| Régimen (HMM) | 4 | regime_low/high_vol_prob, regime_max_prob, regime_transition_prob | 🧪 Pequeña importancia, inconcluso |
| **TOTAL** | **77** | | **Solo 4 features (régimen) muestran alguna promesa** |

---

## 5. Análisis Crítico

### 5.1 Fuentes Redundantes o con Información Contenida en Otras

1. **ETH klines 5m**: Se capturan pero **nunca se usan**. Solo se consumen las velas ETH 1h. Cada tick de captura hace 2 llamadas innecesarias a la API de Binance (ETH 5m fetch).
   - **Acción**: Eliminar la captura de ETH 5m del collector (líneas 126-138 en `collector.py`)

2. **BTC quote_volume**: Se almacena en cada kline pero no se usa en ninguna feature. Redundante con `volume` (uno en BTC, otro en USDT).
   - **Acción**: No requiere eliminación urgente (bajo impacto), pero no invertir esfuerzo en mantenerlo

3. **raw_funding.index_price**: Siempre `0.0`. No disponible en el endpoint usado.
   - **Acción**: No genera ruido, pero es un campo muerto

4. **raw_funding.mark_price**: Se almacena pero no se usa en features.
   - **Acción**: Evaluar si `mark_price - index_price` (basis) podría ser feature útil. Si no, ignorar

5. **raw_open_interest.sum_open_interest_value**: `0.0` en captura live, solo se llena en backfill. Inconsistente.
   - **Acción**: No fiable para features. Ignorar

### 5.2 Fuentes con Problemas Técnicos Actuales

| Problema | Severidad | Fuente | Detalle |
|----------|-----------|--------|---------|
| **Endpoint muerto** | 🔴 Crítica | Liquidations | `/fapi/v1/allForceOrders` retirado por Binance. Sin captura, features siempre null |
| **API no oficial inestable** | 🟡 Media | Google Trends | `pytrends` rate-limited agresivamente. Fallos frecuentes. Datos diarios inútiles para predicción horaria |
| **API no oficial inestable** | 🟡 Media | Yahoo Finance | `yfinance` puede romperse sin aviso. Campos de volumen/trades son zeros para macro |
| **Timestamps no alineados** | 🟡 Media | Polymarket | Usa `datetime.now()` en lugar del grid horario. Requiere `_align_to_grid()` compensatorio |
| **Granularidad mismatch** | 🟡 Media | Google Trends | Datos diarios forward-filled a horario. Un dato al día para 24 predicciones distintas |
| **Fetch redundante** | 🟢 Baja | Funding Rate | 95/96 fetches son idempotentes (dato cambia cada 8h, se captura cada 5 min) |
| **Serie no continua** | 🟢 Baja | Polymarket | Cada hora es un contrato distinto. `pm_price_momentum` cruza contratos diferentes |
| **Forward-fill en fin de semana** | 🟢 Baja | Macro | 60+ horas repitiendo el cierre del viernes. Las features macro ven "retorno 0" todo el fin de semana |

### 5.3 Recomendaciones

#### Eliminar (no aportan señal demostrada y consumen recursos)

1. **Captura ETH 5m**: Eliminar del collector. Las velas ETH 5m nunca se usan. Ahorra 2 API calls/tick.
2. **Google Trends**: Las 3 features tienen importancia = 0. Datos diarios no pueden predecir 1h. `pytrends` es frágil. Coste > beneficio.
   - Si se quiere sentimiento, explorar alternativas en tiempo real (Reddit API, Twitter/X sentiment, Fear & Greed Index via CoinGecko)
3. **Liquidations**: Endpoint muerto. El código de captura está deshabilitado. Las features son siempre null.
   - Limpiar el código muerto. Si se necesitan, implementar vía WebSocket (`wss://fstream.binance.com/ws/btcusdt@forceOrder`)

#### Mejorar

4. **Feature selection agresivo**: De 68+ features, 48+ están refutadas. Entrenar con solo top 10-15 features (probablemente retornos + volumen + régimen). EXP-003 demuestra que más features = peor performance (overfitting).
5. **Polymarket timestamps**: Usar el inicio de hora (`timestamp.replace(minute=0, second=0)`) en lugar de `datetime.now()` para alinear con el grid.
6. **Polymarket momentum**: Repensar `pm_price_momentum` — actualmente compara precios de contratos distintos. Debería medir la evolución del precio Yes del **mismo** contrato (el que resuelve esta hora).
7. **Funding rate**: Reducir frecuencia de captura a cada 1h (en lugar de cada 5 min) para evitar upserts redundantes. O mejor: capturar solo en las horas 00/08/16 UTC.

#### Añadir (fuentes no exploradas con potencial)

8. **Order Flow Imbalance** (H-003, pendiente): Diferencia entre taker buy y taker sell en ventanas cortas (5m). Los datos ya se capturan (`taker_buy_volume`), solo falta la feature.
9. **Crypto Fear & Greed Index**: API gratuita de alternative.me. Dato diario pero más estable que Google Trends.
10. **Binance Orderbook Depth**: Bid/ask depth y imbalance en tiempo real. Requiere WebSocket. Alta señal potencial para microestructura.
11. **Binance Long/Short Ratio**: `GET /futures/data/globalLongShortAccountRatio`. Posicionamiento del mercado en tiempo real.
12. **Volatilidad implícita (Deribit)**: Options IV para BTC. La volatilidad implícita suele liderar la realizada.

### 5.4 Priorización de Señales por Utilidad Esperada

| Prioridad | Señal | Estado | Justificación |
|-----------|-------|--------|---------------|
| 1 | **Feature selection (top 10)** | ⏳ H-009 | Reducir de 68 a ~10 features. Mayor impacto con menor esfuerzo |
| 2 | **Régimen HMM** | 🧪 En prueba | Única señal con importancia no-zero consistente en 2 experimentos |
| 3 | **Order flow imbalance** | ⏳ H-003 | Datos ya disponibles. Feature nueva con potencial teórico |
| 4 | **Polymarket (re-evaluar)** | ⏳ | Esperar 60+ días de datos continuos. El precio de mercado ES la variable objetivo |
| 5 | **Long/Short Ratio** | No implementada | API pública de Binance. Posicionamiento = potencial edge contrario |
| 6 | **BTC Klines + Volumen (retornos)** | ❌ Sin edge solo | Fuente primaria necesaria, pero sin edge por sí sola. Útil como input para combinación |
| 7 | **ETH cross-asset** | ❌ Refutada | Importancia marginal. Mantener captura 1h pero baja prioridad |
| 8 | **Macro (ES=F, GC=F, DXY)** | ❌ Refutada | Importancia marginal. Mantener captura pero baja prioridad |
| 9 | **Funding rate** | ❌ Refutada | Sin señal para 1h. Ciclo de 8h demasiado lento |
| 10 | **Open Interest** | ❌ Refutada | Agregado sin señal. Quizás útil como cambio % en 5m, no en 1h |
| 11 | **Google Trends** | ❌ Refutada | Granularidad diaria inútil. Eliminar |
| 12 | **Temporales** | ❌ Refutada | BTC opera 24/7. No hay efecto hora/día demostrable |

### 5.5 Conclusión General

El sistema captura **10 fuentes de datos** en **7 tablas** (más 4 tablas derivadas), generando **68-77 features**. Sin embargo, **ninguna combinación de features ha demostrado poder predictivo** para la dirección horaria de BTC (accuracy máxima: 49.4%, AUC: 0.505 — azar).

El problema no es de ingeniería de datos (la captura es robusta, idempotente y monitorizada), sino de **señal fundamental**: los indicadores técnicos estándar, funding rates, OI, Google Trends y macro están completamente arbitrados en el timeframe de 1 hora.

Las únicas señales con alguna promesa son:
- **Régimen de mercado** (HMM) — importancia pequeña pero consistente
- **Polymarket prices** — no evaluadas por falta de datos históricos
- **Order flow imbalance** — no implementada aún

**Recomendación prioritaria**: Feature selection agresivo (H-009) antes de añadir nuevas fuentes. Reducir de 68 a ~10 features eliminará overfitting y permitirá evaluar el edge real de cada señal.
