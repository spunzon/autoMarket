# Informe de Investigación — autoMarket: Predicción de BTC Horario para Polymarket

> **Fecha:** 2026-02-22
> **Proyecto:** autoMarket
> **Autores:** Equipo autoMarket (desarrollo asistido por agentes IA)
> **Período de investigación:** 2026-02-17 al 2026-02-22 (6 días intensivos)
> **Experimentos realizados:** 8 (EXP-001 a EXP-008)
> **Hipótesis evaluadas:** 11 (H-000 a H-011)

---

## 1. Resumen Ejecutivo

**autoMarket** es un sistema de predicción que intenta determinar si el precio de Bitcoin (BTC) subirá o bajará en la próxima hora, para luego apostar en contratos de Polymarket cuando el modelo detecta una ventaja (*edge*) sobre el precio del mercado. El proyecto combina ingeniería de datos en tiempo real, machine learning y análisis estadístico riguroso.

A lo largo de **8 experimentos** realizados en 6 días, se evaluaron **77 features** derivadas de **10 fuentes de datos** distintas, utilizando dos modelos principales (LightGBM y Regresión Logística) con validación walk-forward de series temporales. Los datos abarcan desde 90 hasta 365 días de velas horarias de BTC/USDT.

**La conclusión principal es contundente:** los indicadores técnicos estándar, las tasas de financiación de futuros, el open interest, Google Trends, los activos macro correlacionados (S&P 500, oro, dólar), y el order flow imbalance están **completamente arbitrados** en el timeframe horario de BTC. Ninguna combinación de estas features produce un modelo que supere consistentemente el 50% de accuracy o un AUC de 0.50 cuando se valida con suficientes datos. La única señal débil detectada — autocorrelación lineal de corto plazo en retornos horarios (AUC 0.531) — desaparece como señal explotable cuando se amplía la ventana de datos a 365 días. Para encontrar edge real, será necesario explorar fuentes de datos alternativas (on-chain, sentiment en tiempo real, volatilidad implícita) o replantear el timeframe de predicción.

---

## 2. Contexto y Motivación

### 2.1 Polymarket y los Mercados de Predicción

**Polymarket** es una plataforma de mercados de predicción descentralizada construida sobre la blockchain de Polygon. En estos mercados, los usuarios compran y venden contratos binarios que resuelven a $1 o $0 dependiendo del resultado de un evento. El precio actual de un contrato representa la **probabilidad implícita** que el mercado asigna a ese resultado.

Para Bitcoin, Polymarket ofrece contratos horarios bajo la serie `series_id=10114` ("BTC Up or Down Hourly"). Cada hora se crea un nuevo contrato con dos opciones:
- **"Up"**: BTC cierra la hora actual por encima del cierre de la hora anterior
- **"Down"**: BTC cierra por debajo

Si un contrato "Up" se cotiza a $0.52, el mercado estima que hay un 52% de probabilidad de que BTC suba esa hora.

### 2.2 El Concepto de Edge

El **edge** (ventaja) es la diferencia entre la probabilidad que estima nuestro modelo y el precio que ofrece el mercado. Si nuestro modelo predice 58% de probabilidad de subida pero el contrato "Up" cuesta $0.52, tenemos un edge de +6 puntos porcentuales. Apostar repetidamente cuando existe edge positivo genera ganancias a largo plazo, siguiendo los principios del **criterio de Kelly** — una fórmula matemática que determina el tamaño óptimo de cada apuesta en función del edge y la probabilidad.

**Principio fundamental del proyecto:** No necesitamos predecir Bitcoin perfectamente — solo necesitamos predecir **mejor** que el consenso de Polymarket.

### 2.3 La Hipótesis de Eficiencia del Mercado

La **Hipótesis del Mercado Eficiente** (EMH, por sus siglas en inglés) postula que los precios de los activos reflejan toda la información disponible. En un mercado perfectamente eficiente, es imposible obtener rendimientos superiores al promedio de forma consistente mediante análisis técnico o fundamental, porque cualquier información nueva se incorpora instantáneamente al precio.

Bitcoin presenta un caso interesante que podría diferir de los mercados tradicionales:
- Opera **24/7** sin interrupciones, a diferencia de las bolsas de valores
- Tiene participantes con **asimetría de información** significativa (mineros, exchanges, ballenas)
- Los mercados de derivados cripto son **menos maduros** que los tradicionales
- La **volatilidad** es significativamente mayor, lo que teóricamente crea más oportunidades

Sin embargo, la investigación empírica de autoMarket sugiere que, al menos en el timeframe horario, el mercado de BTC se comporta de manera **altamente eficiente**: los indicadores técnicos estándar están completamente arbitrados.

### 2.4 Por Qué la Predicción de Precios es Difícil

Predecir la dirección de un activo financiero en el corto plazo es uno de los problemas más difíciles en ciencia de datos por varias razones:

1. **Baja relación señal/ruido**: Los movimientos de precio están dominados por ruido aleatorio. Incluso si existe una señal, está enterrada bajo capas de aleatoriedad.
2. **No estacionariedad**: Las dinámicas del mercado cambian constantemente. Un patrón que funciona en un período puede dejar de funcionar en el siguiente.
3. **Arbitraje**: Cuando alguien descubre un patrón explotable, su operación lo elimina. Los indicadores técnicos públicos son los más susceptibles a este efecto.
4. **Maldición de la dimensionalidad**: Más features no significan mejor modelo. Con pocas muestras y muchas variables, el modelo memoriza ruido en lugar de aprender patrones reales.
5. **Autocorrelación temporal**: Los datos financieros no son independientes entre sí, lo que invalida muchos métodos estadísticos diseñados para datos i.i.d. (independientes e idénticamente distribuidos).

---

## 3. Arquitectura del Sistema

### 3.1 Stack Técnico

autoMarket está construido como un sistema de microservicios containerizados:

| Servicio | Tecnología | Puerto | Rol |
|----------|-----------|--------|-----|
| `web` | Next.js 16, React 19, Prisma | :3000 | Dashboard de visualización + BFF (Backend For Frontend) |
| `ml-api` | Python 3.11, FastAPI | :8000 | Pipeline de ML, inferencia, captura de datos |
| `db` | TimescaleDB (PostgreSQL 17) | :5432 | Almacenamiento de series temporales + relacional |
| `redis` | Redis 7 | :6379 | Cache + pub/sub |

### 3.2 Arquitectura por Capas (ml-api)

El servicio de ML sigue una arquitectura de capas con dependencias unidireccionales estrictas, forzadas por tests estructurales:

```
src/
├── data/          → Colectores de datos (Binance, Polymarket, Yahoo, Google)
│   ├── collectors/  → Clientes de API con retry/backoff
│   └── db/          → Modelos SQLAlchemy, sesiones, queries idempotentes
├── features/      → Feature engineering (precio, volumen, temporal, régimen, etc.)
├── models/        → Modelos ML (LightGBM, Regresión Logística)
├── decision/      → Lógica de apuestas (criterio Kelly, edge calculator)
├── evaluation/    → Métricas + validación walk-forward
└── workers/       → Jobs en background (APScheduler)
```

**Regla de dependencias:** `data → features → models → decision → api`. Ningún módulo puede importar de un módulo superior en esta cadena.

### 3.3 Flujo de Datos

```
┌─────────────────────────────────────────────────────────────────────┐
│                        CAPTURA (cada 5 min)                        │
│                                                                     │
│  Binance ──→ BTC klines (5m, 1h)                                   │
│  Binance ──→ ETH klines (5m, 1h)                                   │
│  Binance ──→ Funding rates (cada 8h)                               │
│  Binance ──→ Open Interest                                          │
│  Yahoo   ──→ S&P500, Oro, DXY (cada ~55 min, solo horario mercado) │
│  Google  ──→ Trends "Bitcoin" (cada ~6h, dato diario)              │
│  Polymarket → Contratos activos BTC Up/Down                        │
│                                                                     │
│              ↓  ON CONFLICT DO UPDATE (idempotente)                 │
│                                                                     │
│         ┌──────────────────────┐                                    │
│         │   TimescaleDB (PG17) │                                    │
│         │  raw_klines          │                                    │
│         │  raw_funding         │                                    │
│         │  raw_open_interest   │                                    │
│         │  raw_polymarket      │                                    │
│         │  raw_google_trends   │                                    │
│         └────────┬─────────────┘                                    │
│                  ↓                                                   │
│         ┌──────────────────────┐                                    │
│         │  Feature Pipeline    │                                    │
│         │  68-77 features →    │                                    │
│         │  features (JSONB)    │                                    │
│         └────────┬─────────────┘                                    │
│                  ↓                                                   │
│         ┌──────────────────────┐                                    │
│         │  Modelo ML           │                                    │
│         │  P(BTC sube) ∈ [0,1]│                                    │
│         └────────┬─────────────┘                                    │
│                  ↓                                                   │
│         ┌──────────────────────┐                                    │
│         │  Decision Layer      │                                    │
│         │  edge = P_modelo     │                                    │
│         │       - P_polymarket │                                    │
│         │  → apostar si edge>0 │                                    │
│         └──────────────────────┘                                    │
└─────────────────────────────────────────────────────────────────────┘
```

