# Sprint 5 Live Trading — Postmortem
**Fecha:** 2026-03-15  
**Duración del piloto:** ~6 horas (03:42–08:44 UTC)  
**Resultado:** 7 trades reales, 3W/4L, **-$7.29 neto**  
**Decisión:** Live trading pausado. Causa raíz: modelo sin edge real.

---

## 1. Leakage en `price_momentum` — EXP-017 AUC inflado

### Problema
`compute_evolution_features()` calculaba `price_momentum` como delta entre el **primer y último snapshot** del mercado:

```python
result["sm5_price_momentum"] = last["up_price"] - first["up_price"]
```

El último snapshot es el de **cierre del mercado**, cuando el precio ya refleja el resultado (0.05 si ganó Down, 0.95 si ganó Up). Esto significa que `price_momentum` era esencialmente el outcome con ruido — leakage directo del futuro.

El modelo aprendió esta señal como la más importante (coef=0.45), lo que inflaba el AUC a 0.664.

### Impacto
- EXP-017 AUC 0.664 → AUC real sin leakage: **0.50 (sin edge)**
- En live trading la feature es siempre 0 porque apostamos en T-10min (precio aún estable), mientras el modelo fue entrenado con snapshots de T-0 (precio ya resuelto)
- 7 trades reales ejecutados sin edge real → equivalente a apostar al azar

### Fix aplicado
`smart_money_5m_loader.py`: usar solo los **primeros 2 snapshots** para evolution features:
```python
feats.update(compute_evolution_features(evo_snaps[:2]))  # NO evo_snaps (first→last)
```

### Regla para el futuro
> **NUNCA usar snapshots posteriores al momento de apuesta en las features de entrenamiento.** Los evolution features deben calcularse con snapshots disponibles en T-apuesta, no T-cierre.

---

## 2. Mismatch de wallet — signature_type incorrecto

### Problema
Polymarket usa una **proxy wallet** (Gnosis Safe, tipo 2) distinta de la wallet MetaMask del usuario:

- **MetaMask signer:** `0x7A829ef1f70e88Dc3b0e51dF1D723b6aE26D1009` (firma transacciones)
- **Proxy wallet (funder):** `0x61Eed7095b4Fd4EC3250e635E331E419D005CF68` (tiene los fondos USDC)

El cliente CLOB fue inicializado con `signature_type=1` (POLY_PROXY) cuando debía ser `signature_type=2` (GNOSIS_SAFE). Esto causó:
- `InsufficientFundsError` aunque la wallet tenía $276 USDC
- Balance reportado: $0

### Fix
```python
client = ClobClient(host, key="0x" + private_key, chain_id=137,
                    signature_type=2,           # GNOSIS_SAFE
                    funder=POLYMARKET_FUNDER_ADDRESS)
```

### Regla para el futuro
> Polymarket crea automáticamente una Gnosis Safe proxy wallet para cada usuario. La dirección mostrada en polymarket.com **es la proxy, no la EOA**. Siempre usar `signature_type=2` y `funder=<proxy_address>`.

---

## 3. Settlement bloqueado — status "settled" no se actualizaba

### Problema
`settle_live_trade()` actualizaba `outcome`, `pnl` y `settled_at` pero **no actualizaba `status`**:

```python
# BUG: faltaba status="settled"
.values(outcome=outcome, pnl=pnl, settled_at=datetime.now(UTC))
```

El Risk Manager contaba los trades settled como "abiertos" (status="open"/"LIVE"), bloqueando nuevas apuestas con `"3 open trades, max is 3"`.

### Fix
```python
.values(outcome=outcome, pnl=pnl, settled_at=datetime.now(UTC), status="settled")
```

### Regla para el futuro
> Al liquidar un trade, actualizar SIEMPRE `status="settled"` junto con `outcome`, `pnl` y `settled_at`.

---

## 4. Settlement no cogía todos los estados

### Problema
`get_unsettled_trades()` solo retornaba trades con `status="filled"`:

```python
stmt = select(LiveTrade).where(LiveTrade.status == "filled", ...)
```

Los trades reales tienen status `"LIVE"`, `"open"`, o `"pending"` (nunca llegan a "filled" porque `get_order()` devuelve `None` cuando la orden ya no existe en el CLOB).

### Fix
```python
stmt = select(LiveTrade).where(
    LiveTrade.status.in_(["filled", "open", "LIVE", "pending"]), ...
)
```

---

## 5. Settlement dependía del snapshot DB — delay de minutos

### Problema
El settlement buscaba el outcome en `polymarket_market_snapshots` (tabla local), que se popula cuando el collector recoge el siguiente snapshot. Si el collector tardaba o fallaba, los trades quedaban sin liquidar indefinidamente.

