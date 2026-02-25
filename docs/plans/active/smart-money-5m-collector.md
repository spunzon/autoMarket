# Plan: Smart Money 5-Minute BTC Collector

**Status:** complete
**Sprint:** Post-Sprint 3 (extensión de H-025)
**Created:** 2026-02-25

## Contexto

La implementación del colector de smart money para mercados horarios (series_id=10114) está completa y funcionando en producción. Sin embargo, los mercados horarios solo generan ~24 puntos de datos por día. Polymarket también ofrece **mercados de 5 minutos** para BTC ("BTC Up or Down 5m"), que generan ~288 mercados por día — **12× más datos** para entrenar el modelo.

### Descubrimiento API

- **Series ID (5m):** `10684`
- **Slug:** `btc-up-or-down-5m`
- **Título formato:** "Bitcoin Up or Down - December 18, 1:15AM-1:20AM ET"
- **Resolución:** Chainlink BTC/USD oracle (`data.chain.link/streams/btc-usd`)
- **Outcomes:** Binary — "Up" (precio final ≥ precio inicial) / "Down"
- **Endpoints:** Mismos que hourly (Gamma API para discovery, Data API para holders/leaderboard)
- **Volumen 24h (serie):** ~$17M

### Diferencias clave vs mercados horarios

| Aspecto | Hourly (10114) | 5-Minute (10684) |
|---------|----------------|------------------|
| Duración mercado | 1 hora | 5 minutos |
| Mercados/día | ~24 | ~288 |
| Resolución | Binance BTC/USDT | Chainlink BTC/USD |
| Volumen típico | ~$3K-5K/mercado | ~$60/mercado (menor) |
| Lead time | ~2 días | Por determinar |
| Holders típicos | ~20/outcome | Posiblemente menos |

## Objetivo

Replicar el colector de smart money existente para mercados de 5 minutos, reutilizando la infraestructura existente (tablas, queries, trader stats). Esto proporcionará ~12× más datos de entrenamiento para features de smart money positioning.

## Diseño

### Principio: Máxima reutilización

El código existente es genérico — no hay nada específico de "hourly" en las tablas, queries, o schemas. La estrategia es:

1. **Parametrizar** `SmartMoneyCollector` para aceptar cualquier `series_id`
2. **Crear nuevo tick** `smart_money_5m_tick.py` con offsets apropiados para 5 min
3. **Añadir columna** `series_id` a `polymarket_market_snapshots` para filtrar por tipo
4. **Reutilizar** todo lo demás: schemas, queries, trader_stats

### Snapshot Offsets para mercados de 5 minutos

Los mercados de 5 minutos requieren offsets mucho más cortos. Con tick de 1 minuto y tolerancia de ±30s:

| Snapshot | Offset (s) | Descripción |
|----------|-----------|-------------|
| T-10min | 600 | Posicionamiento temprano (si el mercado existe) |
| T-5min | 300 | Apertura aproximada del mercado |
| T-4min | 240 | 1 min después de apertura |
| T-3min | 180 | Mitad del mercado |
| T-2min | 120 | 2 min antes del cierre |
| T-1min | 60 | Justo antes del cierre |

**6 snapshots por mercado** (vs 10 en hourly). Menor número porque la ventana es más corta y los offsets están limitados por el tick de 1 minuto.

### Rate Limits y volumen de API calls

Estimación por tick (1 minuto):
- `fetch_active_markets`: 1 call (lista todos los mercados activos de la serie 5m)
- Mercados activos simultáneos: ~2-4 (se crean poco antes de abrir)
- Snapshots por tick: 0-2 en promedio (la mayoría de ticks no coinciden con un offset)
- Calls `/holders` por snapshot: 1
- Calls `/v1/leaderboard`: solo wallets stale (misma cache que hourly)

**Total estimado:** ~2-6 API calls por minuto en picos. Muy por debajo de cualquier rate limit razonable.

### Reutilización de tabla `polymarket_trader_stats`