### 3.4 Decisiones Técnicas Clave

| Decisión | Elección | Razón |
|----------|----------|-------|
| ORM | SQLAlchemy 2.0 + psycopg v3 | Soporte nativo async, mejor rendimiento que psycopg2 |
| Dual ORM | Prisma (web) + SQLAlchemy (ML) | Cada servicio usa su ORM nativo; tablas disjuntas en el mismo DB |
| Scheduler | APScheduler | Más ligero que Celery; no necesitamos cola distribuida |
| State Management | SWR (web) | Polling simple; no necesitamos Redux para este caso de uso |
| Base de datos | TimescaleDB | Extensión de PostgreSQL optimizada para series temporales |
| Modelo principal | LightGBM | Rápido, maneja bien features heterogéneas, feature importance nativa |

---

## 4. Fuentes de Datos

### 4.1 BTC Klines (Fuente Primaria)

- **Origen:** Binance REST API (`GET /api/v3/klines`)
- **Frecuencia:** Cada 5 minutos se capturan velas de 5m y 1h
- **Datos capturados:** OHLCV (Open, High, Low, Close, Volume), taker_buy_volume, num_trades
- **Backfill:** 180-365 días (4,320-8,592 velas horarias)
- **Por qué se pensó útil:** Es la fuente primaria de precio y volumen. Los indicadores técnicos derivados (medias móviles, RSI implícito via returns, volatilidad) son la base del análisis técnico clásico.
- **Resultado:** Features derivadas (buy_sell_divergence, trades_per_minute, volume_ratio_4h) muestran importancia relativa alta dentro del modelo pero **el modelo en conjunto no supera el azar** (accuracy 49.4%, AUC 0.505 en EXP-001). Las señales técnicas estándar están completamente arbitradas.

### 4.2 ETH Klines (Cross-Asset)

- **Origen:** Binance REST API
- **Frecuencia:** Cada 5 minutos
- **Datos capturados:** OHLCV completo para ETH/USDT
- **Genera:** 5 features cross-asset (eth_return_1h/4h/24h, eth_volatility_1h, eth_btc_return_diff_1h)
- **Por qué se pensó útil:** ETH y BTC están altamente correlacionados. Divergencias entre ambos podrían anticipar movimientos.
- **Resultado:** ❌ Importancia marginal en EXP-003. H-010 refutada. La correlación es tan alta que ETH no aporta información nueva.

### 4.3 Datos Macro (S&P 500, Oro, DXY)

- **Origen:** Yahoo Finance vía librería `yfinance`
- **Frecuencia:** Cada ~55 minutos (solo horario de mercado NYSE, L-V 14:30-21:00 UTC)
- **Datos capturados:** OHLCV de futuros ES=F (S&P 500), GC=F (Oro), DX-Y.NYB (Dollar Index)
- **Genera:** 9 features macro (return_1h, return_24h, volatility_24h por cada activo)
- **Por qué se pensó útil:** BTC se ha correlacionado históricamente con el S&P 500 (correlación positiva), el oro (correlación variable) y el dólar (correlación negativa). Movimientos bruscos en estos activos podrían anticipar movimientos en BTC.
- **Resultado:** ❌ Importancia marginal en EXP-003. Problema adicional: los mercados macro solo operan L-V ~7 horas/día, mientras BTC opera 24/7. Las features macro se rellenan con el valor del viernes durante todo el fin de semana (forward-fill), inyectando ruido.

### 4.4 Funding Rates

- **Origen:** Binance Futures API (`GET /fapi/v1/fundingRate`)
- **Frecuencia:** Cambia cada 8 horas (00:00, 08:00, 16:00 UTC), capturado cada 5 min
- **Datos capturados:** Tasa de financiación del contrato perpetuo BTC/USDT
- **Genera:** 6 features (funding_rate, zscore, media móvil, cambio, extremo, acumulado 3 días)
- **Por qué se pensó útil:** El funding rate refleja el apalancamiento del mercado. Cuando es extremadamente positivo (muchos longs) o negativo (muchos shorts), el mercado tiende a revertir por liquidaciones en cascada.
- **Resultado:** ❌ **Importancia = 0 para todas las features** en EXP-002 y EXP-003. H-002 refutada. El ciclo de 8 horas del funding rate es demasiado lento para predecir movimientos de 1 hora.

### 4.5 Open Interest

- **Origen:** Binance Futures API (`GET /fapi/v1/openInterest`)
- **Frecuencia:** Cada 5 minutos
- **Datos capturados:** Número total de contratos abiertos en el perpetuo BTC/USDT
- **Genera:** 4 features (oi_current, oi_change_1h/4h/24h)
- **Por qué se pensó útil:** Cambios bruscos en OI (nuevas posiciones abriéndose) pueden preceder movimientos de precio.
- **Resultado:** ❌ Importancia = 0 en EXP-003. H-004 refutada. El OI agregado no contiene señal predictiva para la dirección horaria. Limitación adicional: el backfill de OI solo cubre ~30 días (restricción de la API de Binance).

### 4.6 Google Trends

- **Origen:** Google Trends vía librería `pytrends`
- **Frecuencia:** Cada ~6 horas, dato con resolución diaria
- **Datos capturados:** Índice de interés relativo (0-100) para la búsqueda "Bitcoin"
- **Genera:** 3 features (gt_interest, media móvil 7 días, z-score)
- **Por qué se pensó útil:** Picos en búsquedas de "Bitcoin" históricamente han correlacionado con movimientos de precio significativos (papers académicos de 2017-2020).
- **Resultado:** ❌ Importancia = 0 en EXP-003. H-007 refutada. **Problema fundamental de granularidad:** un dato diario no puede predecir 24 movimientos horarios distintos. Los papers que encontraban señal operaban en timeframes diarios o semanales, no horarios.

### 4.7 Polymarket

- **Origen:** Polymarket Gamma API (`GET /events`, series_id=10114)
- **Frecuencia:** Cada 5 minutos se capturan todos los contratos activos
- **Datos capturados:** yes_price, no_price, volume, spread, liquidity
- **Genera:** 5 features (pm_market_price, pm_spread, pm_volume_24h, pm_price_momentum, pm_market_vs_naive)
- **Por qué se pensó útil:** El precio de Polymarket es la variable que queremos superar. Cambios en el precio de mercado podrían señalar información que aún no se refleja en el precio spot de BTC.
- **Resultado:** ⏳ Importancia = 0 en EXP-003, pero evaluación **prematura** — solo ~30 días de datos disponibles. Pendiente de re-evaluación cuando se acumulen 60+ días.

### 4.8 Liquidaciones (Fuente Muerta)

- **Origen:** Binance Futures API (`GET /fapi/v1/allForceOrders`) — **RETIRADO**
- **Datos capturados:** Ninguno (endpoint fuera de mantenimiento)
- **Genera:** 3 features teóricas (liq_volume_1h, liq_buy_ratio_1h, liq_count_1h), siempre null
- **Por qué se pensó útil:** Cascadas de liquidaciones agotan el momentum y preceden reversiones. Es una señal contrarian clásica.
- **Resultado:** ⛔ Sin datos. El endpoint fue retirado por Binance durante el desarrollo. Para obtener esta señal se necesitaría un WebSocket stream alternativo.

### Tabla Resumen de Fuentes

| Fuente | Features | Señal Detectada | Estado |
|--------|----------|----------------|--------|
| BTC Klines | 25 | No (arbitrada) | ❌ |
| ETH Klines | 5 | No (marginal) | ❌ |
| Macro (SP500/Oro/DXY) | 9 | No (marginal) | ❌ |
| Funding Rates | 6 | No (importancia 0) | ❌ |
| Open Interest | 4 | No (importancia 0) | ❌ |
| Google Trends | 3 | No (granularidad insuficiente) | ❌ |
| Polymarket | 5 | No evaluable (pocos datos) | ⏳ |
| Liquidaciones | 3 | Sin datos | ⛔ |
| Régimen HMM | 4 | Débil pero consistente | 🧪 |
| Temporal | 10 | No (BTC opera 24/7) | ❌ |
| **Total** | **77** | **Solo 4 features (régimen) con promesa** | |

---

## 5. Feature Engineering

### 5.1 Qué es Feature Engineering y Por Qué Importa

