# Plan: Smart Money Positioning Collector

**Status:** complete
**Sprint:** Post-Sprint 3 (nueva hipótesis H-025)
**Created:** 2026-02-23

## Contexto

Hipótesis H-025: El posicionamiento de traders rentables en Polymarket predice la dirección de BTC mejor que el precio de mercado.

### Descubrimiento

Polymarket tiene mercados horarios de BTC ("Bitcoin Up or Down") donde los usuarios apuestan a si BTC sube o baja en cada hora. Podemos obtener:
1. **Quién** tiene posiciones (via `/holders` endpoint)
2. **Cuánto** PnL histórico tiene cada trader (via `/v1/leaderboard` endpoint)

Esto permite construir features de "smart money positioning".

### Objetivo

Crear un colector que capture snapshots del posicionamiento de traders en múltiples instantes antes del cierre de cada mercado horario, para posterior backtesting.

## Endpoints de Polymarket

### Endpoint 1: Top Holders por Mercado

```http
GET https://data-api.polymarket.com/holders?market={conditionId}&limit=20
```

Respuesta:
```json
[
  {
    "token": "5801480133702095...",
    "holders": [
      {
        "proxyWallet": "0x54b6c861...",
        "amount": 26770.0,
        "outcomeIndex": 0,  // 0=Up, 1=Down
        "name": "enriqueherzogd",
        "pseudonym": "Indolent-Solicitor",
        "bio": "",
        "profileImage": ""
      }
    ]
  },
  { "token": "...", "holders": [...] }  // Segundo outcome (Down)
]
```

**Importante:** Devuelve hasta 20 holders por outcome (token).

### Endpoint 2: PnL de un Trader

```http
GET https://data-api.polymarket.com/v1/leaderboard?user={wallet}
```

Respuesta:
```json
[
  {
    "rank": "149",
    "proxyWallet": "0x54b6c861...",
    "userName": "enriqueherzogd",
    "vol": 40222.0,
    "pnl": 7662.95,
    "verifiedBadge": false
  }
]
```

**Importante:** El PnL es ALL-TIME, no al momento del trade. Para backtesting, es una aproximación.

### Endpoint 3: Mercados Activos BTC Hourly

```http
GET https://gamma-api.polymarket.com/events?series_id=10114&active=true&closed=false&limit=24
```

Devuelve eventos con markets que tienen `conditionId`, `endDate`, `outcomePrices`, `volume`, etc.

## Requisitos de Datos

### Snapshots Temporales

Para cada mercado con `endDate = t`, capturar snapshots en:

| Snapshot | Tiempo | Descripción |
|----------|--------|-------------|
| T-5h | t - 5 horas | 5h antes del cierre |
| T-4h | t - 4 horas | 4h antes |
| T-3h | t - 3 horas | 3h antes |
| T-2h | t - 2 horas | 2h antes |
| T-1h45m | t - 1h 45min | 1h45 antes |
| T-1h30m | t - 1h 30min | 1h30 antes |
| T-1h15m | t - 1h 15min | 1h15 antes |
| T-1h10m | t - 1h 10min | 1h10 antes |
| T-1h5m | t - 1h 5min | 1h5 antes |
| T-1h1m | t - 1 minuto | Justo antes del cierre |

### Datos a Guardar (Desagregados)

Para cada snapshot, guardar:

1. **Metadatos del mercado:**
   - `condition_id`: ID del mercado
   - `market_title`: "Bitcoin Up or Down - February 23, 3PM ET"
   - `end_date`: timestamp de cierre
   - `snapshot_time`: cuándo se tomó el snapshot
   - `hours_before_close`: cuántas horas antes del cierre
   - `up_price`: precio actual de Up
   - `down_price`: precio actual de Down
   - `volume`: volumen total del mercado

2. **Para cada holder (raw):**
   - `wallet`: dirección del trader
   - `outcome_index`: 0 (Up) o 1 (Down)
   - `outcome_name`: "Up" o "Down"
   - `amount`: cantidad apostada
   - `name`: nombre del trader
   - `pseudonym`: pseudónimo
   - `bio`: bio del trader
   - `profile_image`: URL de imagen

3. **Datos del trader (desde leaderboard):**
   - `wallet`: dirección (para join)
   - `pnl`: PnL histórico total
   - `vol`: volumen histórico total
   - `rank`: ranking en leaderboard
   - `verified_badge`: si está verificado
   - `category`: categoría del leaderboard (CRYPTO, OVERALL, etc.)