Los traders de 5-min markets son potencialmente los mismos que los de hourly. La tabla `polymarket_trader_stats` ya deduplica por wallet, así que los stats se comparten automáticamente. Esto reduce las llamadas al leaderboard significativamente.

## Implementación

### Archivos a modificar/crear

| # | Archivo | Acción | Descripción |
|---|---------|--------|-------------|
| A | `apps/ml/src/data/collectors/smart_money.py` | Modificar | Parametrizar `series_id` en constructor |
| B | `apps/ml/src/data/db/models.py` | Modificar | Añadir columna `series_id` a `PolymarketMarketSnapshot` |
| C | `apps/ml/alembic/versions/002_add_series_id_column.py` | Crear | Migración: ADD COLUMN series_id + backfill '10114' |
| D | `apps/ml/src/data/db/smart_money_queries.py` | Modificar | Pasar `series_id` en `upsert_market_snapshot` |
| E | `apps/ml/src/workers/smart_money_5m_tick.py` | Crear | Tick para mercados 5m (offsets cortos) |
| F | `apps/ml/src/workers/collector.py` | Modificar | Registrar tercer job APScheduler |
| G | `apps/ml/tests/test_smart_money_5m_tick.py` | Crear | Tests unitarios del nuevo tick |
| H | `apps/ml/src/data/schemas.py` | Modificar | Añadir `series_id` a `MarketSnapshotData` |

### Paso 1 — Parametrizar SmartMoneyCollector (A)

Cambiar la constante `BTC_HOURLY_SERIES_ID` a parámetro del constructor:

```python
# smart_money.py — cambios mínimos

class SmartMoneyCollector:
    def __init__(
        self,
        series_id: str = "10114",  # Default: hourly (backwards compatible)
        timeout: float = 10.0,
    ) -> None:
        self.series_id = series_id
        self.timeout = timeout

    async def fetch_active_markets(self) -> list[dict[str, Any]]:
        params = {
            "series_id": self.series_id,  # Usa el parámetro en vez de constante
            ...
        }
```

**Impacto:** El tick hourly existente sigue funcionando sin cambios (usa default `"10114"`).

### Paso 2 — Añadir columna series_id al schema y modelo (B, H)

```python
# schemas.py — MarketSnapshotData
class MarketSnapshotData(BaseModel):
    condition_id: str
    market_title: str
    end_date: datetime
    snapshot_time: datetime
    hours_before_close: float
    up_price: float
    down_price: float
    volume: float
    outcome: int | None = None
    series_id: str = "10114"  # NUEVO — default para retrocompatibilidad

# models.py — PolymarketMarketSnapshot
class PolymarketMarketSnapshot(Base):
    ...
    series_id = Column(String, nullable=False, default="10114", index=True)  # NUEVO
```

### Paso 3 — Migración Alembic (C)

```python
# 002_add_series_id_column.py
def upgrade():
    op.add_column(
        "polymarket_market_snapshots",
        sa.Column("series_id", sa.String(), nullable=False, server_default="10114"),
    )
    op.create_index("ix_market_snapshots_series_id", "polymarket_market_snapshots", ["series_id"])

def downgrade():
    op.drop_index("ix_market_snapshots_series_id")
    op.drop_column("polymarket_market_snapshots", "series_id")
```

Los snapshots existentes se marcan automáticamente como `"10114"` (hourly) via `server_default`.

### Paso 4 — Actualizar queries (D)

Incluir `series_id` en `upsert_market_snapshot`:

```python
def upsert_market_snapshot(session: Session, data: MarketSnapshotData) -> str:
    row = {
        ...
        "series_id": data.series_id,  # NUEVO
    }
```

### Paso 5 — Crear smart_money_5m_tick.py (E)

