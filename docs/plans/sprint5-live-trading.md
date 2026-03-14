# Sprint 5 — Live Trading en Polymarket

**Fecha de planificación:** 2026-03-14  
**Capital inicial:** $500 USDC  
**Modelo:** sm5_logreg_clean v1 (AUC 0.664, 13 folds)  
**Estrategia de arranque:** Opción A — infraestructura en paralelo al paper trading; go-live tras validación de 2 semanas

---

## Contexto

El paper trading realista arrancó el 2026-03-14. El backtest histórico mostró:
- Win rate 61.2% out-of-sample (13 walk-forward folds)
- ~$950/día de P&L teórico con bankroll $1,000
- Ceiling por liquidez: los mercados 5m tienen ~$178 de volumen pre-apertura (T-10min)
- 82.3% de los trades limitados por volumen, no por capital

Con $500 el sizing esperado es: Kelly 0.25 × bankroll × 8% max = ~$40/trade, pero capped a 15% × $178 = ~$27/trade. El ceiling real de ingresos no cambia con más capital hasta que la liquidez del mercado escale.

---

## Criterios de go-live (checkpoint 2 semanas)

Para activar el trading real se deben cumplir **todos**:

| Criterio | Umbral mínimo |
|----------|--------------|
| Win rate paper trading | ≥ 55% |
| P&L paper trading (2 semanas) | Positivo (cualquier valor > 0) |
| Trades ejecutados | ≥ 100 |
| Drawdown máximo observado | ≤ 30% |
| Modelo drift (AUC rolling 7d) | ≥ 0.58 |

Si no se cumplen: extender paper trading 1 semana más y reevaluar.

---

## Arquitectura técnica

### Stack de ejecución
```
Polymarket CLOB API (https://clob.polymarket.com)
  └── py-clob-client (SDK oficial Python)
       └── live_trading_tick.py (worker)
            ├── sm5_logreg_clean v1 (predicción)
            ├── RiskManager (circuit breakers)
            ├── OrderTracker (lifecycle de órdenes)
            └── TelegramNotifier (alertas)
```

### Componentes nuevos a desarrollar
```
apps/ml/
  src/
    trading/
      __init__.py
      clob_client.py          # wrapper sobre py-clob-client
      order_tracker.py        # seguimiento de órdenes abiertas
      risk_manager.py         # circuit breakers y límites
      wallet.py               # gestión de clave privada (env vars)
      notifier.py             # alertas Telegram
    workers/
      live_trading_tick.py    # worker principal de trading real
  scripts/
    setup_wallet.py           # validar wallet, balance USDC, aprobaciones
    paper_validation_report.py # informe go/no-go antes de arrancar real
```

### Configuración (variables de entorno)
```bash
# Añadir a docker-compose.yml → ml-api environment (o .env)
POLYMARKET_PRIVATE_KEY=<hex privkey sin 0x>
POLYMARKET_API_KEY=<generada por py-clob-client desde privkey>
POLYMARKET_API_SECRET=<generada>
POLYMARKET_API_PASSPHRASE=<generada>
LIVE_TRADING_ENABLED=false        # flag kill switch global
LIVE_TRADING_DAILY_LIMIT_USD=50   # pérdida máxima diaria
LIVE_TRADING_MAX_OPEN_TRADES=5    # trades simultáneos máximo
LIVE_TRADING_MAX_BET_USD=25       # techo por trade (conservador inicio)
TELEGRAM_BOT_TOKEN=<token>        # para alertas (puede ser el mismo del gateway)
TELEGRAM_ALERT_CHAT_ID=570557601
```

---

## Sprints

### Sprint 5.1 — CLOB Integration (días 1-4)

**Objetivo:** poder colocar y cancelar una orden real de $1 en Polymarket.

**Tareas:**

1. **Instalar py-clob-client**
   ```
   pip install py-clob-client
   # añadir a requirements.txt
   ```

2. **`src/trading/wallet.py`**
   - Leer `POLYMARKET_PRIVATE_KEY` de env
   - Función `get_signer()` → objeto Web3 signer
   - Función `get_usdc_balance()` → float (balance USDC en Polygon)
   - Nunca loguear la clave, nunca escribirla en disco