### Estructura de Tablas

#### Tabla 1: `polymarket_market_snapshots`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `id` | UUID | PK |
| `condition_id` | String | ID del mercado (indexado) |
| `market_title` | String | Título legible |
| `end_date` | DateTime | Cuándo cierra el mercado |
| `snapshot_time` | DateTime | Cuándo se tomó el snapshot |
| `hours_before_close` | Float | Horas antes del cierre |
| `up_price` | Float | Precio de Up |
| `down_price` | Float | Precio de Down |
| `volume` | Float | Volumen total |
| `outcome` | Integer | NULL (resuelto después) |
| `created_at` | DateTime | Timestamp de creación |

Unique constraint: `(condition_id, snapshot_time)`

#### Tabla 2: `polymarket_holder_snapshots`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `id` | UUID | PK |
| `snapshot_id` | UUID | FK a market_snapshots |
| `wallet` | String | Dirección del trader |
| `outcome_index` | Integer | 0=Up, 1=Down |
| `amount` | Float | Cantidad apostada |
| `name` | String | Nombre del trader |
| `pseudonym` | String | Pseudónimo |
| `created_at` | DateTime | Timestamp |

#### Tabla 3: `polymarket_trader_stats`

| Columna | Tipo | Descripción |
|---------|------|-------------|
| `id` | UUID | PK |
| `wallet` | String | Dirección (unique) |
| `pnl` | Float | PnL histórico |
| `vol` | Float | Volumen histórico |
| `rank_crypto` | Integer | Rank en CRYPTO |
| `rank_overall` | Integer | Rank en OVERALL |
| `verified_badge` | Boolean | Verificado |
| `last_updated` | DateTime | Última actualización |
| `created_at` | DateTime | Timestamp |

## Arquitectura del Colector

### Componentes

1. **Scheduler**: Corre cada minuto, determina qué snapshots tomar
2. **Market Discovery**: Obtiene mercados activos y próximos a cerrar
3. **Holder Fetcher**: Llama a `/holders` para cada mercado
4. **Trader Enricher**: Llama a `/v1/leaderboard` para cada wallet
5. **Persister**: Guarda todo en BD

### Flujo

```
Cada minuto:
  1. Obtener mercados activos (series_id=10114)
  2. Para cada mercado:
     a. Calcular time_to_close = end_date - now
     b. Si time_to_close coincide con algún snapshot target:
        - Fetch holders
        - Fetch trader stats (si no existen o están stale)
        - Guardar snapshot
     c. Si end_date ya pasó y no tiene outcome:
        - Fetch outcome (outcomePrices finales)
        - Actualizar market_snapshot
```

### Deduplicación de Trader Stats

No llamar `/v1/leaderboard` para el mismo wallet en cada snapshot.
- Mantener cache en `polymarket_trader_stats`
- Actualizar solo si `last_updated` > 1 hora

### Manejo de Rate Limits

- Polymarket no documenta rate limits explícitos
- Usar delays entre requests (100ms)
- Retry con backoff exponencial

## Implementación

### Archivos a crear

```
apps/ml/src/data/collectors/
├── smart_money.py          # Colector principal

apps/ml/src/data/db/models.py
├── PolymarketMarketSnapshot
├── PolymarketHolderSnapshot
├── PolymarketTraderStats

apps/ml/migrations/versions/
├── xxxx_add_polymarket_smart_money.py  # Alembic migration

apps/ml/tests/
├── test_smart_money_collector.py
```

### Cron/Scheduler

Integrar en el `collector` container existente, o crear nuevo servicio.

Snapshots por tomar:
- Cada hora hay ~24 mercados (uno por hora del día)
- Cada mercado tiene 10 snapshots
- Total: ~240 snapshots/día
- Cada snapshot: 1 call `/holders` + N calls `/leaderboard` (solo wallets nuevos)

## Criterios de Aceptación

- [ ] Tablas creadas en BD (migration ejecutada) — migration file ready, pending `alembic upgrade head`
- [x] Colector funcional: obtiene mercados activos
- [x] Colector toma snapshots en los tiempos correctos
- [x] Colector guarda holders desagregados
- [x] Colector enriquece con PnL de traders
- [x] Deduplicación de trader stats funciona
- [x] Tests unitarios pasan (37/37: 21 unit + 16 integration)
- [x] Logs claros para debugging

