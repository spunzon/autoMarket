# Research Log

Registro cronológico de experimentos. Cada entrada tiene ID único, hipótesis vinculada, setup, resultado y conclusión.

**Regla de oro:** Nunca borrar un resultado negativo.

---

## EXP-001 — Baseline LightGBM con indicadores técnicos
- **Fecha:** 2026-02-19
- **Hipótesis:** H-000 (implícita) — Indicadores técnicos estándar predicen dirección BTC 1h
- **Setup:**
  - Modelo: LightGBM (GradientBoostPredictor, parámetros por defecto)
  - Features: 32 (técnicos + temporales + volumen). 8 descartadas por nulls (funding_rate, pm_*, return_7d)
  - Datos: 1,992 muestras etiquetadas, BTCUSDT 1h, ~90 días (2025-11-21 → 2026-02-19)
  - Validación: Walk-forward, 9 folds (720 train / 168 test / 168 step)
  - Target: Dirección precio siguiente hora (up=1/down=0), distribución 49.2%/50.8%
- **Resultado:**
  | Métrica | Valor |
  |---------|-------|
  | Accuracy | 49.4% |
  | ROC-AUC | 0.505 |
  | Brier Score | 0.293 |
  | Log Loss | 0.806 |
- **Feature importance (top 5):** buy_sell_divergence, trades_per_minute, volume_ratio_4h, distance_to_low_24h, volatility_1h
- **Features con importancia ~0:** is_weekend, is_market_close_hour, is_europe_market_hours, is_us_market_hours, is_market_open_hour, is_asia_market_hours
- **Conclusión:** Indistinguible de azar. Indicadores técnicos estándar no tienen poder predictivo para BTC 1h. Están demasiado arbitrados.
- **Script:** `scripts/train_and_evaluate.py`
- **Siguiente:** Probar régimen de mercado como feature (H-001)

---

## EXP-002 — Regime (HMM) + Funding Rate Divergence
- **Fecha:** 2026-02-20
- **Hipótesis:** H-001 (régimen de mercado) + H-002 (funding rate divergence)
- **Setup:**
  - Modelo: LightGBM (GradientBoostPredictor, parámetros por defecto)
  - Features nuevas H-001: `regime_low_vol_prob`, `regime_high_vol_prob`, `regime_max_prob`, `regime_transition_prob` (HMM 3 estados, covariance_type=diag)
  - Features nuevas H-002: `funding_rate_ma`, `funding_rate_change`, `funding_extreme`, `funding_cumulative_3d` (+ 2 existentes: funding_rate, funding_rate_zscore)
  - Datos: 551 muestras etiquetadas, BTCUSDT 1h (misma ventana que EXP-001 pero features re-computadas)
  - Validación: Walk-forward, **1 fold** (336 train / 168 test / 168 step). Solo 1 fold por cambio en datos (EXP-001 tenía 1992 muestras, ahora 551 por re-backfill más estricto)
  - Target: 252 up (45.7%) / 299 down (54.3%)
  - 47 features totales (1 dropped: return_7d)
- **Resultado:**
  | Métrica | EXP-002 | EXP-001 (baseline) |
  |---------|---------|-------------------|
  | Accuracy | 43.5% | 49.4% |
  | ROC-AUC | 0.421 | 0.505 |
  | Brier Score | 0.329 | 0.293 |
  | Log Loss | 0.910 | 0.806 |
- **Feature importance (nuevas, por rango):**
  - `regime_transition_prob`: **#5** — el modelo la usa activamente
  - `regime_max_prob`: #14
  - `regime_low_vol_prob`: #17
  - `regime_high_vol_prob`: #23
  - `funding_rate_zscore`: #29 (leve uso)
  - `funding_rate`, `funding_rate_ma`, `funding_rate_change`, `funding_extreme`, `funding_cumulative_3d`: **#0** — sin uso
- **Problemas metodológicos:**
  - Solo 1 fold → resultados ruidosos, no comparables directamente con EXP-001 (9 folds)
  - 47 features / 336 muestras = ratio muy alto → overfitting probable
  - El re-backfill cambió el número de muestras (551 vs 1992), haciendo comparación difícil
- **Conclusiones:**
  - **H-001 (Régimen):** Features activas con importancia notable. `regime_transition_prob` es la 5ª feature más importante. Pero insufficient data para confirmar edge. **⏳ Inconcluso — requiere más datos.**
  - **H-002 (Funding):** Todas las features de funding con importancia 0. El funding rate no aporta señal para predicción BTC 1h. **❌ Refutada.**
  - **Problema fundamental:** Dataset demasiado pequeño. Necesitamos >2000 muestras con features completas para validación robusta (9+ folds).
- **Siguiente pasos:**
  1. Ampliar backfill a 180+ días para tener >2000 muestras con todas las features
  2. Feature selection (eliminar features de importancia 0) antes de añadir más
  3. Re-evaluar H-001 con más datos
  4. Probar H-003 (order flow imbalance) como alternativa a H-002

---

## EXP-003 — Full Feature Set (68 features, 180-day backfill)
- **Fecha:** 2026-02-20
- **Hipótesis:** H-004 (OI), H-007 (Google Trends), H-010 (cross-asset ETH/macro)
- **Setup:**
  - Modelo: LightGBM (GradientBoostPredictor, parámetros por defecto)
  - Features: 68 (tras descartar 4 por nulls: liq_*, return_7d)
  - Datos: 2,017 muestras etiquetadas, BTCUSDT 1h, ~180 días (2025-08-24 → 2026-02-20)
  - Validación: Walk-forward, 10 folds (720 train / 168 test / 168 step)
  - Target: 997 up (49.4%) / 1020 down (50.6%)
- **Resultado:**
  | Fold | Train | Test | Accuracy | ROC-AUC |
  |------|-------|------|----------|---------|
  | 0 | 336 | 168 | 50.6% | 0.516 |
  | 1 | 504 | 168 | 51.8% | 0.553 |
  | 2 | 672 | 168 | 46.4% | 0.454 |
  | 3 | 720 | 168 | 46.4% | 0.517 |
  | 4 | 720 | 168 | 51.2% | 0.546 |
  | 5 | 720 | 168 | 46.4% | 0.492 |
  | 6 | 720 | 168 | **54.8%** | 0.542 |
  | 7 | 720 | 168 | 50.6% | 0.501 |
  | 8 | 720 | 168 | 44.0% | 0.435 |
  | 9 | 720 | 168 | 45.8% | 0.461 |
  | **AGG** | | | **48.8%** | **0.500** |
  | Brier | | | 0.2953 | |
  | Log Loss | | | 0.8095 | |