**Feature engineering** es el proceso de transformar datos crudos (precios, volúmenes, timestamps) en variables numéricas que un modelo de machine learning pueda utilizar para hacer predicciones. Es ampliamente considerado el factor más determinante en el éxito o fracaso de un proyecto de ML — más importante que la elección del modelo o el tamaño del dataset.

En el contexto de predicción financiera, las features típicas incluyen:
- **Returns** (retornos logarítmicos): cuánto ha subido o bajado el precio en un período
- **Volatilidad**: cuánto varía el precio en un período (desviación estándar de retornos)
- **Ratios de volumen**: si el volumen actual es inusual comparado con el promedio
- **Presión de compra/venta**: qué proporción del volumen es agresiva (taker buys vs taker sells)
- **Indicadores técnicos**: medias móviles, posición en el rango, cruces de medias

### 5.2 Las 68 Features Originales

El pipeline completo de features se organizó en las siguientes categorías:

**Precio (15 features):**
- Returns: return_1h, return_4h, return_12h, return_24h, return_7d
- Volatilidad: volatility_1h, volatility_4h, volatility_24h, volatility_ratio
- Rango: distance_to_high_24h, distance_to_low_24h, range_position_24h
- Medias móviles: sma_ratio_20, sma_ratio_50, ema_crossover

**Volumen (10 features):**
- Ratios: volume_ratio_1h, volume_ratio_4h, volume_trend
- Presión: buy_sell_ratio, buy_sell_ratio_ma, buy_sell_divergence
- Actividad: trades_per_minute, trades_ratio

**Derivados (10 features):**
- Funding: funding_rate, funding_rate_zscore, funding_rate_ma, funding_rate_change, funding_extreme, funding_cumulative_3d
- Open Interest: oi_current, oi_change_1h, oi_change_4h, oi_change_24h

**Cross-Asset (14 features):**
- ETH: eth_return_1h/4h/24h, eth_volatility_1h, eth_btc_return_diff_1h
- Macro: sp500_return_1h/24h, sp500_volatility_24h, gold_return_1h/24h, gold_volatility_24h, dxy_return_1h/24h, dxy_volatility_24h

**Sentimiento (8 features):**
- Google Trends: gt_interest, gt_interest_ma7, gt_interest_zscore
- Polymarket: pm_market_price, pm_spread, pm_volume_24h, pm_price_momentum, pm_market_vs_naive

**Temporal (10 features):**
- Cíclicas: hour_sin, hour_cos, dow_sin, dow_cos
- Sesiones: is_us_market_hours, is_europe_market_hours, is_asia_market_hours, is_market_open_hour, is_market_close_hour, is_weekend

**Régimen (4 features):**
- HMM 3 estados: regime_low_vol_prob, regime_high_vol_prob, regime_max_prob, regime_transition_prob

### 5.3 Selección hasta las 18 Features Finales

Tras EXP-001 (baseline) y EXP-003 (68 features), quedó claro que el modelo necesitaba un **feature selection agresivo**. Con 68 features y solo 720 muestras de entrenamiento, el ratio features/muestras era 0.094 — peligrosamente alto para un modelo como LightGBM.

En EXP-005 (H-009, Parte A), se seleccionaron **18 features** basándose en tres criterios:

1. **Top 10 de EXP-001 por feature importance:** buy_sell_divergence, trades_per_minute, volume_ratio_4h, distance_to_low_24h, volatility_1h, return_1h, return_12h, volume_ratio_1h, return_4h, buy_sell_ratio

2. **Feature complementaria de EXP-001:** distance_to_high_24h

3. **Señal de régimen de EXP-002:** regime_transition_prob (la feature de régimen con mayor importancia)

4. **Lagged returns de EXP-004:** r_lag_1 a r_lag_6 (los 6 retornos horarios más recientes, basados en la señal de autocorrelación débil detectada)

**Resultado:** El ratio features/muestras bajó a 0.025 (18/720), y el modelo mejoró de 48.8% a 50.9% accuracy y de 0.500 a 0.514 AUC. La feature `regime_transition_prob` emergió como la **#1 en importancia** (6.7%).

### 5.4 Overfitting vs Señal Real

Uno de los aprendizajes más importantes del proyecto es la distinción entre features que el modelo **usa** y features que realmente **aportan señal predictiva**:

- En EXP-007, las 7 features de Order Flow Imbalance tenían importancia del 4-5% cada una (el modelo las usaba activamente), pero añadirlas empeoró el resultado de 52.7% a 51.8% accuracy. El modelo las "usaba" para memorizar ruido, no para capturar señal.

- En EXP-003, con 68 features, el accuracy bajó a 48.8% — peor que el baseline de 49.4% con 32 features. Más variables daban al modelo más oportunidades de encontrar patrones espurios.

Esta es la manifestación de la **maldición de la dimensionalidad**: en espacios de alta dimensión, los datos se vuelven escasos y las distancias entre puntos se uniformizan, haciendo que el modelo no pueda distinguir señal de ruido.

---

## 6. Metodología de Validación

### 6.1 Por Qué Series Temporales Son Diferentes

En problemas de clasificación convencionales (spam vs no-spam, gato vs perro), se puede dividir el dataset aleatoriamente en train/test sin problemas. En series temporales financieras, esto crearía **look-ahead bias** (sesgo de futuro): el modelo vería datos del futuro durante el entrenamiento.

Si entrenamos un modelo con datos de enero y marzo, y lo testeamos con datos de febrero, el modelo ha "visto el futuro" — sabe lo que pasó después del período de test. Esto infla artificialmente las métricas y produce modelos que parecen funcionar en backtesting pero fallan en producción.

### 6.2 Walk-Forward Validation

La solución estándar es la **validación walk-forward** (también llamada "expanding window" o "rolling window"):

```
Datos:  [──────────────────────────────────────────────→ tiempo]

Fold 0: [TRAIN (720h)          ][TEST (168h)]
Fold 1:          [TRAIN (720h)          ][TEST (168h)]
Fold 2:                   [TRAIN (720h)          ][TEST (168h)]
...
Fold N:                                           [TRAIN][TEST]
```

En cada fold:
1. Se entrena el modelo con las últimas 720 horas (30 días) de datos
2. Se predice las siguientes 168 horas (7 días)
3. Se avanza 168 horas y se repite

Los conjuntos de test **nunca se solapan** y siempre están **después** del conjunto de entrenamiento. Esto simula exactamente cómo funcionaría el modelo en producción: entrenado con datos pasados, prediciendo el futuro.

### 6.3 Folds y Su Importancia

El número de **folds** (divisiones) determina cuántas veces evaluamos el modelo en condiciones de mercado diferentes. Más folds = evaluación más robusta pero cada fold individual tiene menos muestras de test.

| Experimento | Datos | Folds | Muestras Test Total | SE (Error Estándar) |
|-------------|-------|-------|---------------------|---------------------|
| EXP-001 | 90 días | 9 | ~1,512 | ~1.3% |
| EXP-002 | 90 días (551) | 1 | 168 | ~3.9% |
| EXP-003 | 180 días | 10 | ~1,680 | ~1.2% |
| EXP-004 | 180 días | 23 | ~3,864 | ~0.8% |
| EXP-005/006 | 180 días | 22 | ~3,696 | ~0.8% |
| EXP-007 | 180 días | 22 | ~3,696 | ~0.8% |
| **EXP-008** | **365 días** | **49** | **~8,232** | **~0.55%** |

EXP-002 con solo 1 fold es esencialmente inútil estadísticamente — un solo resultado de 168 muestras tiene un error estándar de ~3.9%, haciendo imposible distinguir un modelo del 50% de uno del 54%.

### 6.4 El Problema del Look-Ahead Bias

Más allá de la división temporal, se cuidaron otras formas de data leakage:
- **Normalización:** El `RobustScaler` se reajusta en cada fold usando solo datos de entrenamiento
- **Régimen HMM:** Se entrena el HMM solo con datos del período de entrenamiento
- **Target:** El target `1 if close[t+1] >= close[t]` usa el cierre de la **hora siguiente**, que no está disponible al momento de la predicción en producción

### 6.5 AUC como Métrica Clave

El **AUC** (Area Under the ROC Curve, Área Bajo la Curva ROC) mide la capacidad del modelo para **discriminar** entre las clases positiva y negativa. A diferencia de la accuracy (que depende del umbral de decisión), el AUC evalúa el ranking de las probabilidades predichas.

**Interpretación práctica:**

| AUC | Significado | Implicación para Trading |
|-----|-----------|--------------------------|
| 0.50 | Azar puro (coin flip) | Sin valor alguno |
| 0.52 | Marginalmente mejor que azar | Probablemente ruido estadístico |
| 0.55 | Señal débil pero real | Posible edge con Kelly conservador |
| 0.60 | Señal moderada | Edge tradeable con buen tamaño de posición |
| 0.65 | Señal fuerte | Edge significativo, raro en crypto |

