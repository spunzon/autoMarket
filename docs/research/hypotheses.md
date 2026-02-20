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

- [ ] **H-007: Google Trends como feature de sentimiento**
  - Idea: Rolling mean de búsquedas "Bitcoin" en Google Trends. Signal = interest > media 7d
  - Justificación: Paper Frontiers AI (2026) muestra que sentiment via Google Trends contribuye significativamente al ensemble (1640% vs 304% sin él). Gratis, fácil de integrar via Pytrends API.
  - Fuente: `docs/research/sources/frontiers-btc-prediction-2025.md`
  - Prioridad: **Alta** — bajo coste, evidencia publicada
  - Estado: ⏳

- [ ] **H-008: Ensemble de modelos heterogéneos**
  - Idea: Combinar LightGBM + LSTM + GRU con weighted voting
  - Justificación: Mismo paper muestra ensemble (FNN 0.4 + LSTM 0.3 + GRU 0.3) supera ampliamente modelos individuales
  - Dependencia: Requiere implementar modelos secuenciales (LSTM/GRU) — más complejo
  - Prioridad: **Media** — alto potencial pero alto coste de implementación
  - Estado: ⏳

- [ ] **H-009: Ventanas de entrenamiento más cortas**
  - Idea: Probar train_window de 240h (~10 días) vs nuestros 720h (~30 días)
  - Justificación: Paper usa rolling window de 10 días con buenos resultados. Ventanas cortas capturan régimen actual mejor.
  - Prioridad: **Alta** — trivial de probar, solo cambiar parámetro
  - Estado: ⏳

- [ ] **H-010: Cross-asset features (ETH, S&P 500, DXY, oro)**
  - Idea: Usar precio/returns de activos correlacionados como features. BTC no se mueve en vacío.
  - Justificación: Múltiples papers y surveys confirman que cross-asset data (otros cryptos, índices, commodities) aporta señal explicativa. BTC correlaciona con risk-on/risk-off macro.
  - Datos: ETH/USDT (Binance), S&P 500 y DXY (Yahoo Finance / yfinance), Oro (Yahoo Finance)
  - Prioridad: **Alta** — datos gratuitos, fácil integración, fundamentalmente distinto a indicadores técnicos de BTC
  - Estado: ⏳

## Refutadas

- [x] **H-000: Indicadores técnicos estándar predicen BTC 1h** → ❌ EXP-001
  - 32 features técnicas + temporales. Accuracy 49.4%, ROC-AUC 0.505. Coin flip.

- [x] **H-002: Funding rate divergence predice reversión** → ❌ EXP-002
  - 6 funding features (rate, zscore, ma, change, extreme, cumulative_3d). Todas con importancia 0.
