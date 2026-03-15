# EXP-018: New Data Collectors — High-Signal Features

**Objetivo:** Implementar 4 nuevos captadores de datos con señal económica real para re-entrenar modelos de predicción BTC 5m en Polymarket.

**Estado actual:**
- `raw_liquidations`: tabla existe, 0 filas, sin collector
- `raw_klines`: solo spot (BTCUSDT). Falta perpetuo para calcular basis
- Order book imbalance: no existe
- Deribit options: no existe

---

## Señales a capturar

### 1. Order Book Imbalance (Binance Spot)
**Por qué:** El desequilibrio entre bids y asks en el order book es una señal microestructural conocida de dirección de precio a corto plazo.

**Features derivadas:**
- `ob_bid_vol_05pct`: volumen total de bids dentro del ±0.5% del precio mid
- `ob_ask_vol_05pct`: volumen total de asks dentro del ±0.5% del precio mid  
- `ob_imbalance_05pct`: (bid_vol - ask_vol) / (bid_vol + ask_vol), rango [-1, 1]
- `ob_imbalance_1pct`: misma métrica para ±1%
- `ob_imbalance_2pct`: misma métrica para ±2%
- `ob_bid_levels_05pct`: número de niveles de precio en bids ±0.5%
- `ob_ask_levels_05pct`: número de niveles de precio en asks ±0.5%

**API:** `GET https://api.binance.com/api/v3/depth?symbol=BTCUSDT&limit=500`  
**Frecuencia:** Cada minuto (sync con collect_tick)  
**Tabla:** `raw_orderbook` (nueva)  
**Retención:** Indefinida (se necesita para entrenar)

### 2. BTC Perpetual Futures Klines (Binance Futures)
**Por qué:** Basis = (perp_price - spot_price) / spot_price. Cuando el perp cotiza con prima (+basis), los longs están comprando agresivamente → momentum alcista o señal de agotamiento. Ya tenemos spot, necesitamos perp.

**Backfill:** Disponible desde Binance futures API históricamente (años de datos).

**API:** `GET https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=5m`  
**Frecuencia:** Cada minuto (añadir al collect_tick existente)  
**Tabla:** Usar `raw_klines` existente con `symbol='BTCUSDT_PERP'`  
**Backfill:** Sí — ejecutar backfill igual que spot (hasta 180 días)

**Feature derivada (compute en feature engineering):**
- `btc_basis_5m`: `(perp_close - spot_close) / spot_close` en el kline más reciente
- `btc_basis_change`: cambio de basis en los últimos 15 minutos

### 3. Liquidaciones Binance Futures
**Por qué:** Clusters de liquidaciones en cascada son movimientos mecánicos y predecibles. Si hay $200M en longs liquidables a $500 por debajo del precio actual, un pequeño drop los activa.

**API (histórico/reciente):** `GET https://fapi.binance.com/fapi/v1/forceOrders?symbol=BTCUSDT&limit=1000`  
**Nota:** Requiere API key de Binance (ya configurada en `.env` como `BINANCE_API_KEY`)  
**Frecuencia:** Cada minuto — capturar liquidaciones del último minuto  
**Tabla:** `raw_liquidations` (ya existe, vacía)

**Features derivadas:**
- `liq_long_usd_5m`: USD total liquidado en longs en los últimos 5 minutos
- `liq_short_usd_5m`: USD total liquidado en shorts en los últimos 5 minutos
- `liq_net_5m`: liq_long - liq_short (negativo = cascada bajista)
- `liq_long_usd_15m`: ventana 15m

### 4. Deribit Options — IV Skew
**Por qué:** Cuando el put/call skew es negativo (las puts son más caras que las calls), los institucionales están pagando por protección bajista → señal de sentimiento de mercado de los más informados.

**API:** `GET https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=option`  
**Frecuencia:** Cada 5 minutos (no necesita ser más frecuente)  
**Tabla:** `raw_deribit_options` (nueva)  
**Autenticación:** No requerida (endpoint público)

**Features derivadas:**
- `deribit_put_call_ratio`: número de puts / número de calls activos
- `deribit_iv_skew_25d`: 25-delta put IV - 25-delta call IV (negativo = bearish)
- `deribit_atm_iv`: IV at-the-money para vencimiento más próximo

---

## Estructura de implementación

### Nuevas tablas (Alembic migration)

```sql
-- raw_orderbook
CREATE TABLE raw_orderbook (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMPTZ NOT NULL,
    symbol VARCHAR(20) NOT NULL DEFAULT 'BTCUSDT',
    mid_price FLOAT NOT NULL,
    bid_vol_05pct FLOAT,
    ask_vol_05pct FLOAT,
    imbalance_05pct FLOAT,
    bid_vol_1pct FLOAT,
    ask_vol_1pct FLOAT,
    imbalance_1pct FLOAT,
    bid_vol_2pct FLOAT,
    ask_vol_2pct FLOAT,
    imbalance_2pct FLOAT,
    bid_levels_05pct INTEGER,
    ask_levels_05pct INTEGER,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_raw_orderbook_ts ON raw_orderbook(timestamp DESC);

-- raw_deribit_options
CREATE TABLE raw_deribit_options (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMPTZ NOT NULL,
    currency VARCHAR(10) NOT NULL DEFAULT 'BTC',
    put_call_ratio FLOAT,
    iv_skew_25d FLOAT,
    atm_iv FLOAT,
    total_open_interest FLOAT,
    put_volume FLOAT,
    call_volume FLOAT,
    raw_json JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_raw_deribit_ts ON raw_deribit_options(timestamp DESC);
```

### Archivos a crear/modificar

1. **`alembic/versions/new_data_001_orderbook_deribit.py`** — migración Alembic
2. **`src/data/collectors/orderbook_collector.py`** — fetcher order book Binance
3. **`src/data/collectors/deribit_collector.py`** — fetcher opciones Deribit
4. **`src/workers/collect_tick.py` o `collector.py`** — añadir llamadas a nuevos collectors y perp klines
5. **`scripts/backfill_btc_perp.py`** — backfill histórico de BTCUSDT_PERP klines
6. **`src/features/smart_money_5m.py`** — añadir nuevas features (basis, liquidaciones, OB)

### Modificaciones en collector.py

En `collect_tick()` añadir:
```python
# Order book snapshot (cada minuto)
await orderbook_collector.collect()

# Liquidaciones (cada minuto) 
await liquidation_collector.collect()

# Deribit options (cada 5 minutos, throttled)
if minute % 5 == 0:
    await deribit_collector.collect()

# Perp klines (añadir símbolo a klines collector)
await klines_collector.collect_symbol('BTCUSDT_PERP', 'fapi')
```

---

## Timeline estimado

| Paso | Tiempo | Descripción |
|------|--------|-------------|
| 1 | 2h | Implementar collectors + migración |
| 2 | 1h | Backfill BTCUSDT_PERP klines (180 días) |
| 3 | 30d | Acumular order book + liquidaciones + Deribit |
| 4 | 1d | Feature engineering + EXP-018 training |

**Nota:** Los signals de order book y Deribit requieren acumulación. El basis de perp/spot se puede usar inmediatamente con el backfill.

---

## Prioridad de implementación

1. **BTCUSDT_PERP klines** — testeable inmediatamente con backfill
2. **Order book imbalance** — empezar a acumular cuanto antes
3. **Liquidaciones** — empezar a acumular
4. **Deribit options** — menor urgencia (señal más lenta)