En el proyecto, se establecieron umbrales mínimos de **53% accuracy** y **0.55 AUC** para considerar una señal como potencialmente tradeable. Ningún experimento alcanzó estos umbrales.

---

## 7. Experimentos — Detalle Completo

### EXP-001 — Baseline LightGBM con Indicadores Técnicos

- **Fecha:** 2026-02-19
- **Hipótesis:** H-000 — Los indicadores técnicos estándar predicen la dirección de BTC a 1 hora

**Motivación:** Antes de buscar fuentes de datos exóticas, establecer si las señales más básicas y ampliamente disponibles — precio, volumen, medias móviles, volatilidad — contienen poder predictivo.

**Setup técnico:**
- Modelo: LightGBM (GradientBoostPredictor) con parámetros por defecto
- Features: 32 (de 40 posibles, 8 descartadas por nulls: funding_rate, pm_*, return_7d)
- Datos: 1,992 muestras etiquetadas, BTCUSDT 1h, ~90 días (2025-11-21 → 2026-02-19)
- Validación: Walk-forward, 9 folds (720 train / 168 test / 168 step)
- Target: 49.2% up / 50.8% down

**Resultados:**

| Métrica | Valor |
|---------|-------|
| Accuracy | 49.4% |
| ROC-AUC | 0.505 |
| Brier Score | 0.293 |
| Log Loss | 0.806 |

**Feature importance (top 5):** buy_sell_divergence, trades_per_minute, volume_ratio_4h, distance_to_low_24h, volatility_1h

**Features con importancia ~0:** is_weekend, is_market_close_hour, is_europe_market_hours, is_us_market_hours, is_market_open_hour, is_asia_market_hours

**Análisis:** El modelo es **estadísticamente indistinguible de un coin flip**. 49.4% accuracy con un baseline de 50.8% significa que el modelo ni siquiera alcanza la estrategia trivial de "siempre predecir la clase mayoritaria". El AUC de 0.505 confirma que las probabilidades predichas no tienen ninguna capacidad discriminativa.

Es notable que las features temporales (hora del día, día de la semana, sesiones de mercado) tienen importancia cercana a cero. Esto confirma que BTC, al operar 24/7, no exhibe los patrones temporales típicos de las acciones (efecto apertura, cierre, fin de semana).

**Conclusión:** ❌ H-000 refutada. Los indicadores técnicos estándar están completamente arbitrados en BTC 1h.

**Aprendizaje para el siguiente experimento:** Probar features con información estructural más profunda — régimen de mercado (H-001) y derivados (H-002).

---

### EXP-002 — Régimen HMM + Funding Rate Divergence

- **Fecha:** 2026-02-20
- **Hipótesis:** H-001 (régimen de mercado HMM) + H-002 (funding rate divergence)

**Motivación:** Si un modelo único promedia dinámicas opuestas (momentum en bull market, reversión en bear market), separar el contexto con un detector de régimen debería mejorar las predicciones. Además, los funding rates extremos en derivados preceden históricamente las reversiones por liquidaciones.

**Setup técnico:**
- Modelo: LightGBM con parámetros por defecto
- Features nuevas H-001: regime_low_vol_prob, regime_high_vol_prob, regime_max_prob, regime_transition_prob (HMM 3 estados, covariance_type=diag)
- Features nuevas H-002: funding_rate_ma, funding_rate_change, funding_extreme, funding_cumulative_3d
- Datos: 551 muestras (reducción drástica vs EXP-001 por re-backfill más estricto)
- Validación: Walk-forward, **1 fold** (336 train / 168 test)
- Target: 45.7% up / 54.3% down

**Resultados:**

| Métrica | EXP-002 | EXP-001 |
|---------|---------|---------|
| Accuracy | 43.5% | 49.4% |
| ROC-AUC | 0.421 | 0.505 |
| Brier Score | 0.329 | 0.293 |
| Log Loss | 0.910 | 0.806 |

**Análisis:** Los resultados son **peor que el azar** (AUC 0.421 < 0.5), pero esto es engañoso. Con solo 1 fold y 168 muestras de test, el error estándar es ~3.9% — los resultados son esencialmente ruido.

Lo interesante está en el **feature importance**: `regime_transition_prob` se ubicó en el **#5** en importancia, mientras que **todas las features de funding** tuvieron importancia = 0. Esto sugiere que el régimen HMM aporta algo, pero el funding rate no.

**Problemas metodológicos graves:**
- Solo 1 fold → resultados completamente ruidosos
- 47 features / 336 muestras = ratio 0.14 → overfitting extremo
- El cambio en el dataset (551 vs 1,992 muestras) hace la comparación inválida

**Conclusión:**
- H-001 (Régimen): ⏳ Inconclusa — señal prometedora pero datos insuficientes
- H-002 (Funding): ❌ Refutada — importancia 0 para todas las features

**Aprendizaje:** Nunca evaluar con 1 fold. Se necesitan >2,000 muestras con features completas para una validación robusta.

---

### EXP-003 — Full Feature Set (68 Features, 180 Días)

- **Fecha:** 2026-02-20
- **Hipótesis:** H-004 (Open Interest), H-007 (Google Trends), H-010 (Cross-asset ETH/macro)

**Motivación:** Con un backfill ampliado a 180 días y 2,017 muestras, evaluar tres nuevas familias de features simultáneamente: derivados (OI), sentimiento (Trends) y activos correlacionados (ETH, S&P 500, oro, DXY).

**Setup técnico:**
- Modelo: LightGBM con parámetros por defecto
- Features: 68 (tras descartar 4 por nulls)
- Datos: 2,017 muestras, 180 días
- Validación: Walk-forward, 10 folds (720 train / 168 test / 168 step)
- Target: 49.4% up / 50.6% down

**Resultados:**

| Fold | Accuracy | ROC-AUC |
|------|----------|---------|
| 0 | 50.6% | 0.516 |
| 1 | 51.8% | 0.553 |
| 2 | 46.4% | 0.454 |
| 3 | 46.4% | 0.517 |
| 4 | 51.2% | 0.546 |
| 5 | 46.4% | 0.492 |
| 6 | **54.8%** | 0.542 |
| 7 | 50.6% | 0.501 |
| 8 | 44.0% | 0.435 |
| 9 | 45.8% | 0.461 |
| **Promedio** | **48.8%** | **0.500** |

**Análisis:** El resultado promedio es **exactamente azar** (AUC 0.500), pero con **altísima varianza entre folds** — desde 44.0% hasta 54.8%. Esta varianza es la señal de alarma clásica de overfitting: el modelo encuentra patrones espurios diferentes en cada fold.

Las features nuevas: OI (importancia 0), Google Trends (importancia 0), cross-asset (importancia marginal). El modelo empeoró respecto al baseline de 32 features (48.8% vs 49.4%).

**Conclusión:**
- H-004 (OI): ❌ Refutada
- H-007 (Google Trends): ❌ Refutada
- H-010 (Cross-asset): ❌ Refutada

**Aprendizaje crucial:** Más features = peor modelo. El ratio 68/720 = 0.094 es demasiado alto. Se necesita feature selection agresivo antes de seguir añadiendo variables.

---

### EXP-004 — Autocorrelación de Retornos Horarios

- **Fecha:** 2026-02-22
- **Hipótesis:** H-011 — Los últimos N retornos horarios contienen señal para predecir la dirección de la hora siguiente

**Motivación:** Alejarse completamente de los indicadores técnicos derivados y probar la señal más pura posible: ¿los retornos recientes predicen el siguiente retorno? Esto testea directamente la autocorrelación (dependencia temporal) de la serie de precios.

#### Run Original (21 días — 506 klines)

**Setup:** LogReg + LightGBM × 5 ventanas (N=6,12,24,48,72), 5 folds
**Resultado:** Mejor: LogReg N=24 → 52.3% accuracy, 0.526 AUC. Pero baseline majority-class = 54.7% (target imbalanceado 45/55), así que 52.3% es **peor que siempre decir "down"**.
**Conclusión temporal:** ❌ H-011 refutada.

#### Re-run con 180 Días (4,320 klines)

**Motivación del re-run:** El run original tenía solo 506 muestras con target imbalanceado. Con el backfill extendido a 180 días (4,320 klines), el target se balancea naturalmente a 50/50, permitiendo una evaluación justa.

**Setup técnico:**
- Input: vector flat de N retornos horarios `[r_{t-N}, ..., r_{t-1}]`, sin ninguna otra feature
- Modelos: LogReg (con StandardScaler) + LightGBM
- Datos: 4,320 klines, 180 días, target 49.9%/50.1%
- Validación: Walk-forward, **23 folds** (720 train / 168 test)