## Notas

- El PnL es ALL-TIME, no al momento del trade. Es una limitación de la API.
- Solo se obtienen top 20 holders por outcome. Traders pequeños no se capturan.
- Los mercados se crean ~2 días antes, así que hay tiempo de capturar snapshots tempranos.
- Para backtesting, necesitaremos varios días/semanas de datos.

## Plan de Implementación

### 1. Archivos a crear/modificar

| # | Archivo | Acción | Descripción |
|---|---------|--------|-------------|
| A | `apps/ml/src/data/schemas.py` | Modificar | Añadir 3 schemas Pydantic |
| B | `apps/ml/src/data/db/models.py` | Modificar | Añadir 3 modelos SQLAlchemy |
| C | `apps/ml/alembic/versions/xxxx_add_smart_money_tables.py` | Crear (auto) | Migración Alembic auto-generada |
| D | `apps/ml/src/data/collectors/smart_money.py` | Crear | Colector: API calls a Polymarket |
| E | `apps/ml/src/data/db/smart_money_queries.py` | Crear | Upsert/read helpers para las 3 tablas |
| F | `apps/ml/src/workers/smart_money_tick.py` | Crear | Lógica del tick cada 1 minuto |
| G | `apps/ml/src/workers/collector.py` | Modificar | Registrar segundo job APScheduler |
| H | `apps/ml/tests/test_smart_money_collector.py` | Crear | Tests unitarios del colector |
| I | `apps/ml/tests/test_smart_money_tick.py` | Crear | Tests del scheduler/tick logic |
| J | `apps/ml/tests/test_smart_money_queries.py` | Crear | Tests integración contra DB real |

### 2. Estructura de cada archivo

#### A. `apps/ml/src/data/schemas.py` (modificar — añadir ~30 líneas)

```python
class MarketSnapshotData(BaseModel):
    """Snapshot de un mercado Polymarket BTC hourly."""
    condition_id: str
    market_title: str
    end_date: datetime
    snapshot_time: datetime
    hours_before_close: float
    up_price: float
    down_price: float
    volume: float
    outcome: int | None = None  # Resuelto después

class HolderSnapshotData(BaseModel):
    """Posición de un holder en un snapshot."""
    wallet: str
    outcome_index: int       # 0=Up, 1=Down
    amount: float
    name: str = ""
    pseudonym: str = ""

class TraderStatsData(BaseModel):
    """Stats de un trader desde el leaderboard."""
    wallet: str
    pnl: float
    vol: float
    rank: int | None = None
    verified_badge: bool = False
```

#### B. `apps/ml/src/data/db/models.py` (modificar — añadir ~50 líneas)

```python
class PolymarketMarketSnapshot(Base):
    __tablename__ = "polymarket_market_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    condition_id = Column(String, nullable=False, index=True)
    market_title = Column(String)
    end_date = Column(DateTime(timezone=True), nullable=False)
    snapshot_time = Column(DateTime(timezone=True), nullable=False)
    hours_before_close = Column(Float, nullable=False)
    up_price = Column(Float)
    down_price = Column(Float)
    volume = Column(Float)
    outcome = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("condition_id", "snapshot_time", name="uq_market_snapshot"),
    )

class PolymarketHolderSnapshot(Base):
    __tablename__ = "polymarket_holder_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    snapshot_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    wallet = Column(String, nullable=False)
    outcome_index = Column(Integer, nullable=False)
    amount = Column(Float, nullable=False)
    name = Column(String, default="")
    pseudonym = Column(String, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class PolymarketTraderStats(Base):
    __tablename__ = "polymarket_trader_stats"

    wallet = Column(String, primary_key=True)
    pnl = Column(Float)
    vol = Column(Float)
    rank = Column(Integer, nullable=True)
    verified_badge = Column(Boolean, default=False)
    last_updated = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
```

#### C. `apps/ml/alembic/versions/xxxx_add_smart_money_tables.py` (auto-generado)

Se genera automáticamente con `alembic revision --autogenerate -m "add smart money tables"`.
Las tablas se detectan desde `Base.metadata` en `models.py`.

#### D. `apps/ml/src/data/collectors/smart_money.py` (crear — ~150 líneas)

