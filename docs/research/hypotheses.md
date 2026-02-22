# Hypotheses Backlog

Ideas pendientes de probar, priorizadas. Antes de implementar algo nuevo, revisar que no se haya probado ya en `log.md`.

**Estados:** 🧪 En prueba | ⏳ Pendiente | ✅ Confirmada | ❌ Refutada

---

## Activas / Próximas

- [ ] **H-001: Régimen de mercado como feature**
  - Idea: HMM de 2-3 estados (bull/bear/sideways) sobre returns + volatilidad, usado como feature categórica
  - Justificación: Un modelo único promedia dinámicas opuestas (momentum vs reversión). El régimen separa contextos.
  - Prioridad: **Alta** — bajo coste de implementar, potencialmente alto impacto
  - Estado: ⏳ — EXP-002 (#5), EXP-005 (**#1** con 6.7% importancia en 18 features). Señal contribuyente confirmada, pero modelo global aún marginal.
  - Implementación: `src/features/regime.py` (GaussianHMM 3 estados, diag covariance)

- [x] **H-002: Funding rate divergence predice reversión** → ❌ EXP-002
  - Idea: Cuando funding rate extremo (positivo o negativo), el mercado tiende a revertir
  - Justificación: Funding rate refleja apalancamiento del mercado. Extremos → liquidaciones → reversión
  - Dependencia: ~~Necesita backfill de funding rates~~ Completado (270 rates, 90 días)
  - Prioridad: ~~Alta~~ Cerrada
  - Estado: ❌ — Todas las features de funding con importancia 0 en LightGBM. Sin señal.
  - Implementación: Extendido `src/features/volume.py` con 4 features adicionales

- [x] **H-003: Order flow imbalance en ventana corta** → ❌ EXP-007
  - Idea: Ratio agresivo compra/venta en ventanas de 5-15min predice dirección inmediata
  - Justificación: Mide presión real de mercado, no indicadores derivados
  - Resultado: 7 features OFI (ofi_5m/15m/30m/60m, momentum, extreme, volume_spike) desde 5m klines. Combined 25 features → LightGBM 51.8%/0.517 AUC (peor que baseline 52.7%/0.528). OFI solas → 50.0% (coin flip).
  - Nota: Las features son activas (4-5% importancia) pero no aportan señal predictiva sobre las 18 features existentes. Order flow se incorpora instantáneamente al precio en crypto.
  - Estado: ❌ Refutada

- [x] **H-004: Open interest changes como señal** → ❌ EXP-003
  - Idea: Cambios bruscos en open interest de futuros preceden movimientos
  - Resultado: oi_change_1h/4h/24h e oi_current con importancia = 0 en EXP-003 (2017 muestras, 10 folds)
  - Estado: ❌ Refutada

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

- [x] **H-007: Google Trends como feature de sentimiento** → ❌ EXP-003
  - Idea: Rolling mean de búsquedas "Bitcoin" en Google Trends. Signal = interest > media 7d
  - Resultado: gt_interest, gt_interest_ma7, gt_interest_zscore con importancia = 0 en EXP-003
  - Nota: Datos diarios no son granulares suficiente para predecir movimientos horarios. El paper de Frontiers usa datos a mayor escala temporal.
  - Estado: ❌ Refutada (resolución diaria insuficiente para predicción 1h)

- [ ] **H-008: Ensemble de modelos heterogéneos**
  - Idea: Combinar LightGBM + LSTM + GRU con weighted voting
  - Justificación: Mismo paper muestra ensemble (FNN 0.4 + LSTM 0.3 + GRU 0.3) supera ampliamente modelos individuales
  - Dependencia: Requiere implementar modelos secuenciales (LSTM/GRU) — más complejo
  - Prioridad: **Media** — alto potencial pero alto coste de implementación
  - Estado: ⏳

- [x] **H-009: Feature selection agresivo + ventanas de entrenamiento más cortas** → ⏳ EXP-005/006
  - Idea: (A) Reducir de 68 a 18 features seleccionadas. (B) Probar train_window=240h vs 720h.
  - **Resultado Parte A (EXP-005):** 18 features → LogReg 50.9%/0.514 AUC, LightGBM 50.8%/0.508 AUC. Mejora vs EXP-003 baseline (48.8%/0.500). regime_transition_prob es feature #1.
  - **Resultado Parte B (EXP-006):** LightGBM 240h → **52.7%/0.528 AUC** (mejor resultado global). LogReg estable ~51%.
  - **Conclusión:** Feature selection mejora el modelo (+2pp). Ventana corta beneficia a LightGBM (+1.9pp más). Pero no cruza 53% acc ni 0.55 AUC — señal marginal.
  - Estado: ⏳ Parcialmente confirmada — mejora real pero insuficiente para edge tradeable

- [x] **H-010: Cross-asset features (ETH, S&P 500, DXY, oro)** → ❌ EXP-003
  - Idea: Usar precio/returns de activos correlacionados como features.
  - Resultado: Importancia marginal (pequeña presencia en top features) pero no mejora el modelo agregado. Accuracy 48.8% vs 49.4% baseline.
  - Nota: Señal puede existir pero se pierde con 68 features totales. Pendiente re-evaluar con feature selection.
  - Estado: ❌ Refutada (en configuración actual con 68 features)

- [ ] **H-011: Autocorrelación de retornos horarios (secuencia)** → ⏳ EXP-004 (re-run 180d)
  - Idea: Los últimos N retornos horarios de BTC contienen señal para predecir dirección de la hora siguiente. Input puro: `[r_{t-N}, ..., r_{t-1}]` → P(subida)
  - Resultado original (21d): REFUTADA — 52.7% accuracy < 54.7% majority baseline. Datos insuficientes.
  - **Resultado re-run (180d, 4,320 klines, 23 folds):** LogReg N=6 → 52.2% acc, AUC 0.531 sobre baseline 50.1%. Señal débil pero consistente (lineal, corto plazo ~6h). Marginalmente significativo (p≈0.01 una cola, ~0.10 tras Bonferroni).
  - Estado: ⏳ Inconclusa — señal débil real pero insuficiente sola para trading. Evaluar como feature complementaria.

## Refutadas

- [x] **H-000: Indicadores técnicos estándar predicen BTC 1h** → ❌ EXP-001
  - 32 features técnicas + temporales. Accuracy 49.4%, ROC-AUC 0.505. Coin flip.

- [x] **H-002: Funding rate divergence predice reversión** → ❌ EXP-002
  - 6 funding features (rate, zscore, ma, change, extreme, cumulative_3d). Todas con importancia 0.

- [x] **H-003: Order flow imbalance en ventana corta** → ❌ EXP-007
  - 7 features OFI (5m/15m/30m/60m, momentum, extreme, volume_spike). Combined 25 → 51.8%/0.517 AUC (peor que 52.7% baseline). OFI sola → 50.0%. Sin señal.

- [ ] **H-011: Autocorrelación de retornos horarios** → ⏳ EXP-004 (re-run 180d)
  - Re-run con 4,320 klines: LogReg N=6 → 52.2% acc, AUC 0.531 (baseline 50.1%). Señal débil, inconclusa.