**Resultados:**

| Ventana | LogReg Acc | LogReg AUC | LightGBM Acc | LightGBM AUC |
|---------|-----------|-----------|-------------|-------------|
| N=6 | **52.2%** | **0.531** | 51.4% | 0.510 |
| N=12 | 51.8% | 0.525 | 50.1% | 0.508 |
| N=24 | 51.2% | 0.518 | 51.0% | 0.507 |
| N=48 | 50.5% | 0.510 | 50.7% | 0.511 |
| N=72 | 50.6% | 0.509 | 50.6% | 0.506 |

**Observaciones clave:**
1. **LogReg supera a LightGBM en todas las ventanas** → la señal es fundamentalmente **lineal**
2. **N=6 es óptima** → si hay autocorrelación, está concentrada en las últimas ~6 horas
3. **AUC 0.531** → señal débil pero consistente a través de 23 folds
4. **Brier de LogReg (0.25) << LightGBM (0.31)** → LogReg calibra mucho mejor
5. **52.2% vs 50.1% baseline = +2.1pp** → ~2.6 errores estándar → marginalmente significativo

**Importancia de features LightGBM (N=6):** Distribuida uniformemente (15.8%-18.1%) entre todos los lags — no hay un retardo dominante.

**Conclusión:** H-011 ⏳ Inconclusa (mejora respecto a la refutación del run original). Existe una señal débil de autocorrelación lineal, pero es insuficiente sola para trading.

**Aprendizaje:** La cantidad de datos cambia fundamentalmente los resultados. Con 21 días y target imbalanceado, la señal era invisible. Con 180 días y target balanceado, emerge. También: si LogReg > LightGBM, un LSTM no aportaría nada (la no-linealidad no es el problema).

---

### EXP-005 — Feature Selection Agresivo (H-009 Parte A)

- **Fecha:** 2026-02-22
- **Hipótesis:** H-009 — Reducir de 68 a 18 features mejora el modelo

**Motivación:** EXP-003 demostró que 68 features destruyen el modelo por overfitting. Seleccionar solo las features con señal demostrada debería mejorar el ratio señal/ruido.

**Setup técnico:**
- Features: 18 seleccionadas (12 del pipeline + 6 lagged returns)
- Datos: 4,146 muestras, 180 días
- Validación: 22 folds
- Target: 50.0% / 50.0% perfectamente balanceado
- Ratio features/muestras: 18/720 = 0.025 (vs 0.094 en EXP-003)

**Resultados:**

| Modelo | Accuracy | ROC-AUC | Brier |
|--------|----------|---------|-------|
| LogReg | **50.9%** | **0.514** | **0.259** |
| LightGBM | 50.8% | 0.508 | 0.295 |
| EXP-003 (68 features) | 48.8% | 0.500 | 0.295 |

**Feature importance:** `regime_transition_prob` es la #1 con 6.7%, seguida por r_lag_6 (6.6%), r_lag_5 (6.5%), trades_per_minute (6.3%). Importancia uniformemente distribuida.

**Conclusión:** Feature selection mejora +2.1pp accuracy y +0.014 AUC sobre el baseline de 68 features. Pero la mejora es marginal — no cruza los umbrales de 53% accuracy o 0.55 AUC.

**Aprendizaje:** `regime_transition_prob` como feature #1 valida la hipótesis H-001 (régimen HMM). Los lagged returns se integran exitosamente como complemento.

---

### EXP-006 — Ventana de Entrenamiento Corta (H-009 Parte B)

- **Fecha:** 2026-02-22
- **Hipótesis:** H-009 — Una ventana de entrenamiento de 240h (~10 días) captura mejor el régimen actual que 720h (~30 días)

**Motivación:** Los mercados de crypto cambian rápido. Si el modelo entrena con 30 días de datos, puede estar aprendiendo dinámicas obsoletas. Con solo 10 días, debería adaptarse mejor al régimen actual.

**Resultados:**

| Modelo | Ventana | Accuracy | ROC-AUC | Brier |
|--------|---------|----------|---------|-------|
| LogReg | 240h | 51.1% | 0.512 | 0.273 |
| **LightGBM** | **240h** | **52.7%** | **0.528** | 0.311 |
| LogReg | 720h | 50.9% | 0.514 | 0.259 |
| LightGBM | 720h | 50.8% | 0.508 | 0.295 |

**Análisis:** LightGBM mejora significativamente con ventana corta: **+1.9pp accuracy** (52.7% vs 50.8%) y **+0.020 AUC** (0.528 vs 0.508). LogReg permanece estable, lo cual tiene sentido — un modelo lineal es menos sensible a cambios de régimen.

El trade-off es la calibración: la ventana corta produce un Brier Score peor (0.311 vs 0.295), indicando que las probabilidades son menos confiables aunque las predicciones binarias sean mejores.

**52.7% accuracy fue el mejor resultado de todo el proyecto** en ese momento.

**Conclusión:** H-009 parcialmente confirmada. Pero aún no cruza el umbral de 53% accuracy.

---

### EXP-007 — Order Flow Imbalance (H-003)

- **Fecha:** 2026-02-22
- **Hipótesis:** H-003 — El desequilibrio entre compras y ventas agresivas en ventanas cortas (5-30 min) predice la dirección de BTC a 1h

**Motivación:** A diferencia de los indicadores técnicos derivados, el order flow imbalance mide **presión real de mercado** — la diferencia entre taker buys y taker sells. En mercados menos líquidos o con market makers lentos, esta presión anticipa movimientos de precio.

**Setup técnico:**
- 7 features nuevas: ofi_5m, ofi_15m, ofi_30m, ofi_60m, ofi_momentum, ofi_extreme, volume_spike
- Calculadas desde 51,852 velas de 5 minutos (taker_buy_volume / total_volume)
- Tres configuraciones: Pipeline 18 (baseline), Combinadas 25, OFI solas (7)

**Resultados:**

| Config | Modelo | Accuracy | ROC-AUC |
|--------|--------|----------|---------|
| Pipeline 18 (baseline) | LightGBM | **52.7%** | **0.528** |
| Combinadas 25 (18+7 OFI) | LightGBM | 51.8% | 0.517 |
| OFI solas (7) | LightGBM | 50.0% | 0.503 |
| OFI solas (7) | LogReg | 51.1% | 0.512 |

**Análisis:** Añadir las 7 features OFI **empeoró** el modelo de 52.7% a 51.8%. Las features OFI solas producen un coin flip exacto (50.0% con LightGBM). Las features son activas en el modelo (4-5% importancia cada una) pero no aportan información predictiva nueva.

La interpretación es que el taker buy/sell ratio refleja **presión pasada** del mercado. En crypto, donde el order flow se incorpora instantáneamente al precio, esta presión ya está reflejada en el precio para cuando la vela horaria cierra.

**Conclusión:** ❌ H-003 refutada. El order flow imbalance no predice BTC 1h.

---

### EXP-008 — Re-run con 365 Días de Datos (El Experimento Definitivo)

- **Fecha:** 2026-02-22
- **Hipótesis:** H-009 — Más datos (365d vs 180d) validan o invalidan la señal del mejor modelo

**Motivación:** EXP-006 produjo el mejor resultado del proyecto (52.7% accuracy, 0.528 AUC con LightGBM 240h). Pero ¿es señal real o ruido estadístico? Con el backfill extendido a 365 días (~8,500 muestras, 49 folds), se puede resolver esta pregunta con mayor certeza estadística.

**Setup técnico:**
- Las mismas 18 features y los mismos modelos que EXP-006
- Datos: **8,585 muestras**, 358 días
- Validación: 49 folds (más del doble que EXP-006)
- Target: 50.1% up / 49.9% down
- Muestras de test totales: ~8,232 (SE ≈ 0.55% — alta precisión estadística)

**Resultados:**

| Modelo | Ventana | EXP-008 Acc | EXP-006 Acc | Delta |
|--------|---------|-------------|-------------|-------|
| LogReg | 240h | 50.8% | 51.1% | -0.3pp |
| **LightGBM** | **240h** | **50.7%** | **52.7%** | **-2.0pp** |
| LogReg | 720h | 50.6% | 50.9% | -0.3pp |
| LightGBM | 720h | 49.9% | 50.8% | -0.9pp |

| Modelo | Ventana | EXP-008 AUC | EXP-006 AUC | Delta |
|--------|---------|-------------|-------------|-------|
| LogReg | 240h | 0.511 | 0.512 | -0.001 |
| **LightGBM** | **240h** | **0.513** | **0.528** | **-0.015** |
| LogReg | 720h | 0.511 | 0.514 | -0.003 |
| LightGBM | 720h | 0.501 | 0.508 | -0.007 |