```python
class SmartMoneyCollector:
    """Colecta holders y trader stats desde Polymarket Data API."""

    def __init__(self, timeout: float = 10.0) -> None: ...

    # --- Market discovery ---
    @retry(...)
    async def fetch_active_markets(self) -> list[dict]:
        """GET /events?series_id=10114&active=true
        Retorna lista de dicts con conditionId, endDate, outcomePrices, volume, title.
        Reutiliza la Gamma API como PolymarketCollector existente."""

    # --- Holders ---
    @retry(...)
    async def fetch_holders(self, condition_id: str) -> list[HolderSnapshotData]:
        """GET /holders?market={conditionId}&limit=20
        Parsea ambos outcomes (Up/Down), retorna lista de HolderSnapshotData."""

    # --- Trader stats ---
    @retry(...)
    async def fetch_trader_stats(self, wallet: str) -> TraderStatsData | None:
        """GET /v1/leaderboard?user={wallet}
        Retorna TraderStatsData o None si no existe."""

    # --- Outcome resolution ---
    @retry(...)
    async def fetch_market_outcome(self, condition_id: str) -> int | None:
        """GET /events?id={slug} o Gamma API
        Retorna 1 (Up ganó) o 0 (Down ganó) si resuelto, None si no."""
```

Constantes:
```python
DATA_API_BASE = "https://data-api.polymarket.com"
GAMMA_BASE_URL = "https://gamma-api.polymarket.com"
BTC_HOURLY_SERIES_ID = "10114"
HOLDER_LIMIT = 20
REQUEST_DELAY_S = 0.1  # 100ms entre requests
```

#### E. `apps/ml/src/data/db/smart_money_queries.py` (crear — ~150 líneas)

Archivo separado de `queries.py` (que ya excede 300 líneas).

```python
# --- Upserts ---

def upsert_market_snapshot(
    session: Session,
    data: MarketSnapshotData,
) -> str:
    """Inserta snapshot. ON CONFLICT (condition_id, snapshot_time) DO UPDATE.
    Retorna el snapshot_id (UUID) para vincular holders."""

def insert_holder_snapshots(
    session: Session,
    snapshot_id: str,
    holders: list[HolderSnapshotData],
) -> int:
    """Inserta holders vinculados a un snapshot_id. Retorna count."""

def upsert_trader_stats(
    session: Session,
    stats: list[TraderStatsData],
) -> int:
    """Upsert stats. ON CONFLICT (wallet) DO UPDATE. Retorna count."""

def update_market_outcome(
    session: Session,
    condition_id: str,
    outcome: int,
) -> None:
    """Actualiza outcome en todos los snapshots de un condition_id."""

# --- Reads ---

def get_stale_wallets(
    session: Session,
    wallets: list[str],
    max_age_hours: float = 1.0,
) -> list[str]:
    """Retorna wallets que no existen o tienen last_updated > max_age_hours."""

def get_unresolved_markets(session: Session) -> list[str]:
    """Retorna condition_ids con outcome=NULL y end_date ya pasado."""

def snapshot_exists(
    session: Session,
    condition_id: str,
    snapshot_time: datetime,
) -> bool:
    """Verifica si ya existe un snapshot para evitar duplicados."""
```

#### F. `apps/ml/src/workers/smart_money_tick.py` (crear — ~120 líneas)

Lógica de scheduling separada del collector principal (que ya está en ~300 líneas).

```python
SNAPSHOT_OFFSETS: list[timedelta] = [
    timedelta(hours=5),
    timedelta(hours=4),
    timedelta(hours=3),
    timedelta(hours=2),
    timedelta(hours=1, minutes=45),
    timedelta(hours=1, minutes=30),
    timedelta(hours=1, minutes=15),
    timedelta(hours=1, minutes=10),
    timedelta(hours=1, minutes=5),
    timedelta(minutes=1),
]

SNAPSHOT_TOLERANCE = timedelta(seconds=30)
TRADER_STATS_MAX_AGE_HOURS = 1.0

async def smart_money_tick() -> None:
    """Tick cada 1 minuto. Evalúa si hay snapshots que tomar."""
    # 1. Fetch active markets
    # 2. Para cada mercado:
    #    a. Calcular time_to_close = end_date - now
    #    b. Buscar match en SNAPSHOT_OFFSETS (±tolerance)
    #    c. Si match y no existe snapshot → tomar snapshot
    # 3. Resolver outcomes de mercados cerrados

async def _take_snapshot(
    collector: SmartMoneyCollector,
    market: dict,
    offset: timedelta,
    now: datetime,
) -> None:
    """Toma un snapshot: fetch holders → enrich traders → persist."""
    # 1. Crear MarketSnapshotData con precios actuales
    # 2. Fetch holders del condition_id
    # 3. Identificar wallets que necesitan refresh (get_stale_wallets)
    # 4. Fetch trader stats solo para wallets stale (con delay entre requests)
    # 5. Persistir: upsert_market_snapshot → insert_holder_snapshots → upsert_trader_stats

async def _resolve_outcomes(collector: SmartMoneyCollector) -> None:
    """Busca mercados cerrados sin outcome y los resuelve."""
    # 1. get_unresolved_markets()
    # 2. Para cada uno, fetch_market_outcome()
    # 3. update_market_outcome()

def _match_snapshot_offset(
    time_to_close: timedelta,
) -> timedelta | None:
    """Retorna el offset que matchea (dentro de tolerancia) o None."""
```