### Fix
Consultar el **CLOB API directamente** para obtener el outcome en tiempo real:

```python
def _fetch_outcome_from_clob(condition_id: str) -> int | None:
    resp = httpx.get(f"https://clob.polymarket.com/markets/{condition_id}")
    market = resp.json()
    if not market.get("closed"):
        return None
    tokens = market.get("tokens", [])
    winner_map = {t["outcome"].lower(): t.get("winner") for t in tokens}
    if winner_map.get("up") is True:
        return 1
    if winner_map.get("down") is True:
        return 0
```

El snapshot DB se mantiene como fallback.

---

## 6. `live_trading_tick` como función síncrona en AsyncIOScheduler

### Problema
`collector.py` usa `AsyncIOScheduler`. Las funciones registradas como jobs deben ser `async def`. Al registrar `run_tick` (sync) directamente, el scheduler la ejecutaba pero bloqueaba el event loop o la ignoraba silenciosamente.

Síntoma: los logs no mostraban ejecución del job `live_trading_tick`.

### Fix
Envolver en async con `run_in_executor`:
```python
async def live_trading_tick() -> None:
    await asyncio.get_event_loop().run_in_executor(None, _live_trading_tick_sync)
```

### Regla para el futuro
> Todo job registrado en `AsyncIOScheduler` debe ser `async def`. Las funciones síncronas deben envolverse con `run_in_executor`.

---

## 7. Variables de entorno de trading ausentes en el collector

### Problema
`POLYMARKET_PRIVATE_KEY`, `POLYMARKET_FUNDER_ADDRESS`, `LIVE_TRADING_ENABLED` y otros parámetros solo estaban configurados en el servicio `ml-api` de docker-compose. El scheduler corre en el servicio `collector`, que no tenía estas variables.

Consecuencia: el scheduler ejecutaba el job pero fallaba silenciosamente al intentar autenticarse con Polymarket.

### Fix
Añadir todas las variables de trading al servicio `collector` en `docker-compose.yml`.

### Regla para el futuro
> Verificar que **cada servicio que ejecuta código** tiene las variables de entorno necesarias. No asumir que están disponibles por estar en otro servicio del mismo compose.

---

## 8. Bankroll calculado de paper_trades en vez del saldo real

### Problema
`_get_bankroll()` sumaba PnL de `paper_trades` (trades simulados) y lo añadía a `STARTING_BANKROLL=1000`, reportando ~$910-$998 aunque el saldo real era $267.

### Fix
Consultar el balance on-chain vía CLOB API:
```python
result = client.get_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
balance = int(result["balance"]) / 1_000_000  # 6 decimales USDC
```

---

## 9. Mínimo de apuesta en Polymarket — tokens, no dólares

### Problema
Se intentó apostar $2, error: `"Size (2) lower than the minimum: 5"`.

Había dos bugs encadenados:
1. `place_order` pasaba `size_usd` directamente a `OrderArgs.size`, pero `OrderArgs.size` espera **tokens (shares)**, no USD. `$2 → 2 tokens`, que está por debajo del mínimo de 5.
2. El mínimo de Polymarket es **5 tokens**, no 5 dólares. A precio 0.495: `5 × $0.495 = $2.47 USD`.

### Fix
```python
# OrderArgs.size es en tokens (shares)
size_tokens = round(size_usd / price, 2)
order_args = OrderArgs(token_id=..., price=price, size=size_tokens, ...)
```
`min_bet` dinámico: `dynamic_min = max(min_bet, 5 * price + 0.01)` ≈ $2.50 a precio par.

### Regla para el futuro
> `OrderArgs.size` siempre en tokens. Convertir: `size_tokens = size_usd / price`. El mínimo es 5 tokens (~$2.50 a precio 0.50).

---

## 10. `price_momentum` siempre 0 en live — mismatch train/live

### Problema (adicional al leakage)
Incluso corrigiendo el leakage, `price_momentum` en live es ≈0 porque:
- En T-10 antes de cierre, el precio está estable en ~0.495-0.505
- Solo se mueve en los últimos 1-2 minutos cuando el resultado es evidente
- La feature no aporta señal real en el momento de apuesta

### Implicación
El modelo depende principalmente de una feature que no tiene señal en el momento de uso. Hay que explorar features que sí varíen en T-10: BTC momentum, holder positioning, funding rate.

---

---

## 11. Features con dato ausente — imputación incorrecta con 0

### Problema
`smart_money_5m_loader.py` imputa features ausentes con 0:
```python
row = [feats.get(name, 0.0) or 0.0 for name in clean_feature_names]
```