**Análisis — este es el resultado más importante de toda la investigación:**

1. **Todos los modelos empeoran con más datos.** No mejoran, no se estabilizan — empeoran. Esto es la prueba más clara de que la "señal" anterior era ruido.

2. **LightGBM 720h converge a exactamente azar:** 49.9% accuracy, 0.501 AUC. Es un coin flip perfecto.

3. **LightGBM 240h cae de 52.7% a 50.7%:** Los +2.7 errores estándar que lo separaban del azar con 22 folds se convierten en ~1.3 SE con 49 folds — no significativo.

4. **LogReg es más estable:** Cae solo -0.3pp (vs -2.0pp de LightGBM), confirmando que LightGBM overfittea más con muestras pequeñas.

5. **La ventana corta (240h) ya no ayuda:** Con 180d daba +1.9pp, con 365d solo da +0.8pp — el efecto se desvanece.

**Conclusión:** La señal de 52.7% de EXP-006 era **ruido estadístico** que no sobrevive con el doble de datos. Las 18 features seleccionadas — incluyendo indicadores técnicos, lagged returns y régimen HMM — **no contienen señal predictiva** para la dirección horaria de BTC.

---

## 8. Progresión del Conocimiento

### 8.1 Narrativa Cronológica

La investigación de autoMarket puede contarse como una historia de **expectativas gradualmente descartadas**, donde cada experimento eliminó una hipótesis y afinó la comprensión del problema.

**Día 1 (19 feb) — La línea base decepciona:** EXP-001 establece que 32 indicadores técnicos estándar son inútiles para predecir BTC a 1h (49.4% accuracy). Primera sorpresa: las features temporales (hora, día, sesiones de mercado) tienen importancia cero — BTC no respeta horarios.

**Día 2 (20 feb) — Régimen prometedor, funding descartado:** EXP-002 introduce el HMM y el funding rate. El funding rate se descarta inmediatamente (importancia 0), pero el régimen muestra señal — `regime_transition_prob` se ubica en el #5. Sin embargo, el experimento tiene solo 1 fold y es metodológicamente débil. El mismo día, EXP-003 lanza el "ataque masivo" con 68 features. El resultado es peor que el baseline (48.8% vs 49.4%), enseñando la lección más valiosa del proyecto: **más features = peor modelo**.

**Día 3 (22 feb) — Explosión de experimentos:** Se ejecutan 5 experimentos en un solo día.

- **EXP-004** testea la autocorrelación pura. El run original con 21 días la refuta, pero el re-run con 180 días revela una señal débil (AUC 0.531) concentrada en las últimas 6 horas. LogReg supera a LightGBM, indicando que la señal es lineal.

- **EXP-005** reduce de 68 a 18 features. Mejora: +2.1pp accuracy. `regime_transition_prob` emerge como feature #1.

- **EXP-006** reduce la ventana de entrenamiento de 720h a 240h. LightGBM salta a **52.7%** — el récord del proyecto. Momento de optimismo cauteloso.

- **EXP-007** prueba order flow imbalance. Las 7 features OFI no aportan nada — de hecho, empeoran el modelo.

- **EXP-008** es la prueba de fuego: 365 días, 49 folds. El resultado de 52.7% cae a 50.7%. **La señal era ruido.** La investigación cierra el ciclo de hipótesis basadas en indicadores técnicos.

### 8.2 Hipótesis: Quién Sobrevivió

| Hipótesis | Descripción | Estado Final | EXP |
|-----------|-------------|-------------|-----|
| H-000 | Indicadores técnicos estándar | ❌ Refutada | 001 |
| H-001 | Régimen de mercado (HMM) | 🧪 Única señal contribuyente | 002, 005 |
| H-002 | Funding rate divergence | ❌ Refutada | 002 |
| H-003 | Order flow imbalance | ❌ Refutada | 007 |
| H-004 | Open interest changes | ❌ Refutada | 003 |
| H-005 | Liquidaciones como señal contraria | ⏳ Sin datos | — |
| H-006 | Volatilidad implícita (Deribit) | ⏳ No implementada | — |
| H-007 | Google Trends | ❌ Refutada | 003 |
| H-008 | Ensemble de modelos | ⏳ No probada | — |
| H-009 | Feature selection + ventana corta | ❌ Debilitada por EXP-008 | 005, 006, 008 |
| H-010 | Cross-asset (ETH, macro) | ❌ Refutada | 003 |
| H-011 | Autocorrelación de retornos | ⏳ Inconclusa (señal débil) | 004 |

### 8.3 El Momento Clave: EXP-008

El descubrimiento más importante del proyecto fue paradójicamente un **resultado negativo**. Cuando EXP-006 produjo 52.7% de accuracy, existía la tentación de aceptarlo como señal real y avanzar al paper trading. EXP-008, al duplicar los datos, demostró que esos +2.7pp eran artefactos estadísticos.

Esto ilustra un principio fundamental en ML financiero: **una señal que no mejora con más datos no es una señal real**. Si el modelo estuviera capturando un patrón genuino, más datos deberían estabilizar o mejorar el resultado, no degradarlo.

### 8.4 Tabla Resumen de Todos los Experimentos

| EXP | Fecha | Hipótesis | Features | Datos | Folds | Mejor Acc | Mejor AUC | Resultado |
|-----|-------|-----------|----------|-------|-------|-----------|-----------|-----------|
| 001 | 02-19 | H-000 | 32 técnicas | 1,992 (90d) | 9 | 49.4% | 0.505 | ❌ Azar |
| 002 | 02-20 | H-001, H-002 | 47 (+ régimen, funding) | 551 (90d) | 1 | 43.5% | 0.421 | ⚠️ Metodología débil |
| 003 | 02-20 | H-004, H-007, H-010 | 68 (todas) | 2,017 (180d) | 10 | 48.8% | 0.500 | ❌ Overfitting |
| 004 | 02-22 | H-011 | 6-72 (retornos puros) | 4,320 (180d) | 23 | 52.2% | 0.531 | ⏳ Señal débil |
| 005 | 02-22 | H-009A | 18 (seleccionadas) | 4,146 (180d) | 22 | 50.9% | 0.514 | Mejora marginal |
| 006 | 02-22 | H-009B | 18, ventana 240h | 4,146 (180d) | 22 | **52.7%** | **0.528** | Mejor resultado* |
| 007 | 02-22 | H-003 | 25 (18+7 OFI) | 4,146 (180d) | 22 | 52.7%† | 0.528† | ❌ OFI sin señal |
| 008 | 02-22 | H-009 | 18, 240h | 8,585 (365d) | 49 | 50.8% | 0.513 | ❌ Era ruido |

*Mejor resultado absoluto, pero invalidado por EXP-008.
†Reproducción del baseline de EXP-006 (las features OFI empeoran el resultado).

---

## 9. Hallazgos Fundamentales

### 9.1 Los Indicadores Técnicos Clásicos Están Completamente Arbitrados

De las 77 features evaluadas, las derivadas de indicadores técnicos clásicos (returns, volatilidad, medias móviles, volumen, RSI implícito) tienen **cero poder predictivo** para BTC a 1h. Esto es consistente con la hipótesis de mercado eficiente: si cientos de miles de traders y bots utilizan estos mismos indicadores, cualquier señal predictiva se elimina por arbitraje casi instantáneo.

### 9.2 La Señal de Autocorrelación Débil

El hallazgo más matizado es la autocorrelación débil de corto plazo detectada en EXP-004: LogReg con los últimos 6 retornos horarios alcanza AUC 0.531 con 23 folds sobre 180 días. Esta señal:
- Es **lineal** (LogReg > LightGBM)
- Se concentra en **~6 horas**
- Es estadísticamente **marginalmente significativa** (p ≈ 0.01, Bonferroni p ≈ 0.10)
- Es **insuficiente** por sí sola para trading (necesitaría AUC ≥ 0.55)

Sin embargo, podría tener valor como feature **complementaria** en un modelo futuro que incluya fuentes de datos no exploradas.

### 9.3 El Régimen HMM como Única Señal Consistente

