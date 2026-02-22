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