Esto es correcto para features calculadas (el 0 tiene significado real). Pero es incorrecto para features de nuevas fuentes de datos que aún no tienen historial (order book, Deribit, liquidaciones): el modelo aprende "0 = valor normal" cuando en realidad "0 = dato ausente".

### Cuándo ocurre
- Se añade una nueva feature a FEATURE_NAMES antes de tener datos históricos
- El training set incluye periodos donde esa feature no existía (valor 0 por ausencia)
- El modelo aprende una correlación espuria entre feature=0 y el outcome

### Reglas para features nuevas

**Opción A — Sin historial suficiente:** Excluir la feature del training hasta tener ≥30 días de datos reales. Añadirla a `PNL_FEATURES` o lista similar de exclusión temporal.

**Opción B — Con historial parcial:** Filtrar el training set para usar solo el periodo donde la feature tiene cobertura real. Añadir un parámetro `training_start_date` al loader.

**Opción C — Dato faltante ocasional:** Imputar con mediana del training set (no con 0). Usar `sklearn.impute.SimpleImputer(strategy='median')` en el pipeline.

### Aplicación a EXP-018
- **btc_basis**: válido — BTCUSDT_PERP tiene backfill de 180 días, cobertura casi completa
- **order book, Deribit, liquidaciones**: NO incluir en training hasta tener 30+ días de datos reales. Usar Opción A hasta entonces.

### Regla definitiva
> Antes de añadir una feature nueva al modelo, verificar que tiene cobertura real en >80% del periodo de training. Si no, excluirla con un comentario explicando cuándo estará lista.

---

## 12. Inference/Training code divergence — fixes not mirrored

### Problema
Fixes applied to the training loader (`smart_money_5m_loader.py`) during postmortem #1 were **not mirrored** in the inference code paths (`inference.py`, `paper_trading_tick.py`, `trading_helpers.py`). This created 4 CRITICAL train/inference mismatches:

1. **CRITICAL-1:** `inference.py` used `end_date` (market close time) for BTC context features instead of `snapshot_time`
2. **CRITICAL-2:** `inference.py` used all snapshots for evolution features instead of `evo_snaps[:2]`
3. **CRITICAL-3:** `inference.py` + `paper_trading_tick.py` included PnL-leaky features (used `FEATURE_NAMES` instead of `CLEAN_FEATURES`)
4. **CRITICAL-4:** `trading_helpers.py` did not call `compute_basis_features()` — basis features defaulted to 0.0 at inference

### Impacto
- Paper trading predictions used different feature computation than training — model predictions were unreliable
- Basis features (sm5_btc_basis, sm5_btc_basis_change_15m, sm5_btc_funding_premium) always 0.0 at inference despite having real values during training
- Feature vector dimension mismatch risk (21 vs 17 features) between code paths

### Fix aplicado
- `inference.py`: use `last_snap_time` (not `end_date`) for BTC context and kline queries
- `inference.py`: `compute_evolution_features(evo_snaps[:2])`
- `inference.py`: return only `CLEAN_FEATURES` (exclude PnL features)
- `paper_trading_tick.py`: import and use `CLEAN_FEATURES` from inference
- `trading_helpers.py`: added `fetch_perp_klines()` + `compute_basis_features()` call
- Created `scripts/verify_feature_parity.py` — automated parity check between training and inference
- Added Training/Inference Parity Checklist to audit report

### Regla para el futuro
> **Any fix to the training feature pipeline MUST be mirrored in ALL inference code paths.** Run `python scripts/verify_feature_parity.py` after any feature engineering change to verify parity.

---

## Resumen de deuda técnica pendiente

| # | Problema | Estado |
|---|----------|--------|
| EXP-018 | Retrain sin leakage, buscar señal real en T-10 | Pendiente |
| EXP-012 | Retrain MTF (mejor resultado limpio: AUC 0.534) con 13 meses | Pendiente |
| Datos on-chain | BTC on-chain metrics como señal pre-mercado | Pendiente |
| Deribit IV | Implied volatility como señal de dirección | Pendiente |
| Binance top-trader L/S | Necesita 60+ días para validar con suficientes folds | Pendiente |

---

## Lecciones aprendidas

1. **Validar features en producción antes de live trading.** Imprimir valores de features reales en el momento de apuesta y verificar que no son todos 0.
2. **Revisar la distribución temporal del training set.** Si entrenas con datos de T-0 (cierre) pero usas el modelo en T-10, las features pueden ser completamente distintas.
3. **AUC alto en CV no garantiza edge real.** Siempre preguntarse: "¿esta feature estaría disponible en el momento de apuesta?"
4. **Probar el pipeline completo en paper antes de live.** Incluyendo verificar qué valores tienen las features en vivo.
5. **Establecer un "feature audit" como paso obligatorio** antes de registrar cualquier modelo como candidato a producción.
