# Hypotheses Backlog

Ideas pendientes de probar, priorizadas. Antes de implementar algo nuevo, revisar que no se haya probado ya en `log.md`.

**Estados:** 🧪 En prueba | ⏳ Pendiente | ✅ Confirmada | ❌ Refutada

---

## Activas / Próximas

- [ ] **H-001: Régimen de mercado como feature**
  - Idea: HMM de 2-3 estados (bull/bear/sideways) sobre returns + volatilidad, usado como feature categórica
  - Justificación: Un modelo único promedia dinámicas opuestas (momentum vs reversión). El régimen separa contextos.
  - Prioridad: **Alta** — bajo coste de implementar, potencialmente alto impacto
  - Estado: ⏳ — EXP-002 muestra importancia (#5 regime_transition_prob) pero datos insuficientes para confirmar
  - Implementación: `src/features/regime.py` (GaussianHMM 3 estados, diag covariance)

- [x] **H-002: Funding rate divergence predice reversión** → ❌ EXP-002
  - Idea: Cuando funding rate extremo (positivo o negativo), el mercado tiende a revertir
  - Justificación: Funding rate refleja apalancamiento del mercado. Extremos → liquidaciones → reversión
  - Dependencia: ~~Necesita backfill de funding rates~~ Completado (270 rates, 90 días)
  - Prioridad: ~~Alta~~ Cerrada
  - Estado: ❌ — Todas las features de funding con importancia 0 en LightGBM. Sin señal.
  - Implementación: Extendido `src/features/volume.py` con 4 features adicionales

- [ ] **H-003: Order flow imbalance en ventana corta**
  - Idea: Ratio agresivo compra/venta en ventanas de 5-15min predice dirección inmediata
  - Justificación: Mide presión real de mercado, no indicadores derivados
  - Dependencia: Binance tiene datos de trades agresivos en klines (taker_buy_volume ya lo tenemos)
  - Nota: buy_sell_ratio (EXP-001) ya captura algo de esto y no funcionó a 1h. Probar ventanas más cortas.
  - Prioridad: **Media**
  - Estado: ⏳

- [ ] **H-004: Open interest changes como señal**
  - Idea: Cambios bruscos en open interest de futuros preceden movimientos
  - Justificación: OI subiendo + precio subiendo = convicción. OI subiendo + precio bajando = short squeeze inminente
  - Dependencia: Necesita endpoint de Binance Futures API para OI
  - Prioridad: **Media**
  - Estado: ⏳

- [ ] **H-005: Liquidaciones como señal contraria**
  - Idea: Cascadas de liquidaciones agotan momentum y preceden reversión
  - Dependencia: Binance liquidation stream o datos de Coinglass
  - Prioridad: **Media-baja** (datos más difíciles de obtener)
  - Estado: ⏳

- [ ] **H-006: Volatilidad implícita (opciones Deribit)**
  - Idea: IV crush o spike predice calma/tormenta en spot
  - Dependencia: API de Deribit
  - Prioridad: **Baja** (complejidad alta)
  - Estado: ⏳

## Refutadas

- [x] **H-000: Indicadores técnicos estándar predicen BTC 1h** → ❌ EXP-001
  - 32 features técnicas + temporales. Accuracy 49.4%, ROC-AUC 0.505. Coin flip.

- [x] **H-002: Funding rate divergence predice reversión** → ❌ EXP-002
  - 6 funding features (rate, zscore, ma, change, extreme, cumulative_3d). Todas con importancia 0.