#### G. `apps/ml/src/workers/collector.py` (modificar — ~5 líneas)

Añadir al `run_worker()`:

```python
from src.workers.smart_money_tick import smart_money_tick

# Dentro de _main(), después del job existente:
scheduler.add_job(
    smart_money_tick,
    trigger="interval",
    minutes=1,
    id="smart_money_tick",
    next_run_time=datetime.now(UTC),
)
```

### 3. Orden de implementación

```
Paso 1 ─── Schemas (A)
  │         Pydantic: MarketSnapshotData, HolderSnapshotData, TraderStatsData
  │         Sin dependencias externas.
  │
  ▼
Paso 2 ─── Modelos SQLAlchemy (B)
  │         3 tablas en models.py
  │         Depende de: Paso 1 (tipos conceptuales alineados)
  │
  ▼
Paso 3 ─── Migración Alembic (C)
  │         alembic revision --autogenerate
  │         Depende de: Paso 2 (modelos definidos)
  │         Validar: alembic upgrade head → tablas creadas
  │
  ▼
Paso 4 ─── Colector smart_money.py (D)
  │         Clase SmartMoneyCollector con 4 métodos async
  │         Depende de: Paso 1 (schemas para retorno)
  │         Validar: test manual contra API real (curl o pytest)
  │
  ▼
Paso 5 ─── Queries smart_money_queries.py (E)
  │         Upsert + read helpers
  │         Depende de: Paso 1 (schemas), Paso 2 (modelos), Paso 3 (tablas en BD)
  │
  ▼
Paso 6 ─── Tick logic smart_money_tick.py (F)
  │         Función principal + helpers de matching temporal
  │         Depende de: Paso 4 (colector), Paso 5 (queries)
  │
  ▼
Paso 7 ─── Integración en worker (G)
  │         Registrar job APScheduler de 1 minuto
  │         Depende de: Paso 6 (función smart_money_tick)
  │         Validar: make up → logs muestran ticks cada minuto
  │
  ▼
Paso 8 ─── Tests (H, I, J)
            Tests unitarios + integración
            Depende de: Pasos 4, 5, 6 completados
```

### 4. Dependencias entre pasos

```
A (schemas) ──────────────────────┐
  │                                │
  ▼                                ▼
B (models) ───► C (migration)    D (collector)
  │               │                │
  ▼               ▼                │
  E (queries) ◄───┘                │
  │                                │
  ▼                                │
  F (tick logic) ◄─────────────────┘
  │
  ▼
  G (integración worker)
  │
  ▼
  H, I, J (tests) ← pueden escribirse en paralelo con los pasos 4-7
```

**Pasos paralelizables:**
- Paso 4 (colector) y Paso 5 (queries) pueden desarrollarse en paralelo después de Pasos 1-3
- Tests H, I, J pueden escribirse en paralelo entre sí

**Dependencias duras:**
- B requiere A (schemas definen la forma de datos)
- C requiere B (auto-genera desde modelos)
- E requiere B + C (modelos + tablas existen)
- F requiere D + E (usa colector y queries)
- G requiere F (importa smart_money_tick)

### 5. Tests necesarios

#### H. `apps/ml/tests/test_smart_money_collector.py` (unitarios, ~120 líneas)

Mock httpx responses. Patrón: igual que `test_collectors_new.py`.