3. **`src/trading/clob_client.py`**
   - Wrapper sobre `ClobClient` de py-clob-client
   - `create_api_key()` — derivar API key de la private key (una sola vez, cachear)
   - `place_order(condition_id, outcome, price, size)` → order_id
   - `cancel_order(order_id)` → bool
   - `get_order_status(order_id)` → dict {status, filled, remaining}
   - `get_fills(condition_id)` → list de fills recientes
   - Manejo de errores: rate limits, fondos insuficientes, mercado cerrado

4. **`scripts/setup_wallet.py`**
   - Verificar que la private key está configurada
   - Mostrar address de la wallet
   - Mostrar balance USDC en Polygon
   - Verificar allowance del contrato CTF Exchange
   - Si allowance < $500: mostrar instrucciones para aprobar

5. **Test de integración manual**
   - Colocar orden GTC de $1 en un mercado 5m cualquiera
   - Verificar que aparece en el CLOB
   - Cancelarla inmediatamente
   - Confirmar que no hay fill

**Entregable:** `scripts/setup_wallet.py` ejecuta sin errores y muestra balance correcto.

---

### Sprint 5.2 — Order Lifecycle (días 5-8)

**Objetivo:** gestión completa del ciclo de vida de una orden.

**Tareas:**

1. **`src/trading/order_tracker.py`**
   - Tabla nueva en DB: `live_trades`
     ```sql
     id UUID PK
     condition_id TEXT
     series_id TEXT
     order_id TEXT UNIQUE        -- ID del CLOB
     direction VARCHAR(4)
     model_name TEXT
     model_version INT
     model_prob FLOAT
     edge FLOAT
     entry_price FLOAT
     requested_size FLOAT
     filled_size FLOAT           -- actualizado en polling
     avg_fill_price FLOAT
     status VARCHAR(20)          -- pending/open/filled/cancelled/expired
     market_end_date TIMESTAMPTZ
     outcome INT                 -- NULL hasta resolución
     pnl FLOAT                   -- NULL hasta resolución
     fee_paid FLOAT
     created_at TIMESTAMPTZ
     settled_at TIMESTAMPTZ
     ```
   - `insert_live_trade(db, order_data)` → UUID
   - `update_fill_status(db, order_id, filled, avg_price, status)` → None
   - `settle_live_trade(db, trade_id, outcome, pnl)` → None
   - `get_open_trades(db)` → list
   - `get_unsettled_trades(db)` → trades filled pero sin outcome

2. **`src/trading/risk_manager.py`**
   - `RiskManager(config)` con parámetros de env
   - `can_place_trade(db, bet_size) → (bool, reason)`
     - Comprueba: LIVE_TRADING_ENABLED, daily_loss_limit, max_open_trades, max_bet
   - `get_daily_pnl(db)` → float (P&L real del día)
   - `trigger_circuit_breaker(db, reason)` → setea LIVE_TRADING_ENABLED=false y notifica
   - `get_exposure_summary(db)` → dict con métricas actuales

3. **Alembic migration** para tabla `live_trades`

4. **Tests unitarios** para RiskManager (mock DB)

**Entregable:** `live_trades` table en DB, RiskManager pasa tests.

---

### Sprint 5.3 — Live Trading Worker (días 9-12)

**Objetivo:** worker de trading real funcionando en dry-run (LIVE_TRADING_ENABLED=false).

**Tareas:**

1. **`src/workers/live_trading_tick.py`**
   
   Lógica (cada 60s):
   ```
   1. Settle trades resueltos
      - Buscar live_trades con status=filled y end_date pasado
      - Consultar outcome en polymarket_market_snapshots
      - Calcular P&L real (incluyendo fee real del fill)
      - settle_live_trade()

   2. Update fills de órdenes abiertas
      - Para cada trade con status=pending/open:
        - get_order_status() del CLOB
        - Si filled: actualizar fill_size, avg_fill_price, status=filled
        - Si expirado o cancelado: status=cancelled

   3. Risk check
      - can_place_trade() → si false, skip
      - Verificar balance USDC suficiente

   4. Detectar mercados en ventana (8-13 min antes de cierre)
      - Misma lógica que realistic_paper_trading_tick.py
      - Skip si ya hay trade abierto para ese condition_id

   5. Para cada mercado:
      - Computar features (misma lógica limpia)
      - Predecir con sm5_logreg_clean
      - Calcular bet con restricciones de volumen e impacto
      - Si LIVE_TRADING_ENABLED=true: place_order()
        Sino: loguear "DRY RUN: would place..."
      - insert_live_trade() (en ambos casos, marcando si es dry_run)

   6. Notificar trades colocados (si enabled) via Telegram
   ```