- **Feature importance nuevas (vs baseline):**
  - `gold_return_1h`, `sp500_volatility_24h`, `eth_btc_return_diff_1h`, `eth_return_1h`, `dxy_return_1h`: pequeña importancia (algunos ##)
  - `oi_change_1h`, `oi_change_4h`, `oi_change_24h`, `oi_current`: **importancia = 0**
  - `gt_interest`, `gt_interest_ma7`, `gt_interest_zscore`: **importancia = 0**
  - `funding_*` (todos): **importancia = 0** (consistente con EXP-002)
  - `pm_*` (todos): **importancia = 0** — Polymarket solo tiene datos recientes, histórico nulo
  - `regime_*`: pequeña importancia (##) — consistente con EXP-002
- **Conclusiones:**
  - **H-004 (OI):** Importancia = 0. OI no aporta señal predictiva. **❌ Refutada.**
  - **H-007 (Google Trends):** Importancia = 0. Trends diarios no predicen movimiento horario. **❌ Refutada.**
  - **H-010 (Cross-asset):** Importancia marginal (macro volatility, ETH return). No mejora el modelo. **❌ Refutada por ahora — señal insuficiente.**
  - **General:** Más features no mejoran el modelo (48.8% vs 49.4% baseline). Alta varianza entre folds (44-54.8%). El problema es fundamental: 68 features / 720 train samples = ratio demasiado alto para LightGBM sin regularización fuerte.
  - **Hipótesis emergente:** El modelo necesita feature selection agresivo (mantener solo top ~10 features) antes de añadir más señal.
- **Siguiente pasos:**
  1. Feature selection: entrenar con solo top 10-15 features (las que consistentemente aparecen en múltiples folds)
  2. Probar H-008 (ensemble) o H-009 (ventana corta de entrenamiento)
  3. Esperar más datos de Polymarket real-time antes de evaluar features pm_*

---

## EXP-004 — Autocorrelación de retornos horarios (secuencia pura)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-011 — Los últimos N retornos horarios de BTC contienen señal para predecir dirección de la hora siguiente

### Run original (21 días — obsoleto, ver re-run abajo)
- **Setup:**
  - Input: vector flat de N retornos horarios `[r_{t-N}, ..., r_{t-1}]`, sin features externas
  - Modelos: LogReg (con StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31)
  - LSTM no evaluado (PyTorch no disponible en container)
  - Datos: 506 klines BTCUSDT 1h, ~21 días (2026-01-23 → 2026-02-22)
  - Muestras por ventana: N=6→499, N=12→493, N=24→481, N=48→457, N=72→433
  - Target distribution: ~45.3% up / 54.7% down (baseline majority-class = 54.7%)
  - Validación: Walk-forward adaptativo, 5 folds (~166 train / ~60 test / step=test_window)
  - Retorno medio: -0.05%, std: 0.72%, rango: [-3.1%, +3.5%]
- **Resultado:**
  | Window | LogReg Acc | LogReg AUC | LightGBM Acc | LightGBM AUC |
  |--------|-----------|-----------|-------------|-------------|
  | N=6    | 50.6%     | 0.469     | 48.4%       | 0.499       |
  | N=12   | 48.9%     | 0.464     | 51.5%       | 0.471       |
  | N=24   | 52.3%     | 0.526     | 52.7%       | 0.509       |
  | N=48   | 50.5%     | 0.500     | 50.9%       | 0.488       |
  | N=72   | 50.7%     | 0.507     | 49.3%       | 0.444       |
- **Conclusión run original:** REFUTADA con 21 días (datos insuficientes, target imbalanceado 45/55).

### Re-run con 180 días de datos (4,320 klines)
- **Fecha re-run:** 2026-02-22
- **Motivación:** Run original tenía solo 506 klines (~21 días), insuficiente para validación robusta. Tras backfill completo de 180 días, se repite el experimento con ~4,300 muestras.
- **Setup:**
  - Input: idéntico al original — vector flat de N retornos horarios
  - Modelos: LogReg (con StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31)
  - Datos: 4,320 klines BTCUSDT 1h, 180 días (2025-08-26 → 2026-02-22), 0 gaps
  - Muestras por ventana: N=6→4,313, N=12→4,307, N=24→4,295, N=48→4,271, N=72→4,247
  - Target distribution: 49.9% up / 50.1% down (casi perfectamente balanceado, baseline = 50.1%)
  - Validación: Walk-forward completo, **23 folds** (720 train / 168 test / 168 step, min_train=336)
  - Retorno medio: -0.01%, std: 0.48%, rango: [-3.7%, +3.5%]
- **Resultado:**
  | Window | LogReg Acc | LogReg AUC | LogReg Brier | LightGBM Acc | LightGBM AUC | LightGBM Brier |
  |--------|-----------|-----------|-------------|-------------|-------------|---------------|
  | N=6    | **52.2%** | **0.531** | 0.2521      | 51.4%       | 0.510       | 0.3128        |
  | N=12   | 51.8%     | 0.525     | 0.2548      | 50.1%       | 0.508       | 0.3136        |
  | N=24   | 51.2%     | 0.518     | 0.2600      | 51.0%       | 0.507       | 0.3123        |
  | N=48   | 50.5%     | 0.510     | 0.2712      | 50.7%       | 0.511       | 0.3095        |
  | N=72   | 50.6%     | 0.509     | 0.2802      | 50.6%       | 0.506       | 0.3111        |

  Per-fold varianza moderada (23 folds): LogReg N=6 rango [42.9%–59.5%], LightGBM N=6 rango [44.0%–58.9%].
  ~3,864 muestras de test totales (23×168). SE ≈ 0.8%.
- **Feature importance LightGBM (N=6, top features):**
  - `r_t-6`: 18.1%, `r_t-1`: 17.2%, `r_t-5`: 17.0%, `r_t-4`: 16.0%, `r_t-2`: 15.9%, `r_t-3`: 15.8%
  - Nota: importancia uniformemente distribuida — no hay un lag dominante.
- **Observaciones clave:**
  - **LogReg > LightGBM en todas las ventanas** → la señal es mayormente lineal
  - **N=6 es la mejor ventana** → la autocorrelación, si existe, es de corto plazo (~6h)
  - **AUC 0.531 (N=6)** → señal débil pero consistente a través de 23 folds
  - **Brier de LogReg (0.25) << LightGBM (0.31)** → LightGBM overfittea, LogReg calibra mejor
  - **52.2% vs 50.1% baseline = +2.1pp** ≈ 2.6 SE → marginalmente significativo (p ≈ 0.01 una cola, pero ~10 comparaciones → Bonferroni p ≈ 0.10)
- **Conclusiones:**
  - **H-011 INCONCLUSA** (cambio respecto al run original que la refutó):
    - Existe una señal débil de autocorrelación lineal en retornos 1h de BTC, concentrada en las últimas ~6 horas
    - Sin embargo, la magnitud (+2.1pp sobre baseline, AUC 0.531) es muy pequeña y borderline significativa tras corrección de comparaciones múltiples
    - No es suficiente para generar edge tradeable por sí sola, pero podría complementar otras features
  - **Comparación con run original:** El resultado cambia fundamentalmente con más datos. Con 21 días el target estaba imbalanceado (45/55) y el baseline era 54.7%, haciendo imposible que ~50% accuracy pareciera buena. Con 180 días el target está balanceado (50/50) y la señal débil emerge consistentemente.
  - **LSTM:** Dado que la señal es lineal (LogReg > LightGBM), LSTM no aportaría.
- **Script:** `scripts/build_sequence_dataset.py`, `scripts/train_sequence_models.py`
- **Siguiente:** La señal de autocorrelación corta (N=6) podría integrarse como feature complementaria. Probar H-009 (ventanas de entrenamiento más cortas) o feature selection con las top features de EXP-001/003.

---

## EXP-005 — Feature Selection Agresivo (H-009 Parte A)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-009 — Feature selection agresivo (18 features vs 68) mejora el modelo al reducir el ratio features/muestras
- **Setup:**
  - Modelos: LogReg (StandardScaler) + LightGBM (parámetros por defecto)
  - Features seleccionadas (12 pipeline + 6 lags = 18 total):
    - **Top 10 de EXP-001:** buy_sell_divergence, trades_per_minute, volume_ratio_4h, distance_to_low_24h, volatility_1h, return_1h, return_12h, volume_ratio_1h, return_4h, buy_sell_ratio
    - **EXP-001 complemento:** distance_to_high_24h
    - **EXP-002 señal:** regime_transition_prob (#5 en EXP-002)
    - **EXP-004 lags:** r_lag_1..r_lag_6 (retornos horarios rezagados, AUC 0.531 en EXP-004)
  - Datos: 4,146 muestras etiquetadas, BTCUSDT 1h, 180 días
  - Validación: Walk-forward, **22 folds** (720 train / 168 test / 168 step, min_train=336)
  - Target: 2,072 up (50.0%) / 2,074 down (50.0%) — perfectamente balanceado
  - Ratio features/muestras: 18/720 = 0.025 (vs 68/720 = 0.094 en EXP-003)
- **Resultado:**
  | Modelo | Accuracy | ROC-AUC | Brier | Log Loss |
  |--------|----------|---------|-------|----------|
  | LogReg | **50.9%** | **0.514** | **0.259** | 0.715 |
  | LightGBM | 50.8% | 0.508 | 0.295 | 0.815 |
  | EXP-003 baseline | 48.8% | 0.500 | 0.295 | 0.810 |
- **Feature importance (LightGBM, full data):**
  - `regime_transition_prob`: 6.7% (#1) — valida H-001
  - `r_lag_6`: 6.6%, `r_lag_5`: 6.5%, `trades_per_minute`: 6.3%
  - Importancia relativamente uniforme (4.4%-6.7%) — no hay feature dominante
- **Per-fold varianza:** LogReg rango [45.8%–57.1%], LightGBM rango [42.9%–55.4%]
- **Conclusiones:**
  - Feature selection mejora sobre baseline de 68 features (+2.1pp accuracy, +0.014 AUC)
  - LogReg calibra mejor que LightGBM (Brier 0.259 vs 0.295)
  - regime_transition_prob es la feature #1 → H-001 validada como señal contribuyente
  - Lagged returns integrados con éxito como features complementarias
  - La mejora es marginal — no cruza umbrales de 53% acc o 0.55 AUC
- **Script:** `scripts/train_h009_feature_selection.py`

---

## EXP-006 — Ventana de Entrenamiento Corta (H-009 Parte B)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-009 — Ventana de entrenamiento de 240h (~10 días) captura mejor el régimen actual que 720h (~30 días)
- **Setup:**
  - Modelos: LogReg + LightGBM (mismos parámetros que EXP-005)
  - Features: Las 18 seleccionadas en EXP-005
  - Datos: 4,146 muestras (mismo dataset que EXP-005)
  - Validación: Walk-forward, **22 folds** (test=168, step=168, min_train=336)
  - Variable: train_window = 240h vs 720h
- **Resultado:**
  | Modelo | Window | Accuracy | ROC-AUC | Brier | Log Loss |
  |--------|--------|----------|---------|-------|----------|
  | LogReg | 240h | 51.1% | 0.512 | 0.273 | 0.767 |
  | **LightGBM** | **240h** | **52.7%** | **0.528** | 0.311 | 0.893 |
  | LogReg | 720h | 50.9% | 0.514 | 0.259 | 0.715 |
  | LightGBM | 720h | 50.8% | 0.508 | 0.295 | 0.815 |
- **Observaciones:**
  - **LightGBM mejora con ventana corta:** +1.9pp accuracy (52.7% vs 50.8%), +0.020 AUC (0.528 vs 0.508)
  - **LogReg estable:** Accuracy similar (51.1% vs 50.9%), AUC ligeramente menor (0.512 vs 0.514)
  - **Trade-off calibración:** Ventana corta → peor Brier/LogLoss (modelo más agresivo, menos calibrado)
  - **Mejor combinación global:** LightGBM + 240h window = 52.7% acc, 0.528 AUC
- **Conclusiones:**
  - **H-009 PARCIALMENTE CONFIRMADA:** Ventanas cortas benefician a LightGBM (+1.9pp acc, +0.020 AUC) pero no a LogReg
  - La ventana corta permite a LightGBM adaptarse a regímenes cambiantes — con 240 muestras de entrenamiento y 18 features, el ratio features/muestras (18/240=0.075) sigue siendo manejable
  - Sin embargo, la calibración empeora (Brier más alto) — el modelo es más confiado pero no más preciso en probabilidades
  - **No cruza umbral de 53% accuracy ni 0.55 AUC** — mejora insuficiente para edge tradeable
- **Script:** `scripts/train_h009_feature_selection.py`
- **Siguiente:** Considerar H-008 (ensemble), o probar regularización más fuerte (L1/L2 en LogReg, mayor min_child_samples en LightGBM). La señal parece genuina pero débil — puede necesitar más datos (>6 meses) o features de mayor resolución temporal.

---

## EXP-007 — Order Flow Imbalance (H-003)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-003 — Order flow imbalance en ventanas cortas (5-30 min) predice dirección BTC 1h
- **Setup:**
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - Features OFI nuevas (7): `ofi_5m`, `ofi_15m`, `ofi_30m`, `ofi_60m`, `ofi_momentum`, `ofi_extreme`, `volume_spike`
  - Calculadas desde `raw_klines` BTCUSDT 5m (51,852 velas, taker_buy_volume)
  - `ofi_Xm` = taker_buy_volume / total_volume promediado sobre últimas X minutos antes del timestamp horario
  - `ofi_momentum` = ofi_15m - ofi_60m (presión reciente vs hora)
  - `ofi_extreme` = 1 si ofi_5m > 0.7 o < 0.3, 0 en caso contrario
  - `volume_spike` = volumen última vela 5m / volumen medio 12 velas 5m
  - Datos: 4,146 muestras etiquetadas, 180 días (2025-09-02 → 2026-02-22)
  - Validación: Walk-forward, **22 folds** (240h train / 168h test / 168h step, min_train=336)
  - Target: 2,072 up (50.0%) / 2,074 down (50.0%)
  - Tres configuraciones: (1) Pipeline 18 features solas (reproducir baseline), (2) Combinadas 25 = 18 + 7 OFI, (3) OFI solas (7 features)
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Log Loss |
  |--------|--------|----------|---------|-------|----------|
  | Pipeline 18 (baseline) | LogReg | 51.1% | 0.512 | 0.273 | 0.767 |
  | **Pipeline 18 (baseline)** | **LightGBM** | **52.7%** | **0.528** | 0.311 | 0.893 |
  | Combined 25 (18+7 OFI) | LogReg | 50.8% | 0.517 | 0.277 | 0.781 |
  | Combined 25 (18+7 OFI) | LightGBM | 51.8% | 0.517 | 0.317 | 0.908 |
  | OFI-only (7) | LogReg | 51.1% | 0.512 | 0.255 | 0.704 |
  | OFI-only (7) | LightGBM | 50.0% | 0.503 | 0.307 | 0.854 |
- **Feature importance (Combined 25, LightGBM):**
  - `r_lag_2`: 5.2%, `volume_ratio_4h`: 5.1%, `regime_transition_prob`: 5.0%, `r_lag_6`: 5.0%
  - OFI features en rango medio: `ofi_5m`: 4.5%, `volume_spike`: 4.5%, `ofi_30m`: 4.4%, `ofi_momentum`: 4.2%, `ofi_15m`: 3.9%
  - `ofi_extreme`: 0.1%, `ofi_60m`: 0.0% — casi sin uso
- **Feature importance (OFI-only 7, LightGBM):**
  - `volume_spike`: 18.2%, `ofi_5m`: 17.6%, `ofi_30m`: 17.2%, `ofi_momentum`: 16.4%, `ofi_15m`: 15.7%, `ofi_60m`: 14.7%
  - `ofi_extreme`: 0.2% — señal binaria casi inútil
- **OFI Feature Statistics:**
  - `ofi_5m`: mean=0.484, std=0.165 (alta varianza, rango 0.04–0.94)
  - `ofi_60m`: mean=0.482, std=0.084 (se suaviza con ventana más larga)
  - `ofi_momentum`: mean≈0, std=0.102 (centrada, como se esperaba)
  - `ofi_extreme`: solo 24.6% de las horas tienen OFI extremo
  - `volume_spike`: mean=0.94, std=0.64 (la última vela es frecuentemente menor al promedio)
- **Observaciones clave:**
  1. **Baseline reproducido exactamente:** Pipeline 18 + LightGBM 240h → 52.7% acc, 0.528 AUC (idéntico a EXP-006)
  2. **OFI NO mejora el modelo combinado:** 25 features (18+7 OFI) → LightGBM 51.8% (-0.9pp), AUC 0.517 (-0.011). Las 7 features extra diluyen la señal.
  3. **OFI sola no tiene señal standalone:** 50.0% acc (coin flip), AUC 0.503 para LightGBM.
  4. **LogReg con OFI-only:** 51.1% acc, AUC 0.512 — ligeramente mejor que azar pero sin edge real.
  5. **ofi_extreme y ofi_60m son inútiles:** importancia ~0 en modelo combinado. La hora completa (60m) ya está capturada por `buy_sell_ratio` del pipeline existente.
  6. **Las features OFI tienen importancia en el modelo combinado** (4-5% cada una) pero no mejoran la capacidad predictiva → el modelo las usa pero no aportan información nueva más allá de lo que ya capturan las 18 features seleccionadas.
- **Conclusiones:**
  - **H-003 REFUTADA:** El order flow imbalance en ventanas cortas (5-30 min) no predice dirección BTC 1h. Las features son activas (el modelo las usa) pero no aportan señal predictiva adicional sobre el baseline existente.
  - **Consistente con EXP-001:** `buy_sell_ratio` (ratio taker_buy/total en 1h) ya fue evaluado y su importancia era media pero sin edge. Las versiones más granulares (5-30 min) tampoco aportan.
  - **Interpretación:** El taker buy/sell ratio refleja presión de mercado pasada, no predice la siguiente hora. A diferencia de mercados con market makers lentos, en crypto el order flow se incorpora instantáneamente al precio.
- **Script:** `scripts/train_h003_order_flow.py`
- **Siguiente:** H-003 cerrada. Explorar H-008 (ensemble de modelos heterogéneos) o reconsiderar la granularidad del target (¿predecir 15min en vez de 1h?).

---

## EXP-008 — Re-run EXP-006 con 365 días de datos
- **Fecha:** 2026-02-22
- **Hipótesis:** H-009 — Más datos (365d vs 180d) mejoran el mejor modelo encontrado (LightGBM + 18 features + 240h window)
- **Motivación:** EXP-006 mostró LightGBM 240h como mejor combinación (52.7% acc, 0.528 AUC) con 180 días. Con el backfill extendido a ~358 días (~8,500 muestras), se busca validar si la señal es robusta con más datos y más folds.
- **Setup:**
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - Features: Las 18 seleccionadas en EXP-005 (12 pipeline + 6 lagged returns)
  - Datos: **8,585 muestras** etiquetadas (de 8,592 total, 7 skipped), BTCUSDT 1h, ~358 días (2025-03-01 → 2026-02-22)
  - Validación: Walk-forward, **49 folds** (test=168, step=168, min_train=336)
  - Target: 4,303 up (50.1%) / 4,282 down (49.9%) — casi perfectamente balanceado
  - Muestras de test totales: ~8,232 (49×168)
  - SE ≈ 0.55% (vs 0.8% en EXP-006 con 22 folds)
- **Resultado:**
  | Modelo | Window | Accuracy | ROC-AUC | Brier | Log Loss | Folds |
  |--------|--------|----------|---------|-------|----------|-------|
  | LogReg | 240h | 50.8% | 0.511 | 0.274 | 0.775 | 49 |
  | LightGBM | 240h | 50.7% | 0.513 | 0.315 | 0.894 | 49 |
  | LogReg | 720h | 50.6% | 0.511 | 0.257 | 0.712 | 49 |
  | LightGBM | 720h | 49.9% | 0.501 | 0.293 | 0.803 | 49 |
- **Comparación directa vs EXP-006 (180d, 22 folds):**
  | Modelo | Window | EXP-008 Acc | EXP-006 Acc | Delta | EXP-008 AUC | EXP-006 AUC | Delta |
  |--------|--------|-------------|-------------|-------|-------------|-------------|-------|
  | LogReg | 240h | 50.8% | 51.1% | -0.3pp | 0.511 | 0.512 | -0.001 |
  | **LightGBM** | **240h** | **50.7%** | **52.7%** | **-2.0pp** | **0.513** | **0.528** | **-0.015** |
  | LogReg | 720h | 50.6% | 50.9% | -0.3pp | 0.511 | 0.514 | -0.003 |
  | LightGBM | 720h | 49.9% | 50.8% | -0.9pp | 0.501 | 0.508 | -0.007 |
- **Feature importance (LightGBM, full 365d data):**
  - `regime_transition_prob`: 6.4% (#1), `r_lag_6`: 6.1%, `r_lag_4`: 6.1%, `volume_ratio_1h`: 6.1%
  - Importancia uniformemente distribuida (4.5%-6.4%) — sin feature dominante (consistente con EXP-005/006)
- **Observaciones clave:**
  1. **Todos los modelos empeoran con más datos.** El mejor resultado (LightGBM 240h) cae de 52.7% a 50.7% (-2.0pp accuracy) y de 0.528 a 0.513 AUC (-0.015).
  2. **La convergencia es hacia el azar.** Con 49 folds y 8,232 muestras de test (SE ≈ 0.55%), los resultados están a ~1 SE de 50%/0.500 — estadísticamente indistinguibles de un coin flip.
  3. **LightGBM 720h es exactamente random:** 49.9% acc, 0.501 AUC.
  4. **La "señal" de EXP-006 era ruido.** El resultado de 52.7% con 22 folds estaba a ~2.7 SE del baseline (marginalmente significativo), pero con 49 folds el mismo modelo da 50.7%, confirmando que no había señal real.
  5. **LogReg es más estable que LightGBM:** La caída es menor (-0.3pp vs -2.0pp), consistente con la observación de que LightGBM overfittea más con muestras pequeñas.
  6. **Ventana corta (240h) ya no ayuda a LightGBM:** Con 180d la ventana corta daba +1.9pp, con 365d solo da +0.8pp — efecto se desvanece.
  7. **Per-fold varianza:** LogReg 240h rango [41.7%–58.3%], LightGBM 240h rango [39.9%–61.3%]. Alta varianza entre folds en ambos modelos.
- **Conclusiones:**
  - **H-009 DEBILITADA:** La mejora marginal observada en EXP-006 (52.7%) no se sostiene con más datos. El feature selection + ventana corta no genera edge real.
  - **Implicación fundamental:** Las 18 features seleccionadas (indicadores técnicos + lagged returns + regime) **no contienen señal predictiva** para BTC 1h direction. La débil señal aparente con 180d era un artefacto estadístico que desaparece con ~2x los datos.
  - **Los indicadores técnicos clásicos están completamente arbitrados** en BTC/USDT horario. No importa cuántos datos se acumulen — la señal no existe.
  - **Siguiente paso:** Abandonar la búsqueda de señal en features técnicas estándar. Explorar: (1) datos alternativos (on-chain, sentiment real-time), (2) granularidad diferente (5min, 4h), (3) conditional strategies (solo operar en regímenes específicos), o (4) replantear si el problema BTC 1h up/down es predecible con la información disponible.
- **Script:** `scripts/train_h009_feature_selection.py`

---

## EXP-009 — HMM 3-State Trend Regime (H-012)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-012 — Un HMM de 3 estados entrenado sobre retornos horarios (no volatilidad) captura dinámicas alcista/lateral/bajista que mejoran el modelo de predicción.
- **Setup:**
  - HMM: `GaussianHMM(n_components=3, covariance_type='full', n_iter=300)` de hmmlearn
  - Input HMM: retornos horarios `return_1h` (no volatilidad como H-001)
  - Walk-forward HMM: refit cada 24h usando solo datos pasados, predict_proba con ventana de 720h
  - Estados ordenados por media de retornos: 0=bajista, 1=lateral, 2=alcista
  - 8 features generadas: `regime3_bull/bear/side_prob`, `regime3_current`, `regime3_transition_bull_bear/bear_bull`, `regime3_persistence`, `regime3_confidence`
  - Datos: 8,592 rows, 8,423 usables tras filtrar NaN (target 50.0% up/down)
  - Validación: walk-forward 48 folds (240h train / 168h test / 168h step, min_train=336)
  - Modelos: LogReg + LightGBM
  - **Config A:** 11 pipeline (sin regime_transition_prob) + 6 lags + 8 regime3 = 25 features
  - **Config B:** 8 regime3 features solas (señal pura)
  - **Config C:** 12 pipeline + 6 lags + 8 regime3 = 26 features (ablation)
  - Baseline: EXP-008 (50.7% acc, 0.513 AUC, 49 folds)
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Folds |
  |--------|--------|----------|---------|-------|-------|
  | A (replace) | LogReg | 50.2% | 0.505 | 0.2933 | 48 |
  | A (replace) | LightGBM | 50.8% | 0.509 | 0.3200 | 48 |
  | B (regime3 only) | LogReg | 48.6% | 0.490 | 0.2743 | 48 |
  | B (regime3 only) | LightGBM | 49.6% | 0.493 | 0.3005 | 48 |
  | C (ablation) | LogReg | 50.7% | 0.508 | 0.2960 | 48 |
  | C (ablation) | LightGBM | 50.4% | 0.507 | 0.3211 | 48 |
  | **Baseline EXP-008** | **LightGBM** | **50.7%** | **0.513** | **0.315** | **49** |
- **Verificación cualitativa (HMM 3 estados):**
  - State 0 (Bearish): 595 hours (7.1%), mean_ret=-0.1276%
  - State 1 (Sideways): 4,185 hours (49.7%), mean_ret=-0.0163%
  - State 2 (Bullish): 3,644 hours (43.3%), mean_ret=+0.0328%
  - Los estados SÍ se ordenan correctamente (bearish < sideways < bullish por media de retornos)
  - Distribución muy desbalanceada: bearish solo 7.1% del tiempo, la mayoría es sideways/bullish
- **Feature importance (Config A, LightGBM):**
  - Las 8 features regime3 se sitúan al final del ranking (2.6%-3.5% importancia cada una)
  - `regime3_persistence` la más usada (3.5%), `regime3_current` casi sin uso (0.1%)
  - Las features de precio/volumen/lags dominan (4.0%-5.7% cada una)
- **Observaciones clave:**
  1. **Ninguna configuración supera el baseline EXP-008.** El mejor resultado (Config A + LightGBM: 0.509 AUC) está por debajo del baseline (0.513 AUC).
  2. **Config B (regime3 solas) es peor que el azar:** 48.6% acc, 0.490 AUC. Las 8 features de régimen de tendencia no contienen señal predictiva standalone.
  3. **Config C (ablation) tampoco mejora:** Añadir 8 features de régimen a las 18 base no aporta señal. 0.507-0.508 AUC vs 0.513 baseline.
  4. **El HMM funciona cualitativamente** (estados bien separados por retorno medio) pero la información de régimen no predice la dirección de la hora siguiente.
  5. **Distribución desbalanceada de estados:** El estado bajista solo ocurre 7.1% del tiempo, lo que reduce su utilidad como feature discriminante.
  6. **Consistente con EXP-008:** Confirma que las features derivadas de indicadores técnicos y modelos no supervisados sobre precio/retornos no predicen BTC 1h direction. La señal simplemente no existe en estos datos.
- **Conclusiones:**
  - **H-012 REFUTADA.** El HMM 3 estados de tendencia sobre retornos horarios no mejora el modelo de predicción.
  - Las probabilidades de estado y transición del HMM son descriptivas (caracterizan correctamente el régimen actual) pero no predictivas (no anticipan la dirección de la hora siguiente).
  - El hecho de que `regime_transition_prob` del HMM original (H-001) fuera la feature #1 en EXP-005 no se traduce en poder predictivo real — era correlación espuria que desaparece con más datos (confirmado en EXP-008).
  - **H-014 (conditional modeling por régimen) pierde su prerrequisito:** sin señal de régimen predictiva, entrenar modelos separados por régimen no tiene sentido.
- **Script:** `scripts/train_h012_regime3.py`

---

## EXP-010 — Hurst Exponent (H-013)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-013 — El exponente de Hurst calculado en ventanas rodantes de retornos horarios mide si el mercado tiene momentum (H>0.5), reversión a la media (H<0.5) o es paseo aleatorio (H≈0.5). La hipótesis: H fluctúa en el tiempo y detectar en qué estado está el mercado AHORA tiene valor predictivo.
- **Setup:**
  - Método: R/S (Rescaled Range) implementado manualmente — sin dependencias externas
  - Ventanas de cálculo: 168h (7d), 336h (14d), 720h (30d)
  - 6 features: `hurst_168h`, `hurst_336h`, `hurst_720h`, `hurst_trend` (168h-720h), `hurst_regime` (0/1/2), `hurst_momentum_signal` (dirección condicionada por régimen)
  - Datos: 8,592 rows, 7,871 usables tras warmup de 720h (target 50.1% up/down)
  - Validación: walk-forward 44 folds (240h train / 168h test / 168h step, min_train=336)
  - Modelos: LogReg + LightGBM
  - **Config A:** 18 base features + 6 Hurst = 24 features
  - **Config B:** 6 Hurst features solas (señal pura)
  - **Config C:** hurst_momentum_signal + hurst_regime = 2 features (señal destilada)
  - Baseline: EXP-008 (50.7% acc, 0.513 AUC, 49 folds)
- **Estadísticas de Hurst:**
  - `hurst_168h`: N=7,872, mean=0.563, std=0.118, min=0.159, max=1.015
  - `hurst_336h`: N=7,872, mean=0.560, std=0.066, min=0.360, max=0.769
  - `hurst_720h`: N=7,872, mean=0.555, std=0.047, min=0.388, max=0.671
  - `hurst_trend`: mean=0.009, std=0.122
  - CV (hurst_168h) = 0.209 — buena variabilidad, no constante
  - Régimen: 22.2% reversión (H<0.47), 18.3% aleatorio (0.47-0.53), 59.5% momentum (H>0.53)
  - El mercado BTC pasa la mayoría del tiempo en régimen de momentum (H>0.53), no en paseo aleatorio
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Folds |
  |--------|--------|----------|---------|-------|-------|
  | A (18+6=24) | LogReg | 50.8% | 0.508 | 0.2864 | 44 |
  | A (18+6=24) | LightGBM | 50.9% | 0.509 | 0.3200 | 44 |
  | B (6 Hurst) | LogReg | 50.5% | 0.505 | 0.2612 | 44 |
  | B (6 Hurst) | LightGBM | 50.9% | 0.506 | 0.2997 | 44 |
  | C (2 distilled) | LogReg | 49.8% | 0.501 | 0.2547 | 44 |
  | C (2 distilled) | LightGBM | 50.8% | 0.511 | 0.2541 | 44 |
  | **Baseline EXP-008** | **LightGBM** | **50.7%** | **0.513** | **0.315** | **49** |
- **Feature importance (Config A, LightGBM):**
  - `hurst_336h`: 5.3% (#1) — el modelo la usa pero no mejora la predicción
  - `hurst_720h`: 4.4%, `hurst_trend`: 4.4%, `hurst_168h`: 4.4% — todas en rango medio
  - `hurst_momentum_signal`: 0.6% — casi sin uso
  - `hurst_regime`: 0.0% — sin uso (variable categórica con poco poder discriminante)
- **Feature importance (Config B, LightGBM, Hurst solas):**
  - `hurst_336h`: 29.0% (#1), `hurst_720h`: 24.6%, `hurst_168h`: 21.3%, `hurst_trend`: 21.3%
  - `hurst_momentum_signal`: 3.8%, `hurst_regime`: 0.0%
  - Los Hurst continuos dominan; las features derivadas (regime, signal) no aportan
- **Observaciones clave:**
  1. **Ninguna configuración supera el baseline EXP-008.** El mejor resultado (C+LightGBM: 0.511 AUC) está por debajo del baseline (0.513 AUC).
  2. **El Hurst SÍ varía** (std=0.118 en 168h, CV=0.21) — la hipótesis era testeable, no hay problema de datos constantes.
  3. **BTC pasa 59.5% del tiempo en "momentum"** (H>0.53) — esto es interesante pero no predictivo. El mercado puede tener momentum sin que podamos saber la dirección.
  4. **Las features continuas (hurst_Nh) se usan más que las derivadas** (regime, signal). Pero el uso no se traduce en poder predictivo.
  5. **Config B (Hurst solas)** logra AUC 0.505-0.506 — ligeramente sobre 0.5 pero sin significancia. Similar a Config B de EXP-009 (regime3 solas: 0.490-0.493), pero menos peor.
  6. **Config C (destilada)** con LightGBM da el mejor AUC (0.511) — interesante que 2 features logren casi lo mismo que 24, pero sigue sin superar el baseline.
  7. **44 folds en vez de 49** porque el warmup de 720h consume datos iniciales (5 folds menos que EXP-008).
- **Conclusiones:**
  - **H-013 REFUTADA.** El exponente de Hurst no tiene poder predictivo para BTC 1h direction.
  - A pesar de que el Hurst varía significativamente y el mercado alterna entre regímenes, saber si estamos en momentum o reversión no predice la dirección de la hora siguiente.
  - **Interpretación:** El Hurst mide una propiedad de segundo orden (auto-correlación de largo plazo). Pero la predicción horaria requiere información de primer orden (dirección). Saber que "lo que sube sigue subiendo" no ayuda si no sabemos si el mercado está subiendo o bajando *ahora* con suficiente edge.
  - **Implicación para H-014:** El Hurst tampoco sirve como router para conditional modeling. H-014 sigue bloqueada — ni H-012 ni H-013 proporcionan un clasificador de régimen predictivo.
- **Script:** `scripts/train_h013_hurst.py`
- **Implementación:** `src/features/hurst.py` — función `compute_hurst_rs()` + `compute_hurst_features_rolling()`

---

## EXP-011 — Multi-Timeframe 15m Candle Sequences (H-015)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-015 — Las secuencias completas de velas de 15 minutos preservan información intradía (patrones de movimiento, wicks, volumen) que la vela horaria destruye al agregar, y esta información tiene valor predictivo para la dirección de la hora siguiente.
- **Setup:**
  - Backfill: 35,040 velas BTCUSDT 15m (365 días, 2025-02-22 → 2026-02-22) en `raw_klines`
  - Features por vela 15m (7): `ret_15m`, `range_15m`, `body_ratio_15m`, `upper_wick_15m`, `lower_wick_15m`, `volume_ratio_15m`, `taker_buy_ratio_15m`
  - Secuencias aplanadas: para cada timestamp horario, últimas N velas 15m estrictamente anteriores → vector flat de N×7 features
  - Ventanas probadas: N=4 (1h, 28f), N=8 (2h, 56f), N=16 (4h, 112f), N=32 (8h, 224f)
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - Datos: 8,585 muestras etiquetadas (de 8,591 total), BTCUSDT 1h, ~358 días
  - Validación: Walk-forward, **49 folds** (240h train / 168h test / 168h step, min_train=336)
  - Target: 4,303 up (50.1%) / 4,282 down (49.9%)
  - **Config A:** Secuencia 15m sola (N×7 features)
  - **Config B:** 18 features base (EXP-005) + secuencia 15m (18 + N×7 features)
  - Baseline: EXP-008 (50.7% acc, 0.513 AUC, 49 folds)
- **Resultado:**
  | Config | Window | Modelo | Accuracy | ROC-AUC | Brier | Folds |
  |--------|--------|--------|----------|---------|-------|-------|
  | A (seq only) | N=4 | LogReg | 50.8% | 0.498 | 0.2848 | 49 |
  | A (seq only) | N=4 | LightGBM | 49.5% | 0.499 | 0.3221 | 49 |
  | A (seq only) | N=8 | LogReg | 49.4% | 0.490 | 0.3230 | 49 |
  | A (seq only) | N=8 | LightGBM | 50.1% | 0.499 | 0.3255 | 49 |
  | A (seq only) | N=16 | LogReg | 49.8% | 0.497 | 0.3850 | 49 |
  | A (seq only) | N=16 | LightGBM | 50.3% | 0.506 | 0.3234 | 49 |
  | A (seq only) | N=32 | LogReg | 49.8% | 0.500 | 0.4292 | 49 |
  | A (seq only) | N=32 | LightGBM | 49.7% | 0.500 | 0.3273 | 49 |
  | B (base+seq) | N=4 | LogReg | 50.5% | 0.499 | 0.3068 | 49 |
  | B (base+seq) | N=4 | LightGBM | 49.7% | 0.500 | 0.3262 | 49 |
  | B (base+seq) | N=8 | LogReg | 49.7% | 0.497 | 0.3406 | 49 |
  | B (base+seq) | N=8 | LightGBM | 50.6% | 0.506 | 0.3255 | 49 |
  | B (base+seq) | N=16 | LogReg | 50.0% | 0.500 | 0.3961 | 49 |
  | **B (base+seq)** | **N=16** | **LightGBM** | **50.7%** | **0.510** | 0.3235 | **49** |
  | B (base+seq) | N=32 | LogReg | 49.7% | 0.501 | 0.4305 | 49 |
  | B (base+seq) | N=32 | LightGBM | 49.9% | 0.500 | 0.3278 | 49 |
  | **Baseline EXP-008** | — | **LightGBM** | **50.7%** | **0.513** | **0.315** | **49** |
- **Análisis de importancia por posición (N=16, LightGBM):**
  - Importancia uniformemente distribuida entre las 16 posiciones (rango 0.056–0.075)
  - No hay posición dominante — ni las velas más recientes (vela_0) ni las más antiguas (vela_15) contribuyen significativamente más
  - Esto contradice la intuición de que las velas más recientes deberían ser más informativas
- **Análisis por tipo de feature:**
  - `taker_buy_ratio`: 17.0% (más usada), `volume_ratio`: 16.0%, `upper_wick`: 15.2%, `lower_wick`: 15.0%
  - `ret`: 13.1%, `body_ratio`: 12.0%, `range`: 11.8%
  - Las features de volumen/presión de mercado se usan más que las de precio, pero sin aportar señal
- **Correlación vela_i_ret ↔ target (N=16):**
  - vela_0: -0.036, vela_1: -0.022, vela_15: -0.025 — correlaciones negativas débiles
  - Ligera reversión: si el retorno de la vela 15m más reciente fue positivo, la hora siguiente tiende ligeramente a la baja
  - Magnitud ~3.5% — completamente insuficiente para predicción
- **Observaciones clave:**
  1. **Ninguna configuración supera el baseline EXP-008 (0.513 AUC).** El mejor resultado (N=16, Config B, LightGBM: 0.510) está por debajo.
  2. **Config A (secuencia sola) es peor que azar en la mayoría de configuraciones.** AUC ≤ 0.506 en todos los casos.
  3. **LogReg colapsa con muchas features:** Brier crece de 0.28 (N=4) a 0.43 (N=32). Con 224+ features y solo 240 muestras de entrenamiento, LogReg no puede regularizar adecuadamente.
  4. **LightGBM es más estable** pero tampoco encuentra señal. AUC uniformemente ~0.500 en casi todas las configuraciones.
  5. **N=16 es la "mejor" ventana** pero la diferencia es marginal (~0.01 AUC sobre N=4/8/32) y no estadísticamente significativa.
  6. **Ratio features/muestras problemático:** Con N=32 Config B: 242 features / 240 muestras = ratio > 1.0. Incluso con N=4: 46 features / 240 = 0.19. Esto limita severamente la capacidad de aprendizaje.
- **Conclusiones:**
  - **H-015 REFUTADA.** La microestructura intradía de las velas de 15 minutos no contiene señal predictiva para la dirección de BTC en la hora siguiente.
  - La hipótesis de que "la vela horaria destruye información útil" puede ser técnicamente cierta (las 4 velas 15m contienen más información que 1 vela 1h), pero esa información adicional no es *predictivamente* útil — es ruido, no señal.
  - La uniformidad de la importancia entre posiciones y features sugiere que LightGBM no encuentra patrones estructurales en la secuencia — simplemente distribuye la importancia por defecto.
  - **Consistente con EXP-007 (OFI):** las features derivadas de microestructura intradía (ya sean de 5m o 15m) no predicen la dirección horaria de BTC. El order flow y los patrones de velas se incorporan instantáneamente al precio.
  - **La señal predictiva para BTC 1h, si existe, no está en la microestructura de precio/volumen** — ni en velas horarias (EXP-001–008), ni en velas de 5m (EXP-007), ni en velas de 15m (EXP-011). El mercado es eficiente en este timeframe.
- **Script:** `scripts/train_h015_mtf_15m.py`
- **Implementación:** `src/features/mtf_15m.py` — `compute_candle_features()` + `build_sequence_features()`

---

## EXP-012 — 1h Features → 15m Direction Prediction (H-016)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-016 — Usar features del contexto horario (tendencia, régimen, volumen) + microestructura 15m para predecir si BTC subirá o bajará en los próximos **15 minutos**. Motivación: Polymarket tiene mercados de 15m para BTC — 4 oportunidades por hora en mercados potencialmente menos eficientes.
- **Setup:**
  - Target: `1` si `close[t] > close[t-1]` para cada vela de 15m (¿subió BTC en este período de 15m?)
  - Datos: 35,040 velas BTCUSDT 15m (365 días), 34,358 muestras usables tras drop NaN
  - Target distribution: 17,120 up (49.8%) / 17,238 down (50.2%) — balanceado
  - **Bloque A** (contexto 1h): las 18 features seleccionadas en EXP-005 (12 pipeline + 6 lags), forward-filled a timestamps 15m
  - **Bloque B** (micro 15m, 8 features):
    - `ret_15m_lag1..lag4`: retornos de las 4 velas 15m previas completadas
    - `vol_15m_ratio`: volumen vela previa / media 8 velas previas
    - `taker_ratio_15m`: taker_buy / volume de vela previa
    - `intra_hour_position`: posición dentro de la hora (0.0, 0.25, 0.5, 0.75)
    - `intra_hour_ret`: retorno acumulado desde inicio de hora (usando close[t-1], no close[t])
  - Walk-forward: **49 folds** (960 train / 672 test / 672 step, min_train=960) — equivalente a 240h train / 168h test adaptado a 15m
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - **Config A:** Solo Bloque B (8 features micro 15m)
  - **Config B:** Bloque A + Bloque B (18 hourly + 8 micro = 26 features)
  - **Config C:** Solo ret_15m_lag1..lag4 (4 features, señal destilada, análogo a H-011 en 15m)
  - Baseline: 50% (azar) — problema distinto a predicción 1h
- **Nota sobre data leakage:** Run inicial (no registrado) usaba features del candle actual (vol_15m_ratio, taker_ratio_15m, intra_hour_ret con close[t]) que leakeaban el target → 86.3% accuracy, AUC 0.942. Corregido desplazando todas las features para usar solo datos de candles completados (t-1 y anteriores).
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Folds |
  |--------|--------|----------|---------|-------|-------|
  | A (Block B only, 8f) | LogReg | 51.6% | 0.522 | 0.2512 | 49 |
  | A (Block B only, 8f) | LightGBM | 50.8% | 0.513 | 0.2777 | 49 |
  | B (Block A+B, 26f) | LogReg | 51.1% | 0.516 | 0.2627 | 49 |
  | **B (Block A+B, 26f)** | **LightGBM** | **51.8%** | **0.524** | 0.2891 | **49** |
  | C (ret lags 1-4, 4f) | LogReg | 51.4% | 0.521 | 0.2507 | 49 |
  | C (ret lags 1-4, 4f) | LightGBM | 50.6% | 0.508 | 0.2764 | 49 |
- **Análisis por posición intra-hora (Config B + LightGBM):**
  | Posición | Acc | AUC | n |
  |----------|-----|-----|---|
  | :00 (1ª vela) | 52.7% | 0.534 | 8,232 |
  | :15 | 51.9% | 0.529 | 8,232 |
  | :30 | 51.6% | 0.521 | 8,232 |
  | :45 (última) | 51.0% | 0.511 | 8,232 |
  - La primera vela de la hora (:00) tiene mejor predictibilidad (AUC 0.534 > threshold 0.53) — el contexto horario recién actualizado aporta la mayor señal
  - La señal se degrada progresivamente dentro de la hora
- **Feature importance (Config B, LightGBM, full data):**
  - Dominancia: **Hourly 64.8%** vs Micro 15m 35.2% — las features horarias dominan en el modelo combinado
  - Top 5: ret_15m_lag3 (5.4%), ret_15m_lag1 (5.1%), ret_15m_lag2 (5.0%), taker_ratio_15m (4.9%), ret_15m_lag4 (4.8%)
  - Importancia bastante uniforme (3.0%-5.4%) — sin feature dominante
  - `intra_hour_position`: solo 0.7% importancia — el modelo no explota la posición dentro de la hora
- **Feature importance (Config A, LightGBM, micro 15m solas):**
  - `ret_15m_lag4`: 15.8%, `ret_15m_lag2`: 14.7%, `taker_ratio_15m`: 14.6%, `vol_15m_ratio`: 14.4%
  - `intra_hour_ret`: 12.5%, `ret_15m_lag1`: 12.1% — importancia uniforme entre features micro
  - `intra_hour_position`: 1.9% — casi sin uso
- **Target por posición intra-hora:**
  - :00 → 49.48%, :15 → 49.58%, :30 → 49.69%, :45 → 50.56%
  - Sin sesgo significativo de target por posición
- **Observaciones clave:**
  1. **Best AUC 0.524 (Config B + LightGBM) — MARGINAL:** Supera 0.52 pero no alcanza el threshold de 0.53. No cumple criterio de éxito pero tampoco es un rechazo claro.
  2. **La primera vela de la hora tiene edge:** AUC 0.534 en posición :00 supera marginalmente el threshold de 0.53. El contexto horario recién actualizado provee la mayor señal — es coherente con la hipótesis de que el régimen horario informa la dirección de 15m.
  3. **Config B > Config A para LightGBM:** Añadir el contexto horario mejora de AUC 0.513 a 0.524 (+0.011). Las features horarias aportan señal real al modelo 15m.
  4. **LogReg calibra mejor que LightGBM:** Brier 0.251 vs 0.289. Pero LightGBM logra mejor AUC en Config B (0.524 vs 0.516).
  5. **Config C (ret lags puros 15m) + LogReg = AUC 0.521:** Similar al mejor resultado de H-011 (AUC 0.531 con retornos 1h). La autocorrelación débil de retornos existe también en 15m.
  6. **Señal más fuerte que en experimentos 1h:** Los mejores resultados de 15m (0.524 AUC) superan a EXP-008 (0.513 AUC con 1h), pero hay que tener en cuenta que el N de muestras es 4× mayor (34K vs 8.5K), lo que reduce el error estándar pero no necesariamente indica señal más fuerte.
  7. **~34,000 muestras de test** (49 × 672) → SE ≈ 0.27%. El resultado de 51.8% está a ~6.7 SE de 50% → estadísticamente significativo (p < 0.001). Pero la magnitud es pequeña.
- **Conclusiones:**
  - **H-016 INCONCLUSA (MARGINAL).** Hay una señal débil pero estadísticamente significativa (p < 0.001 por N alto). El AUC 0.524 no alcanza el threshold de 0.53, pero la primera vela de la hora sí lo supera marginalmente (0.534).
  - **El contexto horario aporta señal para predicción 15m** — Config B supera a Config A en LightGBM, y las features hourly dominan la importancia (64.8%). Esto confirma parcialmente la hipótesis de que la tendencia horaria informa los movimientos de 15m.
  - **Comparación con predicción 1h:** El edge es ligeramente mejor en 15m (0.524 vs 0.513 para 1h) pero no dramáticamente. La hipótesis de que "los mercados 15m son menos eficientes" no se confirma con fuerza.
  - **Implicación para Polymarket 15m:** Con AUC 0.524, el edge teórico es mínimo (~1.8pp sobre 50%). Para operar necesitaríamos descontar fees y slippage de Polymarket. Probablemente insuficiente para trading real.
  - **Hallazgo interesante:** La degradación de señal :00 → :45 sugiere que la señal proviene del contexto horario recién actualizado. Una estrategia que solo opera la primera vela de cada hora (posición :00) tendría AUC ~0.534, lo que podría acercarse a ser tradeable.
- **Script:** `scripts/train_h016_mtf_1h_to_15m.py`

---

## EXP-013 — Specialized Hour-Open Model (H-017)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-017 — Entrenar un modelo exclusivamente con datos de posición :00 (primera vela de cada hora) para predecir la dirección de ese período de 15 minutos. Derivada de H-016 (EXP-012), que encontró AUC 0.534 en posición :00 vs 0.511 en posición :45.
- **Setup:**
  - Datos: mismo dataset de H-016 (35,040 velas BTCUSDT 15m, 365 días), filtrado a `intra_hour_position == 0.0`
  - Muestras: **8,590** (de 8,760 posiciones :00, 170 dropped por NaN)
  - Target: 4,250 up (49.5%) / 4,340 down (50.5%)
  - Features eliminadas: `intra_hour_position` (siempre 0.0), `intra_hour_ret` (siempre ~0 al inicio de hora)
  - Walk-forward: 240 train / 168 test / 168 step, **49 folds**
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - **Config A:** 18 features horarias (Block A only) — ¿toda la señal viene del contexto 1h?
  - **Config B:** 18 horarias + 6 micro 15m = 24 features (modelo completo)
  - **Config C:** Solo 4 retornos lag 15m (autocorrelación pura)
  - Baseline: H-016 posición :00 = AUC 0.534
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Folds |
  |--------|--------|----------|---------|-------|-------|
  | A (18 hourly) | LogReg | 50.7% | 0.508 | 0.2784 | 49 |
  | A (18 hourly) | LightGBM | 50.5% | 0.511 | 0.3146 | 49 |
  | B (24 full) | LogReg | 50.8% | 0.511 | 0.2834 | 49 |
  | B (24 full) | LightGBM | 50.8% | 0.511 | 0.3186 | 49 |
  | C (4 ret lags) | LogReg | **51.7%** | **0.526** | 0.2539 | 49 |
  | C (4 ret lags) | LightGBM | 50.7% | 0.512 | 0.3051 | 49 |
  | **Baseline H-016 :00** | **LightGBM** | **52.7%** | **0.534** | — | **49** |
- **Feature importance (Config B, LightGBM):**
  - Hourly features dominate: 73.6% vs micro 15m 26.4%
  - Top 3: ret_15m_lag4 (5.0%), r_lag_5 (4.8%), r_lag_6 (4.7%)
  - Importancia uniformemente distribuida (4.3%-5.0%) — sin feature dominante
- **Calibración (Config C + LogReg, mejor modelo):**
  - LogReg produce probabilidades concentradas cerca de 50%: p5=0.360, p95=0.632
  - Solo 18.1% de predicciones alcanzan P>60% o P<40%
  - Calibración razonable en el rango central ([0.40-0.60]), pero se deteriora en extremos
  - LightGBM produce probabilidades dispersas (p5=0.08, p95=0.91) pero completamente descalibradas — predice con alta confianza pero la accuracy real es ~50% en todos los bins
- **Distribución de probabilidades (Config C + LogReg):**
  - P>55%: 1,578 predicciones (19.2%) | ~10.4/día
  - P>60%: 669 predicciones (8.1%) | ~4.3/día
  - P>65%: 318 predicciones (3.9%) | ~1.9/día
  - Pocas predicciones de alta confianza, y la calibración en esos bins es pobre
- **Observaciones clave:**
  1. **El modelo especializado NO supera al general.** Best AUC 0.526 (Config C + LogReg) vs H-016 :00 baseline AUC 0.534 (-0.008). La especialización en :00 empeora el resultado.
  2. **La señal viene de autocorrelación 15m, no del contexto horario.** Config C (4 ret lags + LogReg) logra el mejor AUC (0.526), mientras Config A (18 hourly) solo da 0.508. Las features horarias no predicen la dirección del primer 15m de la hora cuando se entrena solo con datos :00.
  3. **Añadir features empeora el modelo.** Config B (24 features) no mejora sobre Config C (4 features). El ratio features/muestras (24/240 = 0.10) es alto para la escasa señal disponible.
  4. **LogReg >> LightGBM en Config C** (0.526 vs 0.512) — la señal es puramente lineal. LightGBM overfittea con 240 muestras de entrenamiento.
  5. **¿Por qué H-016 :00 era mejor?** H-016 entrenaba con las 4 posiciones (~34K muestras) y evaluaba en :00. El modelo general tiene 4× más datos de entrenamiento. La "contaminación" de posiciones :15/:30/:45 no diluye la señal — al contrario, proporciona más ejemplos de la relación features → target que el modelo generaliza a :00.
  6. **La calibración de LightGBM es un artefacto.** Predice con probabilidades extremas (6%-99%) pero la accuracy real es ~50% en todos los bins. El modelo es over-confident sin ningún skill real.
  7. **SE ≈ 0.55%** con 8,232 muestras de test (49×168). AUC 0.526 está a ~4.7 SE de 0.5 → estadísticamente significativo (p < 0.001), pero magnitud insuficiente.
- **Conclusiones:**
  - **H-017 REFUTADA.** El modelo especializado en posición :00 no mejora sobre el modelo general H-016 evaluado en :00. La AUC cae de 0.534 a 0.526.
  - **La hipótesis central era incorrecta:** la homogeneidad del dataset (solo :00) no compensa la pérdida de 3/4 de los datos de entrenamiento. El modelo general H-016 generaliza mejor porque aprende de 34K muestras en lugar de 8.6K.
  - **Implicación fundamental:** La señal en posición :00 en H-016 no proviene de un "patrón específico de opening range" que un modelo especializado pueda capturar mejor. Proviene de la autocorrelación débil de retornos 15m, que existe en las 4 posiciones pero es ligeramente más fuerte al inicio de hora.
  - **Config C + LogReg es el mejor modelo 15m encontrado** (AUC 0.526), pero es inferior al H-016 evaluado en :00 (0.534). La ruta más prometedora sería mejorar H-016, no especializarlo.
- **Script:** `scripts/train_h017_hour_open.py`

---

## EXP-014 — Rolling Z-score Normalization (H-020)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-020 — Log-returns + rolling z-score mejoran la señal al usar representación estadísticamente más correcta para series no-estacionarias.
- **HALLAZGO CRÍTICO DE AUDITORÍA:** El pipeline YA usa log-returns (`np.log(current/past)` en `price.py:71`). La hipótesis H-020 asumía retornos simples `(close-prev)/prev` — esto era **INCORRECTO**. Los retornos ya eran log-returns desde el primer experimento. Este experimento prueba exclusivamente el efecto de la **normalización rolling z-score** vs el enfoque actual (StandardScaler global para LogReg, sin normalización para LightGBM).
- **Setup:**
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - Features: Las 18 seleccionadas en EXP-005 (12 pipeline + 6 lagged returns)
  - Datos: **8,585 muestras** etiquetadas, BTCUSDT 1h, ~358 días (2025-03-01 → 2026-02-22)
  - Validación: Walk-forward, **49 folds** (240h train / 168h test / 168h step, min_train=336)
  - Target: 4,303 up (50.1%) / 4,282 down (49.9%)
  - **Rolling z-score:** ventana 168h (7 días), clip ±5.0, solo datos pasados (sin look-ahead)
  - Dos configuraciones: raw_baseline (reproducir EXP-008) vs rolling_zscore
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Log Loss | Folds |
  |--------|--------|----------|---------|-------|----------|-------|
  | raw_baseline | LogReg | 50.8% | 0.511 | 0.2735 | 0.775 | 49 |
  | raw_baseline | LightGBM | 50.7% | 0.513 | 0.3151 | 0.894 | 49 |
  | rolling_zscore | LogReg | 50.9% | 0.516 | 0.2692 | 0.742 | 49 |
  | rolling_zscore | LightGBM | 50.4% | 0.507 | 0.3174 | 0.900 | 49 |
  | **EXP-008 baseline** | **LightGBM** | **50.7%** | **0.513** | **0.315** | **0.894** | **49** |
- **Delta vs raw baseline:**
  - LogReg: acc +0.0pp, AUC +0.005, Brier -0.004 (mejora marginal)
  - LightGBM: acc -0.3pp, AUC -0.006, Brier +0.002 (empeora marginal)
- **Distribución de features (raw → z-score):**
  - La normalización funciona correctamente: mean → ~0, std → ~1 para todas las features
  - Skewness se reduce en features con distribución asimétrica (trades_per_minute: 3.64→1.82, volatility_1h: 6.16→1.73)
  - regime_transition_prob: skewness -14.7→0.94 (la más beneficiada por la normalización)
- **Feature importance (LightGBM, delta raw vs z-score):**
  - Sin cambios significativos en ranking ni magnitud (max delta = 0.009 para buy_sell_ratio y volume_ratio_1h)
  - La normalización no revela features ocultas ni cambia la estructura de importancia
- **Per-fold stability (AUC std):**
  - raw LogReg: std=0.046, raw LightGBM: std=0.045
  - zscore LogReg: std=0.047, zscore LightGBM: std=0.043
  - Sin cambio en estabilidad entre folds
- **Observaciones clave:**
  1. **Baseline reproducido:** raw_baseline coincide exactamente con EXP-008 (LogReg 0.511 AUC, LightGBM 0.513 AUC).
  2. **Rolling z-score no mejora el modelo.** El delta es ±0.005 AUC — dentro del ruido (per-fold std ~0.045).
  3. **LogReg se beneficia ligeramente** (mejor calibración: Brier 0.269 vs 0.274, LogLoss 0.742 vs 0.775). Pero la mejora en AUC (+0.005) no es significativa.
  4. **LightGBM empeora ligeramente** (-0.006 AUC). LightGBM es invariante a transformaciones monotónicas de features — la normalización solo añade ruido de la ventana rolling.
  5. **La normalización funciona técnicamente** (centra features, reduce skewness) pero no aporta señal predictiva nueva. El problema no es la escala de los datos — es que la señal simplemente no existe.
  6. **Ningún modelo supera 0.52 AUC** — lejos del threshold 0.53.
- **Conclusiones:**
  - **H-020 REFUTADA.**
  - **Premisa incorrecta:** La hipótesis asumía retornos simples, pero el pipeline ya usaba log-returns. Solo se probó rolling z-score vs normalización global.
  - **Rolling z-score no mejora la predicción BTC 1h.** La señal marginal del modelo (~0.51 AUC) es invariante al método de normalización.
  - **Implicación:** El problema no es la representación de los datos (log-returns + normalización). El mercado BTC/USDT horario es eficiente respecto a las features técnicas evaluadas. La señal predictiva, si existe, no está en la escala ni en la normalización — está en la información misma (o en su ausencia).
  - **LightGBM es robusto a normalización:** Como usa decision trees (split-based), la normalización no debería importar. El resultado confirma esto.
  - **LogReg se beneficia ligeramente de mejor calibración** pero no de mejor discriminación (AUC ≈ constante).
- **Script:** `scripts/train_h020_log_returns.py`

---

## EXP-015 — Binance Top Trader Long/Short Ratio (H-023)
- **Fecha:** 2026-02-22
- **Hipótesis:** H-023 — El ratio largo/corto de los top traders de Binance Futures (posicionamiento de smart money) predice la dirección de BTC en la hora siguiente. A diferencia de todas las features anteriores, esta información NO deriva del precio — refleja lo que los participantes más grandes del mercado están haciendo realmente.
- **Setup:**
  - Backfill: 500 horas (3 endpoints × 500 registros) de datos L/S ratio de Binance Futures API pública
  - Tabla nueva: `raw_long_short` (timestamp, symbol, source, long_ratio, short_ratio, ls_ratio)
  - Endpoints: globalLongShortAccountRatio, topLongShortAccountRatio, topLongShortPositionRatio
  - Período: 2026-02-02 → 2026-02-22 (~21 días)
  - 7 features generadas:
    - `ls_global_ratio`: ratio L/S global (todos los traders)
    - `ls_top_account_ratio`: ratio de top traders por cuenta
    - `ls_top_position_ratio`: ratio de top traders por posición (el más relevante)
    - `ls_top_vs_global`: diferencia top_position - global (divergencia smart money vs retail)
    - `ls_top_extreme_long`: 1 si top_position > P75 (señal contrarian bajista)
    - `ls_top_extreme_short`: 1 si top_position < P25 (señal contrarian alcista)
    - `ls_top_ratio_change_3h`: cambio de top_position en 3 horas (¿acumulando o distribuyendo?)
  - Datos: **494 muestras** etiquetadas (de 500 timestamps L/S con overlap en features)
  - Target: 248 up (50.2%) / 246 down — casi perfectamente balanceado
  - Walk-forward ADAPTADO: **4 folds** (240 train / 60 test / step 60) — pocos folds por dataset pequeño
  - Modelos: LogReg (StandardScaler) + LightGBM (n_estimators=200, lr=0.05, num_leaves=31, max_depth=6)
  - **Config A:** 7 features LS solas (señal pura del posicionamiento)
  - **Config B:** 18 base features (EXP-005) + 7 LS = 25 features combinadas
  - Baseline: 50% (azar). Threshold éxito: AUC > 0.55. Threshold rechazo: AUC < 0.52.
- **Estadísticas de features LS:**
  - `ls_top_position_ratio`: mean=1.383, std=0.199 (rango 1.16-2.02). P25=1.249, P75=1.420.
  - `ls_global_ratio`: mean=2.040 (más de 2× más traders largos que cortos globalmente)
  - `ls_top_vs_global`: mean=-0.657 (top traders consistentemente MENOS largos que el retail — smart money es más cauta)
  - `ls_top_ratio_change_3h`: mean≈0, std=0.047 (cambios pequeños pero con buena varianza)
- **Correlaciones features ↔ target:**
  - `ls_top_extreme_long/short`: -0.068 (la más fuerte — señal contrarian)
  - `ls_top_position_ratio`: -0.063 (negativa — muchos largos → baja)
  - `ls_top_ratio_change_3h`: +0.050 (positiva — si están acumulando largos, sube)
  - Nota: correlaciones pequeñas pero consistentes con la lógica contrarian
- **Resultado:**
  | Config | Modelo | Accuracy | ROC-AUC | Brier | Folds |
  |--------|--------|----------|---------|-------|-------|
  | **A (7 LS only)** | **LightGBM** | **54.6%** | **0.557** | 0.2845 | **4** |
  | A (7 LS only) | LogReg | 54.2% | 0.554 | 0.2521 | 4 |
  | B (25 combined) | LogReg | 47.1% | 0.487 | 0.2767 | 4 |
  | B (25 combined) | LightGBM | 44.2% | 0.428 | 0.3399 | 4 |
  | Baseline | (azar) | 50.0% | 0.500 | — | — |
  | EXP-008 ref | LightGBM | 50.7% | 0.513 | 0.315 | 49 |
- **Feature importance (Config A, LightGBM):**
  - `ls_top_ratio_change_3h`: **27.0%** (#1 — ¿están acumulando o distribuyendo?)
  - `ls_top_position_ratio`: 21.7% (#2 — nivel absoluto del ratio)
  - `ls_top_account_ratio`: 19.7%
  - `ls_global_ratio`: 16.1%
  - `ls_top_vs_global`: 15.5%
  - `ls_top_extreme_short`: 0.1% — casi sin uso
  - `ls_top_extreme_long`: 0.0% — sin uso
- **Feature importance (Config B, LightGBM, 25 features):**
  - LS features en posiciones medias-bajas: `ls_top_ratio_change_3h` 5.9% (#2), `ls_global_ratio` 4.0%, `ls_top_position_ratio` 3.8%
  - Base features dominan: `r_lag_6` 7.4% (#1), `r_lag_2` 5.6%, `volatility_1h` 5.3%
  - Las features binarias extremas (long/short) con 0% importancia
- **Per-fold stability (AUC):**
  - Config A + LightGBM: mean=0.559, std=0.039, rango [0.493–0.595] — relativamente estable
  - Config A + LogReg: mean=0.542, std=0.023, rango [0.514–0.577] — más estable
  - Config B + LightGBM: mean=0.431, std=0.102 — muy inestable (25 features / 240 muestras)
- **Observaciones clave:**
  1. **Config A (LS solas) supera el threshold de éxito (AUC 0.557 > 0.55).** Es el PRIMER resultado del proyecto que supera 0.55 AUC. LightGBM y LogReg ambos superan 0.55.
  2. **Config B (combinada) colapsa.** 25 features / 240 muestras = ratio 0.104, demasiado alto. El modelo overfittea masivamente (AUC 0.428 — peor que azar). Las features base diluyen la señal LS.
  3. **La señal LS es contrarian:** correlación negativa ratio↔target confirma que cuando hay demasiados largos, el precio tiende a bajar. Consistente con la teoría de liquidaciones y mean-reversion de posicionamiento.
  4. **`ls_top_ratio_change_3h` es la feature más importante (27%):** El CAMBIO en posicionamiento (¿están acumulando o liquidando?) es más informativo que el NIVEL absoluto del ratio. Esto es coherente — los traders top ajustan posiciones antes de que el mercado se mueva.
  5. **Las features binarias extremas (P25/P75) no aportan.** La señal está en los valores continuos, no en umbrales arbitrarios.
  6. **Top traders son más cautos que el retail:** ls_top_vs_global = -0.657 en promedio (top traders significativamente menos largos que el mercado global). Smart money no sigue el herd.
  7. **Solo 4 folds (SE ≈ 3.2%):** Los resultados son estadísticamente marginales. AUC 0.557 a 1.8 SE de 0.500 — borderline significativo. Necesita validación con más datos.
  8. **LogReg calibra mejor:** Brier 0.252 vs 0.285 (LightGBM). Pero LightGBM logra mejor AUC (0.557 vs 0.554).
- **Conclusiones:**
  - **H-023 INDICATIVA POSITIVA (⏳):** Primer resultado del proyecto que supera AUC 0.55. La señal del posicionamiento de smart money es la más prometedora encontrada hasta ahora.
  - **La señal NO deriva del precio** — a diferencia de todos los experimentos anteriores (EXP-001 a EXP-014) que usaban features derivadas del precio/volumen/indicadores técnicos. El L/S ratio captura información de POSICIONAMIENTO que no está en la acción del precio.
  - **Esto confirma la hipótesis central del proyecto:** la señal predictiva para BTC 1h no está en los indicadores técnicos (completamente arbitrados) sino en información alternativa sobre el comportamiento de otros participantes del mercado.
  - **LIMITACIÓN CRÍTICA:** Solo 4 folds / 494 muestras / 21 días. Los resultados pueden ser ruido estadístico. SE ≈ 3.2%, lo que hace el resultado borderline significativo. Necesita al menos 60 días más de datos (~1500 muestras, ~20 folds) para validación robusta.
  - **Recomendación:** (1) Añadir captura continua de L/S ratio al collector (cada hora). (2) Re-evaluar H-023 en 30-60 días con ~1500+ muestras. (3) Si se confirma con más datos, integrar como feature primaria del modelo de decisión.
- **Script:** `scripts/train_h023_long_short.py`
- **Backfill:** `scripts/backfill_long_short.py`

---

## EXP-016 — H-024: Bybit L/S Ratio Full Historical Backfill

**Fecha:** 2026-02-22
**Hipótesis:** El ratio long/short de Bybit (global account ratio, 30,000 horas históricas desde 2022-09-21) predice la dirección 1h del BTC con validación estadísticamente robusta (49 folds).
**Script:** `scripts/train_h024_bybit_ls.py`
**Walk-forward:** 240h train / 168h test / step 168h (49 folds, 8,585 muestras)

### Resultados

| Config | Modelo | Acc | AUC | Brier | Folds |
|--------|--------|-----|-----|-------|-------|
| A (8 Bybit solas) | LogReg | 0.500 | 0.502 | 0.259 | 49 |
| A (8 Bybit solas) | LightGBM | 0.498 | 0.503 | 0.307 | 49 |
| B (26 combinadas) | LogReg | 0.505 | 0.508 | 0.278 | 49 |
| B (26 combinadas) | LightGBM | 0.512 | **0.515** | 0.322 | 49 |
| EXP-015 ref | LightGBM | 0.546 | 0.557 | — | 4 (ruido) |
| EXP-008 baseline | LightGBM | 0.507 | 0.513 | — | 49 |

### Conclusiones

**H-024 REFUTADA** — El ratio global de cuentas de Bybit no predice la dirección 1h del BTC. AUC 0.515 con 49 folds es estadísticamente indistinguible del azar (SE ≈ 0.55%, a solo ~2.7 SE de 0.500).

**EXP-015 era ruido estadístico** — Con 4 folds y SE ≈ 3.2%, el AUC 0.557 de EXP-015 equivale a ~1.8 SE de 0.500 (p ≈ 0.07, no significativo). Este es el mismo patrón que EXP-006 (0.528 con pocos folds → 0.513 con 49 folds).

**Matiz importante:** Bybit proporciona ratio global de todas las cuentas; Binance proporciona ratio de top traders por posición y por cuenta, que son señales más informativas. La señal de EXP-015 venía específicamente de `ls_top_position_ratio` y `ls_top_ratio_change_3h` — datos exclusivos de Binance. Para validar si esa señal específica es real necesitamos 60+ días de datos de Binance top-trader.

**Feature importance (B_combined):** Las features de Bybit L/S aparecen en posiciones medias (by_ls_change_3h 4.9%, by_ls_change_6h 4.7%) — contribuyen, pero dominan las features de precio/volumen.

**Per-fold stability:** std=0.050 — alta varianza entre folds, confirma ausencia de señal estable.

### Infraestructura implementada

- **Backfill Bybit:** `scripts/backfill_bybit_long_short.py` — 30,000 horas desde 2022-09-21 (cursor pagination)
- **Colector horario:** `scripts/collect_long_short.py` — Binance (3 endpoints) + Bybit, cron cada hora en :05
- **Cron instalado:** `5 * * * * docker compose exec -T ml-api python /app/scripts/collect_long_short.py`

---

## EXP-017 — H-025: Smart Money 5m — Predicción de Mercado BTC (early validation)

**Fecha:** 2026-02-26
**Hipótesis:** El posicionamiento de holders en mercados Polymarket de 5 minutos de BTC, ponderado por su PnL histórico, predice el outcome del mercado.
**Script:** `scripts/train_h025_smart_money_5m.py --early`
**Walk-forward (early):** 150 train / 50 test / step 50 (2 folds, 262 muestras, 0.9 días)

### Bug encontrado durante validación

`fetch_market_outcome` usaba la Gamma API (`/markets?condition_id=`), que devolvía mercados incorrectos para los condition_ids de la serie 5m — **todos los 262 outcomes estaban como 0 (Down)**. Corregido usando la CLOB API (`/markets/{condition_id}`) que devuelve datos correctos con flags `winner` por token. Tras re-resolución: 124 Up / 138 Down (47/53%).

### Features (21)

- **Holder (8):** holder_count, up_concentration, whale_lean, pnl_weighted_lean, verified_lean, avg_pnl_up/down, pnl_divergence
- **Market (3):** up_price, spread, volume
- **Evolution (3):** price_momentum, conviction_change, holder_velocity
- **BTC context (5):** btc_return_5m/15m/1h, volatility_5m, volume_ratio
- **Temporal (2):** hour_sin, hour_cos

### Resultados (early — NO concluyentes, solo 2 folds)

| Config | Modelo | Acc | AUC | Brier | Folds |
|--------|--------|-----|-----|-------|-------|
| A: smart money (12f) | LogReg | 0.610 | 0.661 | 0.247 | 2 |
| A: smart money (12f) | LightGBM | 0.610 | 0.636 | 0.263 | 2 |
| B: +BTC context (17f) | LogReg | 0.640 | 0.748 | 0.232 | 2 |
| **B: +BTC context (17f)** | **LightGBM** | **0.700** | **0.789** | **0.209** | **2** |
| C: full (22f) | LogReg | 0.680 | 0.738 | 0.225 | 2 |
| C: full (22f) | LightGBM | 0.710 | 0.783 | 0.211 | 2 |

### Correlaciones notables con target

| Feature | Corr | Nota |
|---------|------|------|
| sm5_up_price | +0.342 | Precio Up del mercado (info de consenso) |
| sm5_price_momentum | +0.342 | Cambio de precio entre snapshots |
| sm5_btc_return_15m | +0.336 | Retorno BTC 15m previos |
| sm5_btc_return_1h | +0.181 | Retorno BTC 1h |
| sm5_pnl_divergence | -0.122 | Diferencia PnL Up vs Down holders |
| sm5_avg_pnl_down | +0.165 | PnL promedio holders Down |

### Feature importance (Config B, LightGBM)

Top 5: btc_return_5m (14.1%), btc_return_15m (12.6%), up_price (9.2%), btc_return_1h (8.4%), btc_volume_ratio (8.3%)

### Conclusiones preliminares

**Resultados prometedores pero NO concluyentes** — solo 2 folds con 50 muestras de test cada uno. AUC 0.789 está muy por encima del umbral (0.55), pero puede ser sobreajuste o ruido con tan pocos datos.

**Observaciones:**
1. Las features de BTC context dominan la importancia — Config B >> Config A. Esto sugiere que el retorno reciente de BTC es altamente predictivo del outcome (lo cual es lógico: si BTC sube en los últimos 15m, es probable que el mercado de 5m resuelva como "Up").
2. `sm5_up_price` tiene correlación 0.34 con target — el precio del mercado ya contiene información predictiva (es la probabilidad implícita del mercado).
3. Las features de smart money puro (Config A) muestran AUC 0.66 — señal por encima del azar pero modesta comparada con BTC context.
4. `sm5_pnl_divergence` y `sm5_avg_pnl_down` muestran correlación interesante — los traders con más PnL que apuestan Down tienden a estar en lo correcto.

**Riesgo de data leakage:** `sm5_up_price` y `sm5_btc_return_*` pueden contener información quasi-simultánea con el outcome. Revisar si la ventana temporal es correcta al tener más datos.

### Siguiente paso

**Re-ejecutar con >= 7 días de datos (~2026-03-04)** usando parámetros completos (864/288/288, >= 4 folds):
```bash
docker compose exec ml-api python scripts/train_h025_smart_money_5m.py
```
Si AUC se mantiene > 0.55 con 4+ folds → H-025 confirmada. Si cae < 0.52 → ruido estadístico (como EXP-015/016).

---

## EXP-018 — BTC Basis Features (perp/spot) + Retrain sm5_logreg_clean

- **Fecha:** 2026-03-15
- **Hipótesis:** H-026 — El basis perp/spot de BTC (diferencia entre precio futuro perpetuo y spot) codifica el sentimiento de apalancamiento y predice la dirección del mercado 5m.
- **Script:** `scripts/train_and_save_clean_logreg.py`
- **Modelo guardado:** `sm5_logreg_clean v4`

### Features añadidas (3)

| Feature | Descripción | Corr target |
|---------|-------------|-------------|
| btc_basis | (perp_close - spot_close) / spot_close en T-10m | +0.0406 |
| btc_basis_change_15m | Cambio de basis en las últimas 3 velas 5m | +0.0244 |
| btc_funding_premium | Basis anualizado (basis × 365×24×12) — proxy de funding | +0.0406 |

### Resultados

| Métrica | Valor |
|---------|-------|
| CV AUC (anterior, v3) | 0.5007 |
| CV AUC (nuevo, v4) | **0.5322** |
| Delta | **+0.0315** |
| Muestras | 5 079 |
| Features totales | 20 (clean) |

### Feature importances (nuevas)

| Feature | Importancia (coef LogReg) |
|---------|--------------------------|
| btc_basis | +0.0376 |
| btc_funding_premium | +0.0376 |
| btc_basis_change_15m | -0.0007 |

### Conclusiones

- **Delta +0.031 AUC** es el mayor salto en un solo experimento del pipeline sm5 — señal positiva.
- `btc_basis` y `btc_funding_premium` son linealmente idénticos (funding_premium = basis × constante), por lo que comparten coeficiente e importancia. Considerar eliminar uno para reducir redundancia.
- `btc_basis_change_15m` aporta señal negativa marginal; puede añadir ruido. Evaluar en próxima iteración.
- La correlación de 0.04 es modesta pero consistente. El modelo v4 entra en producción.
- **Siguiente:** Confirmar edge con más datos; evaluar si btc_basis_change_15m merece mantenerse.

---

## EXP-019 — Taker Buy/Sell Volume Features + Retrain sm5_logreg_clean

- **Fecha:** 2026-03-15
- **Hipótesis:** AUTO-001/002 — Taker buy/sell volume from scanner (ρ=+0.093 / ρ=-0.080)
- **Script:** `scripts/train_and_save_clean_logreg.py`
- **Modelo guardado:** `sm5_logreg_clean v6`

### Features añadidas (3)

| Feature | Descripción | Corr target (scanner) |
|---------|-------------|----------------------|
| btc_taker_buy_ratio | taker_buy_volume / total_volume | +0.093 |
| btc_taker_sell_ratio | taker_sell_volume / total_volume | -0.080 |
| btc_taker_imbalance | (buy - sell) / (buy + sell) | — |

### Resultados

| Métrica | Valor |
|---------|-------|
| CV AUC (anterior, v4) | 0.5322 |
| CV AUC (nuevo, v6) | **0.5286** |
| Delta | **-0.0036** |
| Train AUC | 0.5450 |
| Muestras | 5,079+ |

### Conclusiones

- **No improvement.** Scanner correlation (ρ≈0.09) on raw klines did not translate to Polymarket model AUC improvement.
- Features have consistent small coefficients (|coef|=0.0166).
- The scanner measures kline data correlated with 5m candle outcomes; the model predicts Polymarket market outcomes using pre-market snapshots — different prediction targets.

---

## EXP-020 — Extended Signal Scan + Derived Features + Alt Architectures

- **Fecha:** 2026-03-15
- **Hipótesis:** Extended scanner (rolling taker imbalance, VWAP deviation, OI change, ETH/BTC spread, feature interactions, LS ratio momentum, funding momentum)
- **Script:** `scripts/train_exp020.py`

### Extended Scan Results (12 approved signals)

| ID | Signal | ρ (Spearman) | N |
|----|--------|-------------|---|
| AUTO-001 | vwap_deviation | +0.273 | 30,663 |
| AUTO-002 | taker_imbalance_3c | +0.167 | 30,663 |
| AUTO-003 | taker_imbalance_5c | +0.112 | 30,663 |
| AUTO-004 | taker_buy_volume | +0.093 | 30,663 |
| AUTO-005 | taker_sell_volume | -0.081 | 30,663 |
| AUTO-006 | taker_imbalance_10c | +0.066 | 30,663 |
| AUTO-007 | eth_btc_spread_15m | +0.053 | 30,663 |
| AUTO-008 | eth_btc_spread_5m | +0.050 | 30,663 |
| AUTO-009 | ls_ratio_change_1h (top_account) | +0.043 | 5,957 |
| AUTO-010 | ls_ratio_change_1h (top_position) | +0.039 | 5,957 |
| AUTO-011 | btc_basis × btc_return_15m | +0.033 | 5,104 |
| AUTO-012 | holder_velocity × btc_return_15m | -0.033 | 5,104 |

### Features added to model (9 new)

| Feature | Corr in model matrix |
|---------|---------------------|
| taker_imbalance_3c | -0.044 |
| taker_imbalance_5c | -0.034 |
| taker_imbalance_10c | -0.022 |
| vwap_deviation | -0.032 |
| oi_change_rate_1h | +0.005 |
| oi_change_rate_4h | +0.009 |
| holder_velocity × btc_return_15m | -0.047 |
| btc_basis × btc_return_15m | +0.040 |
| holder_count × btc_return_15m | -0.030 |

### Model comparison (5-fold walk-forward CV, test_size=288)

| Model | CV AUC | Delta vs baseline |
|-------|--------|-------------------|
| Baseline (EXP-019 v6) | 0.5286 | — |
| sm5_logreg_clean v7 | 0.5142 | -0.014 |
| sm5_logreg_poly | 0.5171 | -0.012 |
| sm5_lgbm_light | 0.5002 | -0.028 |

### Key observations

- **No model improved over baseline.** All variants degraded AUC.
- **Scanner vs model divergence:** The scanner measures raw kline data correlated with 5m candle outcomes (30,663 samples). The model uses pre-market snapshot features (5,104 samples). vwap_deviation has ρ=+0.273 in the scanner but only -0.032 in the model matrix — different prediction targets and time alignment.
- **Interaction features:** holder_velocity × btc_return_15m has the largest coefficient (-0.225) but degrades rather than improves the model — likely overfitting on the interaction.
- **Polynomial features:** sm5_logreg_poly has massive overfit (train AUC=0.654 vs CV AUC=0.517, gap=0.137). The 32-feature space creates ~528 polynomial features, too many for 5,104 samples.
- **LightGBM light:** Even with strong regularization (n_estimators=50, max_depth=3, min_child_samples=100), train AUC=0.645 vs CV AUC=0.500 — still overfitting.
- **Conclusion:** The sm5_logreg_clean v6 (EXP-019) remains the best model. Adding more features does not help. The bottleneck is likely the small training set (5,104 markets) and the weak signal-to-noise ratio in Polymarket markets. More data accumulation or different prediction targets may be needed.

---

## EXP-021 — Retrain premarket_1h with ALL snapshots (4,252 samples)
- **Fecha:** 2026-03-15
- **Hipótesis:** Using all 4,252 snapshots (10 per market) instead of 1 per market (398) should improve the model by providing 10x more training data.
- **Setup:**
  - Model: LightGBM (GradientBoostPredictor, default params)
  - Features: 14 base pre-market (holder 4 + market 3 + BTC context 5 + temporal 2)
  - Data: 4,252 snapshots from 428 resolved hourly markets, series 10114
  - Validation: Walk-forward, 5 splits (TimeSeriesSplit)
  - Target: 1,987 up (46.7%) / 2,265 down (53.3%)
- **Resultado:**
  | Métrica | EXP-021 | premarket_1h v2 (old) |
  |---------|---------|----------------------|
  | CV AUC | **0.5853** | 0.516 |
  | CV Brier | 0.2660 | — |
  | n | 4,252 | 398 |
- **Top features:** sm5_volume (18.3%), sm5_btc_volatility_5m (10.6%), sm5_hour_cos (10.5%), sm5_up_price (10.0%), sm5_btc_return_1h (9.9%)
- **Conclusión:** Massive improvement (+0.069 AUC) from using all snapshots. The previous model was severely undertrained. Saved as premarket_1h v3.

---

## EXP-022 — Add funding rate features to premarket_1h
- **Fecha:** 2026-03-15
- **Hipótesis:** Funding rate direction and extremes may predict hourly BTC movement (contrarian signal).
- **Setup:**
  - Features: 18 (14 base + 4 funding: rate, change_8h, zscore, direction)
  - Data: 4,252 snapshots, 77 funding rows available
  - Leakage check: PASS — funding published at 00/08/16 UTC, always known at snapshot time
- **Resultado:**
  | Métrica | EXP-022 | EXP-021 (baseline) |
  |---------|---------|-------------------|
  | CV AUC | **0.5998** | 0.5853 |
  | CV Brier | 0.2783 | 0.2660 |
- **Top features:** sm5_volume (14.4%), **p1h_funding_rate (11.2%)**, sm5_hour_cos (8.2%), **p1h_funding_change_8h (7.2%)**, **p1h_funding_zscore (6.0%)**
- **Conclusión:** Funding rate adds +0.0145 AUC — the best 1h model so far. All 3 funding features are actively used. Note: H-002 found funding useless for the original kline-based prediction (EXP-002), but it works for the Polymarket snapshot approach. Saved as premarket_1h v4. **Best model overall.**

---

## EXP-023 — Add L/S ratio features to premarket_1h
- **Fecha:** 2026-03-15
- **Hipótesis:** Binance top_account L/S ratio changes predict Polymarket hourly outcome.
- **Setup:**
  - Features: 22 (18 from EXP-022 + 4 L/S: ratio, change_1h, change_4h, extreme)
  - Data: 4,252 snapshots, 432 L/S rows available
  - Leakage check: LOW — uses 1h lag for safety (snapshot_time - 1h)
- **Resultado:**
  | Métrica | EXP-023 | EXP-022 (baseline) |
  |---------|---------|-------------------|
  | CV AUC | 0.5744 | **0.5998** |
  | CV Brier | 0.3052 | 0.2783 |
- **Top features:** p1h_ls_ratio_change_1h (8.8%), p1h_ls_ratio_change_4h (8.8%), p1h_ls_ratio (8.5%)
- **Conclusión:** L/S features are heavily used by the model but actually DEGRADE performance (-0.025 AUC). Likely overfitting with 22 features on this data. The 1h lag may also reduce their predictive power. Saved as premarket_1h v5.

---

## EXP-024 — Add 1h basis features to premarket_1h
- **Fecha:** 2026-03-15
- **Hipótesis:** 1h perp/spot basis and its change predict hourly direction.
- **Setup:**
  - Features: 25 (22 from EXP-023 + 3 basis: basis_1h, change_4h, funding_premium_ann)
  - Data: 4,252 snapshots, 451 1h klines (spot + perp)
  - Leakage check: PASS — historical candles only
- **Resultado:**
  | Métrica | EXP-024 | EXP-022 (baseline) |
  |---------|---------|-------------------|
  | CV AUC | 0.5780 | **0.5998** |
  | CV Brier | 0.3041 | 0.2783 |
- **Top features:** p1h_btc_basis_1h (7.3%), p1h_btc_basis_change_4h (5.9%)
- **Conclusión:** Basis features don't recover the L/S degradation. With 25 features the model is likely overfitting. Saved as premarket_1h v6.

---

## EXP-025 — Add ETH/BTC relative features to premarket_1h
- **Fecha:** 2026-03-15
- **Hipótesis:** ETH/BTC spread and correlation are lead/lag indicators for BTC direction.
- **Setup:**
  - Features: 28 (25 from EXP-024 + 3 ETH/BTC: spread_1h, spread_4h, corr_24h)
  - Data: 4,252 snapshots, 451 ETH 1h klines
  - Leakage check: PASS — historical candles only
- **Resultado:**
  | Métrica | EXP-025 | EXP-022 (baseline) |
  |---------|---------|-------------------|
  | CV AUC | 0.5819 | **0.5998** |
  | CV Brier | 0.3064 | 0.2783 |
- **Top features:** p1h_eth_btc_corr_24h (8.0%), p1h_eth_btc_spread_4h (4.6%)
- **Conclusión:** ETH/BTC features are actively used (corr_24h is #2) but still below the EXP-022 peak. The cumulative addition of features degrades performance — diminishing returns + overfitting. Saved as premarket_1h v7.

### EXP-021–025 Summary

| Model | AUC | n | Features |
|-------|-----|---|----------|
| premarket_1h v2 (old) | 0.516 | 398 | 14 base |
| premarket_1h v3 (EXP-021) | 0.5853 | 4,252 | 14 base (more data) |
| **premarket_1h v4 (EXP-022)** | **0.5998** | 4,252 | **18 (+funding)** |
| premarket_1h v5 (EXP-023) | 0.5744 | 4,252 | 22 (+L/S) |
| premarket_1h v6 (EXP-024) | 0.5780 | 4,252 | 25 (+basis) |
| premarket_1h v7 (EXP-025) | 0.5819 | 4,252 | 28 (+ETH/BTC) |

**~~Best model: premarket_1h v4 (AUC=0.5998) — activated.~~**

**INVALIDATED — LEAKAGE FOUND (2026-03-15 audit)**

All EXP-021 to EXP-025 results above are inflated due to close-to-resolution snapshots (1 min before close, up_price reveals outcome). After filtering to gap >= 60 min:

| Model | Leaky AUC | Corrected AUC | n (corrected) |
|-------|-----------|---------------|---------------|
| EXP-021 (base) | 0.5853 | **0.5115** | 3,825 |
| EXP-022 (+funding) | 0.5998 | **0.5211** | 3,825 |
| EXP-023 (+L/S) | 0.5744 | **0.5214** | 3,825 |
| EXP-024 (+basis) | 0.5780 | **0.5214** | 3,825 |
| EXP-025 (+ETH/BTC) | 0.5819 | **0.5200** | 3,825 |

Corrected best: EXP-023/024 at AUC 0.5214 — barely above random. Real signal is ~0.02 AUC above chance.
All models show train AUC ~0.97 vs CV AUC ~0.52 (gap=0.45) → severe LightGBM overfitting.

See: `docs/audit/premarket_1h_v4_audit_2026-03-15.md`

Key lessons:
1. **Never include close-to-resolution snapshots** — market price at close is outcome information
2. Using all snapshots (not just 1 per market) does NOT help when there's no real signal to learn
3. None of the new feature groups (funding, L/S, basis, ETH/BTC) provide meaningful signal for hourly prediction at 60+ min before close
4. Future work: try GroupKFold by condition_id, logistic regression (less overfitting), or focus on 5m model where real signal exists

---

## EXP-026 — BTC Touch Model infrastructure (series 10016)
- **Fecha:** 2026-03-15
- **Hipótesis:** H-028 (BS touch probability for barrier option markets)
- **Setup:**
  - New market type: "Will Bitcoin hit $X by end of month?" (barrier option, not direction)
  - Created `btc_touch_markets` table (Alembic migration `touch_001`)
  - Implemented Black-Scholes barrier touch probability formula (Rubinstein & Reiner 1991)
  - Gamma API collector for series 10016 (historical resolved + active markets)
  - Features: abs_distance_pct, btc_vol_24h/7d/30d, days_remaining, bs_prob_nodrift/withdrift, distance_pct
  - Integrated into collector worker (6h polling interval)
  - Analysis script: `scripts/build_touch_dataset.py`
- **Resultado:** Infrastructure only — data fetching + analysis pending (requires `docker compose exec ml-api python scripts/build_touch_dataset.py`)
- **Próximos pasos:**
  1. Run build_touch_dataset.py to fetch historical markets and compute BS probabilities
  2. Analyze calibration, edge distribution, Spearman correlation
  3. If data is sufficient (>50 markets), train logistic regression on BS features
  4. If edge found, build paper trading integration