```python
"""Smart money 5m tick — snapshots for 5-minute BTC markets."""

from src.data.collectors.smart_money import SmartMoneyCollector

BTC_5M_SERIES_ID = "10684"

SNAPSHOT_OFFSETS_SECONDS: list[int] = [
    600,   # T-10min
    300,   # T-5min
    240,   # T-4min
    180,   # T-3min
    120,   # T-2min
    60,    # T-1min
]
SNAPSHOT_TOLERANCE_SECONDS = 30
TRADER_STATS_MAX_AGE_HOURS = 1.0

async def smart_money_5m_tick() -> None:
    """Tick cada 1 minuto para mercados BTC 5m."""
    collector = SmartMoneyCollector(series_id=BTC_5M_SERIES_ID)
    # ... misma lógica que smart_money_tick pero con offsets diferentes
    # Reutiliza _match_snapshot_offset, _take_snapshot, _resolve_outcomes
```

**Decisión de diseño: ¿Duplicar o importar la lógica del tick?**

Opción recomendada: **Extraer la lógica común** a funciones reutilizables en un módulo base, e importarlas desde ambos ticks. Esto evita duplicar ~100 líneas de `_process_market`, `_take_snapshot`, `_resolve_outcomes`.

```
smart_money_tick_base.py   # funciones genéricas (process_market, take_snapshot, resolve)
smart_money_tick.py        # tick hourly: importa base + define offsets hourly
smart_money_5m_tick.py     # tick 5m: importa base + define offsets 5m
```

Alternativa más simple: importar directamente las funciones privadas de `smart_money_tick.py` y solo redefinir las constantes. Menos limpio pero funciona sin crear archivos nuevos.

### Paso 6 — Registrar en collector.py (F)

```python
from src.workers.smart_money_5m_tick import smart_money_5m_tick

scheduler.add_job(
    smart_money_5m_tick,
    trigger="interval",
    minutes=1,
    id="smart_money_5m_tick",
    next_run_time=datetime.now(UTC),
)
```

### Paso 7 — Tests (G)

| Test | Qué valida |
|------|------------|
| `test_5m_offsets_defined` | 6 offsets, todos < 600s |
| `test_5m_match_offset_exact` | Match correcto para cada offset |
| `test_5m_match_offset_tolerance` | ±30s tolerance funciona |
| `test_5m_tick_uses_correct_series_id` | collector se crea con "10684" |
| `test_5m_tick_takes_snapshot` | Flujo completo: fetch → enrich → persist |
| `test_5m_tick_skips_existing` | No duplica snapshots |
| `test_collector_series_id_parametrized` | SmartMoneyCollector acepta series_id custom |
| `test_series_id_in_market_snapshot` | series_id se persiste correctamente |

### Orden de ejecución

```
Paso 1 ─── Parametrizar collector (A)
  │         Cambio mínimo, backwards compatible
  │
  ▼
Paso 2 ─── Schema + modelo (B, H)
  │         Añadir series_id con default
  │
  ▼
Paso 3 ─── Migración Alembic (C)
  │         ADD COLUMN + backfill + index
  │         Validar: alembic upgrade head
  │
  ▼
Paso 4 ─── Actualizar queries (D)
  │         Incluir series_id en upsert
  │
  ▼
Paso 5 ─── Crear 5m tick (E)
  │         Lógica principal del nuevo tick
  │         Depende de: A (collector parametrizado), D (queries actualizadas)
  │
  ▼
Paso 6 ─── Integrar en worker (F)
  │         Registrar APScheduler job
  │
  ▼
Paso 7 ─── Tests (G)
  │         Unitarios + integración
  │
  ▼
Paso 8 ─── Validación final
            make validate + docker test + logs
```

### Dependencias

```
A (collector) ──► E (5m tick)
B (modelo) ──► C (migración) ──► D (queries) ──► E (5m tick)
H (schema) ──► D (queries)
E (5m tick) ──► F (worker)
Todo ──► G (tests) ──► Paso 8 (validación)
```

## Escalation Items