2. **`src/trading/notifier.py`**
   - `TelegramNotifier(bot_token, chat_id)`
   - `notify_trade(trade_data)` — trade colocado
   - `notify_settlement(trade_data)` — resultado de trade
   - `notify_daily_summary(metrics)` — resumen diario a las 20:00 UTC
   - `notify_circuit_breaker(reason)` — alerta urgente
   - Rate limiting: max 5 msgs/minuto

3. **Registrar en collector.py** (junto al resto de workers)

4. **Test dry-run**: ejecutar 10 ciclos y verificar que los logs muestran predicciones correctas sin colocar órdenes reales.

**Entregable:** worker corriendo en dry-run, logs muestran predicciones coherentes con paper trading.

---

### Sprint 5.4 — Monitoring & Validation Report (días 13-14)

**Objetivo:** herramientas para el checkpoint go/no-go antes de activar.

**Tareas:**

1. **`scripts/paper_validation_report.py`**
   - Lee todas las paper trades de `sm5_logreg_clean` de los últimos 14 días
   - Calcula: win_rate, P&L, n_trades, max_drawdown, AUC rolling
   - Evalúa criterios de go-live (tabla de la sección anterior)
   - Output: `PASS ✅` o `FAIL ❌` por criterio + veredicto final
   - Si PASS: instrucciones exactas para activar

2. **Cron Telegram: resumen diario paper trading**
   - Cada día a las 20:00 UTC: informe de P&L del día (paper + live si activo)
   - Incluye: trades del día, win rate, P&L, bankroll actual, comparativa vs backtest

3. **API endpoint `/api/v1/trading/status`**
   - Devuelve: estado live trading, balance USDC, P&L hoy, trades abiertos
   - Útil para el dashboard de Next.js (pendiente Sprint 6)

**Entregable:** `paper_validation_report.py` ejecuta y da veredicto claro.

---

## Go-live (tras checkpoint ≥ 2026-03-28)

Una vez que `paper_validation_report.py` muestre PASS en todos los criterios:

1. Depositar $500 USDC en la wallet de Polygon
2. Ejecutar `scripts/setup_wallet.py` — verificar balance y allowances
3. Setear `LIVE_TRADING_ENABLED=true` en docker-compose.yml
4. Reiniciar ml-api
5. Monitorear los primeros 10 trades manualmente

### Ramp-up de capital

| Semana | MAX_BET_USD | Capital activo |
|--------|------------|----------------|
| 1 | $10 | $100 |
| 2 | $20 | $200 |
| 3+ | $25 | $500 |

El sizing conservador inicial permite detectar problemas de ejecución (slippage real, fills parciales) antes de exponer capital completo.

---

## Riesgos y mitigaciones

| Riesgo | Probabilidad | Mitigación |
|--------|-------------|-----------|
| Modelo se deteriora en producción | Media | Rolling AUC monitoring, circuit breaker |
| Fills parciales distorsionan sizing | Alta | Track avg_fill_price, ajustar modelos |
| Polymarket cambia fee structure | Baja | Parametrizar FEE_PCT en config |
| Liquidez pre-apertura insuficiente | Alta | Ya modelado en bet sizing (15% vol cap) |
| Private key comprometida | Baja | Env vars, wallet dedicada solo a este bot |
| Adverse selection en pre-apertura | Media | Monitorear si win_rate_live < win_rate_paper |

---

## Criterios de parada

El sistema se para automáticamente si:
- P&L diario < -$50 (10% del capital inicial)
- 3 días consecutivos con P&L negativo
- Win rate rolling 7 días < 48%
- Fallo en ≥ 3 orders consecutivas (error de API)

Cualquiera de estos triggeriza el circuit breaker y notifica por Telegram inmediatamente.

---

## Orden de ejecución para Claude Code

1. Leer este plan completo
2. Leer `apps/ml/src/workers/realistic_paper_trading_tick.py` (base del live worker)
3. Leer `apps/ml/src/models/logreg.py` y `apps/ml/src/data/db/paper_trade_queries.py`
4. Ejecutar los sprints en orden: 5.1 → 5.2 → 5.3 → 5.4
5. En cada sprint, ejecutar tests antes de pasar al siguiente
6. NO setear LIVE_TRADING_ENABLED=true — eso lo decide Samu manualmente
7. Documentar en CHANGELOG.md al finalizar cada sprint