La probabilidad de transición de régimen HMM (`regime_transition_prob`) es la **única feature que consistentemente aparece con importancia no-cero** a través de múltiples experimentos (EXP-002: #5, EXP-005: #1 con 6.7%). Esto sugiere que el **contexto de mercado** (alta vs baja volatilidad, tendencial vs rango) es información genuinamente relevante, aunque por sí sola insuficiente para predicción.

### 9.4 Más Features = Peor Modelo

Uno de los hallazgos más contra-intuitivos: pasar de 32 features (EXP-001: 49.4%) a 68 features (EXP-003: 48.8%) empeoró el resultado. Y añadir 7 features OFI al set de 18 (EXP-007: 51.8% vs 52.7%) también empeoró. La **maldición de la dimensionalidad** es real: cada feature añadida que no contiene señal genuina le da al modelo más oportunidades de memorizar ruido.

### 9.5 La Ventana de Entrenamiento Importa para LightGBM (pero No Tanto como Parecía)

EXP-006 mostró que reducir la ventana de entrenamiento de 720h a 240h mejoraba LightGBM en +1.9pp. La interpretación era que el modelo se adaptaba mejor a regímenes cambiantes. Pero EXP-008 demostró que este efecto se desvanece con más datos (+0.8pp con 365d), sugiriendo que la mejora original era en parte un artefacto del dataset limitado.

### 9.6 El Problema Estadístico: Cuántos Datos Se Necesitan

Para distinguir una señal del 52% de un coin flip con 95% de confianza, se necesitan:

```
n = (z / (p - 0.5))^2 × p × (1-p) ≈ (1.96 / 0.02)^2 × 0.25 ≈ 2,401 muestras de test
```

Con 168 muestras por fold, esto requiere al menos **14-15 folds**. EXP-002 con 1 fold era esencialmente inútil. EXP-008 con 49 folds y 8,232 muestras de test es la evaluación más robusta, y confirma que la señal no existe.

---

## 10. Hipótesis Pendientes y Líneas de Investigación Futuras

### a) Datos On-Chain (Flujos de Wallets, Exchange Inflows)

**Qué es:** Los datos on-chain provienen directamente de la blockchain de Bitcoin. Incluyen el flujo de BTC hacia y desde exchanges (exchange inflows/outflows), movimientos de wallets grandes ("ballenas"), fees de transacción, y hash rate.

**Por qué podría tener señal:** A diferencia de los indicadores técnicos (que se derivan del precio, información ya pública), los datos on-chain reflejan **acciones reales** de participantes del mercado. Cuando una ballena mueve BTC a un exchange, suele ser para vender. Estas acciones ocurren **antes** del impacto en precio y no están completamente arbitradas por bots.

**Cómo implementarla:** APIs como Glassnode, CryptoQuant, o IntoTheBlock ofrecen datos on-chain en tiempo real o con delay mínimo. Features candidatas: exchange_net_flow_1h, whale_transaction_count, miner_reserve_change.

**Dificultad:** Media-alta. Requiere suscripción paga a proveedores de datos. La granularidad horaria está disponible, pero la latencia puede ser un problema.

### b) Sentiment en Tiempo Real

**Qué es:** Análisis de sentimiento del mercado a partir de fuentes en tiempo real como Twitter/X, Reddit, noticias cripto, y el Fear & Greed Index.

**Por qué podría tener señal:** A diferencia de Google Trends (diario, refutado en H-007), el sentimiento en tiempo real puede capturar reacciones inmediatas a eventos. Un tweet de una figura influyente o una noticia de regulación puede mover BTC en minutos.

**Cómo implementarla:** Fear & Greed Index (alternative.me, gratuito, diario). Twitter/X API para análisis de sentimiento con NLP. LunarCrush o Santiment para sentiment scores cripto-específicos.

**Dificultad:** Media. El Fear & Greed Index es fácil de integrar pero es diario. Twitter/X requiere procesamiento NLP y tiene costos de API significativos.

### c) Volatilidad Implícita de Opciones (Deribit)

**Qué es:** La volatilidad implícita (IV) se deriva de los precios de opciones de BTC en exchanges como Deribit. Representa la expectativa del mercado sobre la volatilidad futura.

**Por qué podría tener señal:** La IV suele "liderar" a la volatilidad realizada. Un aumento brusco en IV indica que el mercado de opciones anticipa un movimiento grande (sin indicar dirección). Combinado con sesgo put/call (skew), podría indicar dirección.

**Cómo implementarla:** API de Deribit (pública para market data). Features: iv_atm_1d, iv_skew_25delta, iv_term_structure, iv_change_1h.

**Dificultad:** Alta. Requiere conocimiento de opciones para interpretar correctamente la estructura de volatilidad. Los datos tienen peculiaridades (expiración, moneyness).

### d) Granularidad Diferente

**Qué es:** En lugar de predecir BTC a 1 hora, probar con timeframes de 5 minutos (más ruido pero más oportunidades) o 4 horas (menos ruido, más posibilidad de señal).

**Por qué podría tener señal:** Es posible que la predicción horaria sea un "punto ciego" — demasiado corta para capturar tendencias (que funcionan en 4h+) y demasiado larga para capturar microestructura (que funciona en minutos). Un cambio de timeframe podría revelar señales no visibles a 1h.

**Cómo implementarla:** Los datos ya se capturan a 5 minutos. Solo requiere modificar el target y el pipeline de features.

**Dificultad:** Baja. Es principalmente un cambio de configuración, no de arquitectura.

### e) Predicción Condicional por Régimen

**Qué es:** En lugar de predecir siempre, solo operar cuando el modelo detecta un régimen de alta confianza. Por ejemplo, solo apostar en Polymarket cuando el HMM indica un régimen de alta volatilidad Y el modelo tiene alta certeza.

**Por qué podría tener señal:** Muchos modelos financieros exitosos funcionan con **filtros**: no operan todo el tiempo, sino solo cuando las condiciones son favorables. La señal de régimen HMM (la única con importancia consistente) podría servir como filtro para limitar las operaciones a períodos donde el modelo tiene ventaja.

**Cómo implementarla:** Entrenar modelos separados para cada régimen HMM. Solo operar cuando: (1) la confianza del régimen es alta, (2) el modelo específico del régimen tiene edge, (3) la incertidumbre es baja.

**Dificultad:** Media. Requiere suficientes datos en cada régimen para entrenar modelos independientes.

### f) Polymarket como Señal

**Qué es:** Usar el historial de precios de Polymarket (cuando haya suficientes datos) como feature. ¿El movimiento del precio de mercado en los primeros 30 minutos de una hora predice el resultado final?

**Por qué podría tener señal:** Polymarket agrega la información de todos los participantes del mercado. Movimientos de precio en los contratos pueden reflejar "información temprana" que aún no está en el spot.

**Cómo implementarla:** Requiere al menos 60+ días de datos de Polymarket con alta frecuencia (cada 5 min). Features: pm_price_change_first_30m, pm_volume_spike, pm_spread_change.

**Dificultad:** Baja (los datos ya se capturan). Pero necesita tiempo para acumular historial.

### g) Long/Short Ratio de Binance

**Qué es:** El ratio entre posiciones largas y cortas en el perpetuo BTC/USDT de Binance, disponible vía API pública (`GET /futures/data/globalLongShortAccountRatio`).

**Por qué podría tener señal:** Posicionamiento extremo (muchos longs o muchos shorts) precede históricamente reversiones. A diferencia del funding rate (que se actualiza cada 8h), el long/short ratio cambia continuamente.

**Cómo implementarla:** API pública de Binance, sin autenticación. Features: ls_ratio, ls_ratio_zscore, ls_ratio_change_1h, ls_extreme.

**Dificultad:** Baja. Implementación directa, datos accesibles.

### h) Redes Neuronales y Modelos de Secuencia

**Qué es:** LSTM (Long Short-Term Memory), GRU (Gated Recurrent Unit), o Transformers para capturar patrones secuenciales complejos en series temporales.

**Por qué podría tener señal:** Estos modelos pueden capturar dependencias no-lineales a largo plazo que LogReg y LightGBM no pueden. Papers académicos muestran buenos resultados con LSTM para predicción de precios (aunque típicamente en timeframes más largos).

**Cuándo tendría sentido:** Solo si se identifican features con señal no-lineal (actualmente, la señal detectada es lineal — LogReg > LightGBM). Implementar LSTM sin señal en las features sería sofisticar el overfitting. Tendría sentido si: (1) se encuentran nuevas fuentes de datos con relaciones no-lineales, o (2) se trabaja con datos de alta frecuencia (ticks) donde la microestructura es inherentemente no-lineal.

**Dificultad:** Alta. Requiere PyTorch/TensorFlow, tuning extensivo de hiperparámetros, y significativamente más datos para evitar overfitting.

### i) Ensemble de Señales Heterogéneas

**Qué es:** Combinar predicciones de múltiples modelos independientes que usan fuentes de datos diferentes (no features diferentes del mismo dataset).

**Por qué podría tener señal:** Un ensemble es efectivo cuando los modelos individuales son **independientes y mejores que el azar**. Si un modelo basado en on-chain data tiene 52% accuracy y otro basado en sentiment tiene 52%, su combinación puede alcanzar 54%+ si los errores no están correlacionados.

**Cómo implementarla:** Weighted voting con pesos calibrados por AUC histórico. Stacking (meta-modelo que aprende a combinar predicciones).

**Dificultad:** Media-alta. Requiere primero tener modelos individuales con señal real. Sin señal en los componentes, un ensemble es un ensemble de ruido.

---

## 11. Reflexión sobre la Eficiencia del Mercado

### 11.1 La Teoría

La **Hipótesis del Mercado Eficiente** (EMH), formulada por Eugene Fama en los años 60, tiene tres formas:

- **Forma débil:** Los precios reflejan toda la información de precios pasados. → No se puede ganar con análisis técnico.
- **Forma semi-fuerte:** Los precios reflejan toda la información pública. → No se puede ganar con análisis fundamental público.
- **Forma fuerte:** Los precios reflejan toda la información, incluyendo información privilegiada. → Nadie puede ganar.

La mayoría de los economistas acepta la forma débil y la semi-fuerte como aproximaciones razonables para mercados líquidos.

### 11.2 BTC: ¿Un Caso Especial?

Existen argumentos para pensar que el mercado de BTC podría ser **menos eficiente** que los mercados de acciones tradicionales:

**Argumentos a favor de ineficiencia:**
- Los participantes son más heterogéneos (retail dominante vs institucional)
- No hay cierre de mercado — los gaps de información se acumulan 24/7
- Los derivados son menos maduros y hay más apalancamiento retail
- Los flujos on-chain son observables y no están completamente arbitrados
- La regulación es fragmentada y asimétrica

**Argumentos a favor de eficiencia (confirmados por nuestros resultados):**
- El mercado es extremadamente líquido (billones en volumen diario)
- Miles de bots de trading algorítmico operan 24/7
- Los indicadores técnicos son públicos y triviales de computar
- La velocidad de incorporación de información es muy alta (segundos)

**Nuestros resultados apoyan fuertemente la eficiencia en forma débil:** los indicadores técnicos derivados del precio (la información que la forma débil dice que ya está reflejada) no tienen poder predictivo.

### 11.3 Polymarket como Oráculo Colectivo

Polymarket funciona como un **oráculo de sabiduría colectiva** — su precio agrega las expectativas de todos los participantes. Teóricamente, este precio debería ser un estimador no sesgado de la probabilidad real del evento.

Pero Polymarket tiene ineficiencias propias:
- **Baja liquidez:** Algunos contratos tienen pocos participantes, creando spreads amplios
- **Fricciones:** Fees de transacción, blockchain gas, tiempo de settlement
- **Sesgo de participantes:** No todos los participantes están igualmente informados
- **Mercado joven:** La serie BTC hourly es relativamente nueva, sin sofisticación completa

Estas ineficiencias son exactamente donde autoMarket busca edge: no en predecir el precio de BTC per se, sino en encontrar **mispricing** entre la probabilidad real y el precio que Polymarket ofrece.

### 11.4 Predecir Precio vs Encontrar Mispricing

Hay una distinción crucial: **no necesitamos predecir BTC perfectamente — solo necesitamos ser mejores que Polymarket.**

Si Polymarket dice 52% probabilidad de subida y la realidad es 54%, hay un edge de +2pp. Esto puede ser explotable incluso si nuestro modelo solo tiene 54% accuracy — siempre que Polymarket esté consistentemente equivocado en la misma dirección.

El problema es que hasta ahora nuestro modelo no supera el 50% accuracy, lo cual implica que no solo no somos mejores que Polymarket — no somos mejores que un coin flip.

---

## 12. Conclusiones y Próximos Pasos

### 12.1 Resumen de lo Aprendido

1. **Los indicadores técnicos estándar no predicen BTC a 1h.** Están completamente arbitrados. Esto incluye: returns, volatilidad, medias móviles, volumen, presión de compra/venta, OI, funding rate, Google Trends, y activos correlacionados.

2. **La señal de régimen HMM es la única feature con importancia consistente**, pero por sí sola no genera edge suficiente para trading.

3. **La autocorrelación de retornos horarios existe pero es muy débil** (AUC 0.531) y lineal. Podría ser útil como complemento pero no como señal principal.

4. **Feature selection agresivo es esencial.** Pasar de 68 a 18 features mejora el modelo. Menos features = menos overfitting = mejor generalización.

5. **Más datos es la mejor forma de distinguir señal de ruido.** EXP-008 (365d, 49 folds) cerró definitivamente la discusión sobre si 52.7% era señal real.

6. **La validación walk-forward con múltiples folds es indispensable.** Los resultados con 1-5 folds son esencialmente ruido.

7. **LogReg calibra mejor que LightGBM para este problema.** Las probabilidades de LogReg son más confiables (mejor Brier Score), aunque LightGBM puede tener mejor accuracy en ciertos regímenes.

### 12.2 Estado Actual del Proyecto

| Componente | Estado |
|-----------|--------|
| Infraestructura de captura de datos | ✅ Operativa 24/7 (10 fuentes, 7 tablas) |
| Pipeline de features | ✅ 68-77 features computables |
| Modelos ML | ✅ LightGBM + LogReg entrenables |
| Validación walk-forward | ✅ Robusta (hasta 49 folds) |
| Dashboard de visualización | ✅ Funcional (candlestick, derivados, macro, sentiment, features, health) |
| Sistema de research | ✅ 8 experimentos, 11 hipótesis documentados |
| **Edge predictivo** | **❌ No encontrado aún** |
| Decision layer (paper trading) | ⏳ Pendiente (Sprint 4) |

### 12.3 Los 5 Próximos Experimentos Más Prometedores

**Prioridad 1: Long/Short Ratio de Binance**
- **Justificación:** API pública, datos accesibles, implementación trivial. El posicionamiento del mercado es información que no hemos explorado y es fundamentalmente diferente a los indicadores técnicos (refleja expectativas, no historia de precios).
- **Esfuerzo:** Bajo (1-2 días)
- **Probabilidad de éxito:** Baja-media (puede estar igualmente arbitrada)

**Prioridad 2: Predicción condicional por régimen**
- **Justificación:** El régimen HMM es la única señal consistente. En lugar de predecir siempre, solo operar en regímenes específicos podría revelar edge que se diluye en el promedio.
- **Esfuerzo:** Medio (3-5 días)
- **Probabilidad de éxito:** Media

**Prioridad 3: Datos on-chain (exchange inflows)**
- **Justificación:** Los flujos de wallets son acciones reales pre-precio, no derivados del precio. Es la fuente de información más fundamentalmente diferente a todo lo probado.
- **Esfuerzo:** Alto (requiere suscripción a Glassnode/CryptoQuant, integración de API nueva)
- **Probabilidad de éxito:** Media

**Prioridad 4: Cambio de granularidad (4h en vez de 1h)**
- **Justificación:** Es posible que la hora sea un "punto ciego" temporal. A 4h hay más tiempo para que las tendencias se manifiesten y más estabilidad estadística.
- **Esfuerzo:** Bajo (cambio de configuración)
- **Probabilidad de éxito:** Baja-media

**Prioridad 5: Volatilidad implícita de Deribit**
- **Justificación:** La IV lidera la volatilidad realizada. El skew put/call puede indicar dirección. Es información de un mercado diferente (opciones) que no está capturada en spot.
- **Esfuerzo:** Alto (API nueva, dominio de opciones)
- **Probabilidad de éxito:** Media-alta (teóricamente la fuente más prometedora)

### 12.4 Criterios para Decidir Cuándo Parar vs Cuándo Continuar

**Continuar investigando si:**
- Se identifica una fuente de datos fundamentalmente nueva (on-chain, options IV) que no sea derivada del precio spot
- Un experimento muestra AUC > 0.53 con 20+ folds y el resultado mejora (o se mantiene) al duplicar los datos
- Se detecta un régimen específico donde el modelo tiene edge > 5pp consistentemente

**Considerar parar si:**
- Las 3 próximas fuentes de datos alternativas (long/short ratio, on-chain, IV) producen AUC < 0.52 con datasets grandes
- El costo de suscripciones a datos (Glassnode, etc.) supera el beneficio esperado
- Después de 20+ experimentos, ninguna combinación supera 53% accuracy con 40+ folds

**Pivotar el enfoque si:**
- El timeframe horario resulta ser fundamentalmente impredecible → probar 4h o diario
- Polymarket acumula suficientes datos → el propio mercado de predicción se convierte en la fuente de señal
- Emerge evidencia de que el edge no está en la predicción sino en la ejecución (timing, sizing, mercado de liquidez)

---

> **Este documento es la fuente definitiva de la investigación de autoMarket hasta la fecha. Registra tanto los éxitos como los fracasos, siguiendo el principio de que saber qué no funciona es tan valioso como saber qué sí funciona.**