- [ ] **Offsets finales:** Los offsets propuestos (T-10m a T-1m) son una estimación. Tras 24h de datos reales, verificar:
  - ¿Cuántos mercados existen con >10min de anticipación? Si pocos, eliminar T-10min.
  - ¿Los holders cambian significativamente entre T-5m y T-1m? Si no, reducir snapshots.
- [ ] **Volumen de mercados 5m:** El volumen por mercado es ~$60 (vs ~$3K hourly). ¿Hay suficientes holders para que los datos sean útiles? Si consistentemente <5 holders, puede no valer la pena.

## Riesgos

1. **Baja liquidez:** Los mercados de 5m tienen mucho menos volumen que los hourly. Puede haber pocos o ningún holder, haciendo los snapshots vacíos.
   - **Mitigación:** Monitorear los primeros días. Si <3 holders promedio, reevaluar.

2. **Markets no creados con suficiente anticipación:** Si los mercados 5m se crean solo 1-2 minutos antes, muchos offsets serán inútiles.
   - **Mitigación:** Los offsets tempranos (T-10m, T-5m) simplemente no se capturan si el mercado no existe aún. Sin impacto negativo.

3. **Rate limits:** Con 3 jobs de APScheduler (collect_tick, smart_money_tick, smart_money_5m_tick), las API calls aumentan.
   - **Mitigación:** El 5m tick solo hace 1 call de discovery + 0-2 snapshots por tick. Total ~2-6 calls/min adicionales.

4. **Mismos traders en ambos mercados:** Si son los mismos traders, los datos de 5m no aportan información independiente.
   - **Mitigación:** Esto es una hipótesis a verificar. Incluso si son los mismos traders, sus posiciones pueden diferir por timeframe.

## Validación

- [ ] `make validate` pasa
- [ ] Migración ejecutada: columna `series_id` existe con index
- [ ] Snapshots existentes marcados como `series_id='10114'`
- [ ] SmartMoneyCollector acepta `series_id` personalizado
- [ ] `smart_money_5m_tick` corre cada 1 min en collector
- [ ] Primeros snapshots 5m capturados con holders reales
- [ ] Tests unitarios pasan (≥8 tests nuevos)
- [ ] Hourly tick sigue funcionando sin regresión

## Estimación de datos

Con el colector de 5 minutos activo:

| Métrica | Hourly | 5-Minute | Total |
|---------|--------|----------|-------|
| Mercados/día | 24 | 288 | 312 |
| Snapshots/mercado | 10 | 6 | — |
| Snapshots/día | ~240 | ~1,728 | ~1,968 |
| Datos para training/semana | ~1,680 | ~12,096 | ~13,776 |

**12× más datos** del colector 5m. En 1 semana de recolección, tendríamos ~12K snapshots de mercados 5m con sus holders y trader stats.

## Validación

- [x] `make validate` pasa (lint + format + tests: 261/261. mypy: 21 pre-existing errors, 0 new)
- [x] Migración ejecutada: columna `series_id` existe con index y server_default='10114'
- [x] Snapshots existentes marcados como `series_id='10114'`
- [x] SmartMoneyCollector acepta `series_id` personalizado
- [x] `smart_money_5m_tick` corre cada 1 min en collector
- [x] Primeros snapshots 5m capturados: 24 active markets, 40 holders/snapshot
- [x] Tests unitarios pasan: 16 new tests (test_smart_money_5m_tick.py)
- [x] Hourly tick sigue funcionando sin regresión

## Progress Log

| Date | Agent | Update |
|------|-------|--------|
| 2026-02-25 | Claude | Plan creado. API discovery: series_id=10684, slug=btc-up-or-down-5m. Diseño: reutilizar infraestructura existente, parametrizar collector, nueva columna series_id, nuevo tick con offsets 5m. |
| 2026-02-25 | Claude | Implementación completa. Pasos 1-8 ejecutados. SmartMoneyCollector parametrizado con series_id. Lógica común extraída a smart_money_tick_base.py. 5m tick desplegado y capturando snapshots. 261 tests pasan, 0 regresiones. |