---

## Progress Log

### 2026-03-14 — Sprint 5.1 CLOB Integration ✅

- Added `py-clob-client>=0.0.1` to pyproject.toml (installed v0.34.6)
- Created `src/trading/__init__.py` — trading module package
- Created `src/trading/wallet.py` — private key from env, get_signer(), get_usdc_balance(), get_usdc_allowance(), is_configured()
- Created `src/trading/clob_client.py` — wrapper: place_order, cancel_order, get_order_status, get_fills, create_api_key with retry/error handling
- Created `scripts/setup_wallet.py` — wallet verification script, handles missing key gracefully with setup instructions
- Added 10 env vars to docker-compose.yml ml-api service (all empty/placeholder, LIVE_TRADING_ENABLED=false)
- Rebuilt Docker image — py-clob-client imports verified
- 14 unit tests in tests/test_clob_client.py — all passing (wallet config, key derivation, mocked CLOB operations)
- Full test suite: 338 passed, 1 pre-existing failure (file size on realistic_paper_trading_tick.py)

### 2026-03-14 — Sprint 5.2 Order Lifecycle ✅

- Created `LiveTrade` model in models.py — 21 columns covering full order lifecycle (UUID PK, order_id UNIQUE, status enum, fill tracking, settlement, is_dry_run flag)
- Alembic migration `live_trading_001` (revises paper_trading_001) — table verified in PostgreSQL with all columns
- Fixed broken Alembic revision chain: smart_money_001 referenced missing `f643e956a081`, changed to `None` as base
- Stamped DB from smart_money_002 → paper_trading_001 (table already existed), then upgraded to live_trading_001
- Created `src/trading/order_tracker.py` — 7 functions: insert_live_trade, update_fill_status, settle_live_trade, get_open_trades, get_unsettled_trades, get_daily_pnl (real trades only), get_total_pnl (real trades only)
- Created `src/trading/risk_manager.py` — RiskManager reads 4 env vars (ENABLED, DAILY_LIMIT, MAX_OPEN_TRADES, MAX_BET), can_place_trade checks all constraints, trigger_circuit_breaker sets in-memory flag
- 15 order_tracker tests + 10 risk_manager tests = 25 new tests, all passing (SQLite in-memory)
- Full suite: 363 passed, 1 pre-existing failure (file size), 1 skipped

### 2026-03-14 — Sprint 5.3 Live Trading Worker ✅

- Created `src/trading/notifier.py` — TelegramNotifier with graceful degradation (no token → log only), rate limiting (5 msgs/min via deque), 4 notification types
- Created `src/workers/live_trading_tick.py` (264 lines) — full live trading worker: settle → update fills → risk check → market detection → predict → size → place/dry-run
- Extracted `src/workers/trading_helpers.py` (184 lines) — shared data-fetching and bet-sizing functions used by both paper and live workers
- Registered `live_trading_tick` in collector.py — 1 min interval, 55s offset
- 8 notifier tests (graceful degradation, rate limiting) + 7 live trading tests (dry-run no CLOB, circuit breaker, settlement P&L win/lose, compute_bet)
- Full suite: 378 passed, 1 pre-existing failure (file size for realistic_paper_trading_tick.py), 1 skipped
- Dry-run verified: worker found 1 market in window, bankroll=$995.51, skipped (dedup with paper trade), no CLOB calls made, TelegramNotifier gracefully disabled

### 2026-03-14 — Sprint 5.4 Monitoring & Validation Report ✅

- Created `scripts/paper_validation_report.py` — evaluates 5 go-live criteria, outputs PASS/FAIL table + GO/NO-GO verdict, prints activation instructions if GO
- Created `scripts/daily_trading_summary.py` — daily P&L summary (paper + live), backtest comparison, model drift AUC 7d, sends via Telegram if configured
- Created `src/api/routes/trading.py` — `GET /api/v1/trading/status` endpoint with bankrolls, P&L today, open trades, win rates, last_trade_at
- Registered trading router in FastAPI main app
- 15 new tests (9 validation report + 3 AUC + 3 trading API) — all passing
- Docker verified: validation report shows 2 settled trades → NO-GO (correct), daily summary shows $989.84 bankroll, trading/status endpoint returns live data
- Full suite: 390 passed, 1 pre-existing failure (file size), 1 skipped