| Test | Qué valida |
|------|------------|
| `test_fetch_active_markets_parses_events` | Parsea respuesta de Gamma API correctamente |
| `test_fetch_active_markets_empty` | Retorna lista vacía si no hay eventos |
| `test_fetch_holders_both_outcomes` | Parsea holders de Up y Down |
| `test_fetch_holders_empty_market` | Retorna lista vacía si mercado sin holders |
| `test_fetch_trader_stats_found` | Parsea PnL/vol/rank del leaderboard |
| `test_fetch_trader_stats_not_found` | Retorna None si wallet no existe |
| `test_fetch_market_outcome_resolved` | Detecta outcome correcto (Up=1, Down=0) |
| `test_fetch_market_outcome_unresolved` | Retorna None si mercado no cerrado |
| `test_retry_on_http_error` | Reintenta con backoff ante 5xx |

#### I. `apps/ml/tests/test_smart_money_tick.py` (unitarios, ~100 líneas)

Mock colector + DB. Patrón: igual que `test_worker.py`.

| Test | Qué valida |
|------|------------|
| `test_match_snapshot_offset_exact` | Match correcto para cada offset definido |
| `test_match_snapshot_offset_within_tolerance` | Match con ±30s de tolerancia |
| `test_match_snapshot_offset_no_match` | None cuando no hay match |
| `test_smart_money_tick_takes_snapshot` | Tick completo: fetch → enrich → persist |
| `test_smart_money_tick_skips_existing` | No duplica snapshot que ya existe |
| `test_smart_money_tick_resolves_outcomes` | Resuelve mercados cerrados |
| `test_stale_wallets_refreshed` | Solo llama leaderboard para wallets stale |
| `test_collector_failure_non_fatal` | Error en un mercado no afecta los demás |

#### J. `apps/ml/tests/test_smart_money_queries.py` (integración, ~100 líneas)

Contra PostgreSQL real. Patrón: igual que `test_queries.py` (session fixture con rollback).

| Test | Qué valida |
|------|------------|
| `test_upsert_market_snapshot` | Insert + retorna UUID |
| `test_upsert_market_snapshot_dedup` | ON CONFLICT actualiza precios |
| `test_insert_holder_snapshots` | Vincula holders a snapshot_id |
| `test_upsert_trader_stats` | Insert nuevo + update existente |
| `test_upsert_trader_stats_updates_timestamp` | last_updated cambia al upsert |
| `test_get_stale_wallets` | Filtra correctamente por max_age |
| `test_get_unresolved_markets` | Solo retorna mercados cerrados sin outcome |
| `test_update_market_outcome` | Actualiza todos los snapshots de un condition_id |
| `test_snapshot_exists` | True/False correcto |

## Progreso

| Fecha | Agente | Update |
|-------|--------|--------|
| 2026-02-23 | Fulcrum | Spec inicial creada |
| 2026-02-23 | Claude | Paso 1 (A): Added 3 Pydantic schemas to schemas.py — MarketSnapshotData, HolderSnapshotData, TraderStatsData |
| 2026-02-23 | Claude | Paso 2 (B): Added 3 SQLAlchemy models to models.py — PolymarketMarketSnapshot, PolymarketHolderSnapshot, PolymarketTraderStats |
| 2026-02-23 | Claude | Paso 3 (C): Created Alembic migration 001_add_smart_money_tables.py (not executed per instructions) |
| 2026-02-23 | Claude | Paso 4 (D): Created smart_money.py collector — fetch_active_markets, fetch_holders, fetch_trader_stats, fetch_market_outcome |
| 2026-02-23 | Claude | Paso 5 (E): Created smart_money_queries.py — upsert/read helpers for all 3 tables, dedup, stale wallet detection |
| 2026-02-23 | Claude | Paso 6 (F): Created smart_money_tick.py — tick logic with offsets in seconds, tolerance matching, outcome resolution |
| 2026-02-23 | Claude | Paso 7 (G): Integrated smart_money_tick as 1-min APScheduler job in collector.py |
| 2026-02-23 | Claude | Paso 8 (H,I,J): Created test_smart_money_collector.py (9 tests), test_smart_money_tick.py (10 tests), test_smart_money_queries.py (12 tests) |
| 2026-02-25 | Claude | Migration executed: stamped smart_money_001 (tables already existed). Fixed lint (unused import in test, ruff format). Fixed mypy (2 smart money type errors). Added ESLint flat config for web. Collector restarted — smart_money_tick running, first snapshot captured: 40 holders, 40 traders. |
