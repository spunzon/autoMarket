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
  - **Update EXP-022:** Funding DOES work for premarket_1h (Polymarket snapshots). AUC 0.5998 (+0.0145 vs base). Context matters: useless for kline prediction, useful for market snapshot prediction.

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

- [x] **H-012: HMM 3 estados de tendencia (alcista / lateral / bajista)** → ❌ EXP-009
  - **Idea:** Entrenar un Hidden Markov Model con 3 estados latentes sobre los retornos horarios de BTC, para que el algoritmo descubra estados que correspondan a mercado alcista, lateral y bajista. Usar las probabilidades de cada estado (y la probabilidad de transición entre ellos) como features para el modelo de predicción principal.
  - **Diferencia con H-001 (HMM 2 estados de volatilidad):** H-001 usó un HMM entrenado sobre volatilidad, detectando estados de alta/baja agitación. H-012 se entrena sobre **retornos** y usa **3 estados**, capturando la *dirección* del mercado, no solo su intensidad. Son modelos fundamentalmente distintos.
  - **Justificación teórica:**
    - El comportamiento esperado de la siguiente hora no es el mismo en mercado alcista que en bajista. En tendencia alcista, los retrocesos cortos tienden a comprarse (momentum tiene continuidad). En tendencia bajista, los rebotes se venden. En mercado lateral, el precio revierte a la media.
    - Un modelo único entrenado con todas las condiciones de mercado mezcladas promedia dinámicas opuestas, diluyendo la señal predictiva.
    - HMM es un modelo no supervisado — los 3 estados emergen de los datos sin necesidad de etiquetar manualmente "alcista/bajista". Esto elimina el look-ahead bias de definir tendencias con datos futuros.
    - `regime_transition_prob` fue la **feature #1** en EXP-005 (6.7% importancia) con el HMM de 2 estados. Un HMM de 3 estados orientado a tendencia puede capturar más señal.
  - **Features a generar:**
    - `regime3_bull_prob`: probabilidad de estar en estado alcista (0-1)
    - `regime3_bear_prob`: probabilidad de estar en estado bajista (0-1)
    - `regime3_side_prob`: probabilidad de estar en estado lateral (0-1)
    - `regime3_current`: estado más probable (0=bajista, 1=lateral, 2=alcista)
    - `regime3_transition_bull_bear`: probabilidad de transición alcista→bajista (señal de cambio de tendencia)
    - `regime3_transition_bear_bull`: probabilidad de transición bajista→alcista
    - `regime3_persistence`: probabilidad de mantenerse en el estado actual (alta = régimen estable)
    - `regime3_confidence`: entropía del vector de probabilidades (baja entropía = modelo seguro del estado actual)
  - **Implementación:**
    - Modelo: `GaussianHMM(n_components=3, covariance_type='full', n_iter=200)` de la librería `hmmlearn`
    - Input: vector de retornos horarios `[r_t]` (posiblemente también `[r_t, vol_t]` para enriquecer)
    - Entrenamiento: walk-forward (entrenar solo con datos hasta t, predecir estado de t+1)
    - Alineación de estados: los 3 estados HMM son arbitrarios (el modelo los numera sin semántica). Necesita post-procesamiento para asignar estado 0/1/2 a bajista/lateral/alcista usando la media de retornos en cada estado.
    - Integrar en `src/features/regime.py` (ya existe para HMM de 2 estados)
  - **Experimento propuesto:**
    - Reemplazar las 4 features de régimen actuales (`regime_low/high_vol_prob`, `regime_max_prob`, `regime_transition_prob`) por las 8 nuevas
    - Usar la mejor configuración encontrada: LightGBM + 18 features base + 8 regime3 = 26 features, ventana 240h, walk-forward 49 folds (365 días)
    - Comparar vs EXP-008 baseline (50.7% acc, 0.513 AUC)
    - También probar solo las 8 features de régimen como input puro para aislar su señal
  - **Criterio de éxito:** AUC > 0.53 en 49 folds (mejora significativa sobre EXP-008). Mínimo 3pp de mejora sobre baseline para considerarlo señal real.
  - **Criterio de rechazo:** AUC < 0.52 o mejora < 1pp — señal insuficiente.
  - **Riesgo principal:** Los 3 estados HMM pueden no corresponder a las dinámicas alcista/lateral/bajista que intuimos. Requiere verificación cualitativa post-entrenamiento.
  - **Coste de implementación:** Bajo-medio. El código base HMM ya existe, hay que extenderlo de 2 a 3 estados y cambiar la variable de entrenamiento (retornos en lugar de volatilidad).
  - **Prioridad:** Alta
  - **Resultado EXP-009:** Best AUC 0.509 (Config A + LightGBM, 48 folds) — por debajo del baseline 0.513. Config B (regime3 solas): AUC 0.490-0.493 (peor que azar). El HMM identifica estados cualitativamente correctos (bearish 7.1%, sideways 49.7%, bullish 43.3%) pero no predice la hora siguiente.
  - **Estado:** ❌ Refutada

- [x] **H-013: Exponente de Hurst como medida de memoria del mercado** → ❌ EXP-010
  - **Idea:** Calcular el exponente de Hurst en ventanas rodantes de los retornos horarios de BTC. El exponente H mide si la serie temporal tiene "memoria": si H > 0.5 el mercado tiene momentum (lo que sube tiende a seguir subiendo), si H < 0.5 tiene reversión a la media (lo que sube tiende a bajar), y si H ≈ 0.5 es un paseo aleatorio sin memoria. Usar H y sus derivadas como features del modelo.
  - **Diferencia con H-012:** H-012 detecta el estado del mercado (tendencia alcista/bajista/lateral). H-013 mide la **predecibilidad estructural** del mercado — no importa la dirección, sino si el mercado está en un estado donde los patrones pasados tienen continuidad. Son señales ortogonales.
  - **Justificación teórica:**
    - El exponente de Hurst es una medida de la auto-similitud y memoria de larga duración de una serie temporal, introducida por Harold Edwin Hurst en 1951 en el estudio del río Nilo.
    - En finanzas: un mercado con H > 0.5 es "tendente" — los movimientos pasados predicen movimientos futuros en la misma dirección. H < 0.5 implica anti-persistencia — los movimientos pasados predicen reversión.
    - **La hipótesis central:** el exponente de Hurst no es constante en el tiempo. El mercado alterna entre períodos tendentes (H ↑) y períodos de reversión a la media (H ↓). Si podemos detectar en qué régimen estamos *ahora*, podemos ajustar la estrategia: seguir momentum cuando H > 0.5, apostar a la reversión cuando H < 0.5.
    - A diferencia de los indicadores técnicos estándar (que están arbitrados), el Hurst mide una propiedad estadística de segundo orden de la serie — algo más difícil de arbitrar porque requiere estimación sobre ventanas largas.
    - Varios estudios académicos documentan variaciones del exponente de Hurst en BTC entre 0.45 y 0.65 en diferentes períodos, sugiriendo que el mercado alterna entre estos regímenes.
  - **Features a generar:**
    - `hurst_168h`: exponente de Hurst calculado sobre las últimas 168 horas (7 días)
    - `hurst_336h`: exponente de Hurst sobre 336 horas (14 días) — ventana más estable
    - `hurst_720h`: exponente de Hurst sobre 720 horas (30 días) — tendencia de largo plazo
    - `hurst_trend`: diferencia entre `hurst_168h` y `hurst_720h` (¿está el mercado volviéndose más/menos predecible recientemente?)
    - `hurst_regime`: categoría basada en `hurst_168h` (0=reversión si H<0.47, 1=aleatorio si 0.47≤H≤0.53, 2=momentum si H>0.53)
    - `hurst_momentum_signal`: si H > 0.53, usar el signo del retorno reciente como señal de continuidad; si H < 0.47, usar el signo inverso. Valor entre -1 y +1.
  - **Método de cálculo:**
    - Método R/S (Rescaled Range) de Hurst: implementado manualmente (sin dependencias externas)
    - Ventana mínima para estimación fiable: 168h (7 días), warmup de 720h
  - **Resultado EXP-010:** Best AUC 0.511 (Config C + LightGBM, 44 folds) — por debajo del baseline 0.513. Config B (Hurst solas): AUC 0.505-0.506. Config A (18+6=24): AUC 0.508-0.509. Ninguna configuración supera el baseline.
  - **Hallazgo interesante:** El Hurst SÍ varía significativamente (mean=0.563, std=0.118, CV=0.21). BTC pasa 59.5% del tiempo en "momentum" (H>0.53), 22.2% en "reversión" (H<0.47), 18.3% en "aleatorio". Pero esta información de segundo orden no predice la dirección de la hora siguiente.
  - **Estado:** ❌ Refutada

- [ ] **H-014: Entrenamiento condicional por régimen de mercado (conditional modeling)**
  - **Prerequisito:** H-012 o H-013 deben confirmar que la clasificación de régimen tiene poder predictivo (AUC > 0.53).
  - **Idea:** En lugar de entrenar un modelo único que aprenda a predecir BTC en todas las condiciones de mercado simultáneamente, entrenar **modelos separados para cada régimen detectado** (alcista, lateral, bajista) y activar solo el modelo apropiado al contexto actual. El clasificador de régimen (H-012 o H-013) actúa como un *router* que decide qué modelo usar.
  - **Justificación teórica:**
    - Un modelo único promedia dinámicas opuestas: en mercado alcista los retrocesos se compran, en bajista los rebotes se venden. Promediar ambas dinámicas diluye la señal de cada una.
    - Los *regime-switching models* son estándar en finanzas cuantitativas profesionales. El modelo de Hamilton (1989) es el precursor académico. Fondos como AQR y Bridgewater los usan explícitamente.
    - Si los modelos por régimen aprenden dinámicas más puras (sin mezclar contextos opuestos), deberían ser más precisos *dentro* de su régimen.
    - La pérdida de datos por segmentación (si hay 3 regímenes y los datos se dividen en 3, cada modelo entrena con ~1/3 de los datos) puede ser compensada por la mayor pureza de la señal.
  - **Arquitectura del sistema:**
    ```
    [features t] → [Clasificador de Régimen H-012/H-013]
                        ↓
              ┌─────────┼─────────┐
         Alcista      Lateral   Bajista
              ↓           ↓         ↓
         Modelo_A    Modelo_B   Modelo_C
              ↓           ↓         ↓
              └─────────┼─────────┘
                        ↓
              P(BTC sube en hora t+1)
    ```
  - **Implementación propuesta:**
    - Usar el clasificador de régimen de H-012 (HMM 3 estados) como router
    - Para cada régimen, entrenar LightGBM con los datos históricos de ese régimen exclusivamente
    - En producción: primero clasificar el régimen actual, luego usar el modelo correspondiente
    - Validación: walk-forward donde el clasificador de régimen también se entrena de forma rolling (sin look-ahead bias)
    - Métrica adicional: beyond AUC global, medir AUC por régimen para entender dónde predice mejor
  - **Variantes a explorar:**
    - *Hard routing*: asignar cada hora al régimen más probable, usar ese modelo
    - *Soft routing*: ponderar las predicciones de los 3 modelos por las probabilidades de régimen (`regime3_bull_prob * pred_A + regime3_side_prob * pred_B + regime3_bear_prob * pred_C`)
    - *Selective prediction*: solo hacer predicción cuando la probabilidad de régimen es alta (>70%), abstenerse en régimen incierto
  - **Experimento propuesto:**
    - Prerequisito: H-012 confirmada con AUC > 0.53
    - Entrenar 3 LightGBM (uno por régimen) con las 18 features base + 8 features H-012
    - Soft routing vs hard routing vs modelo único — comparar los 3
    - Walk-forward 49 folds (365 días)
    - Análisis de cuántas horas pasan en cada régimen y si la distribución de target cambia entre regímenes
  - **Criterio de éxito:** AUC > 0.55 en 49 folds con soft routing (superar el umbral de tradeable).
  - **Criterio de rechazo:** AUC < 0.53 — la segmentación no aporta sobre el modelo único.
  - **Riesgo principal:** Con 365 días y 3 regímenes, cada modelo puede tener solo ~1,200-2,000 muestras de entrenamiento por fold — ratio features/muestras problemático de nuevo.
  - **Coste de implementación:** Alto — requiere modificar el pipeline de entrenamiento completo, implementar el router, gestionar la validación walk-forward de dos modelos en cascada.
  - **Prioridad:** Media (solo tiene sentido si H-012 funciona)
  - **Estado:** 🔒 Bloqueada — H-012 refutada (EXP-009) y H-013 refutada (EXP-010). Sin clasificador de régimen predictivo.

- [x] **H-015: Secuencia de velas 15m → predicción de dirección horaria (bottom-up)** → ❌ EXP-011
  - **Idea:** Usar la secuencia completa de velas de 15 minutos de las últimas N horas como input para predecir si BTC cerrará al alza o a la baja en la próxima hora. En lugar de agregar las 15m en estadísticas (como hizo EXP-007 con las 5m), preservar la estructura temporal completa de la secuencia.
  - **Motivación y diferencia con experimentos anteriores:**
    - Una vela de 1h destruye información: una hora que termina plana puede haberlo hecho con un spike y reversión, con una caída y rebote, o moviendose de lado. Las 4 velas de 15m que la componen revelan cuál fue el patrón real.
    - EXP-007 usó estadísticas de 5m (medias de OFI, ratios de volumen) — eso es comprimir las velas en un solo número. H-015 usa la secuencia completa de velas 15m como input multidimensional, preservando el orden temporal.
    - H-011 probó autocorrelación de retornos horarios (1 dimensión por timestep). H-015 usa velas completas de 15m (múltiples dimensiones por timestep: OHLCV + taker), capturando microestructura intradía que no existe en la serie horaria.
    - El timeframe de 15m está disponible directamente en Binance y es un múltiplo exacto de 1h (4 velas = 1 hora), lo que facilita la alineación temporal.
  - **Datos necesarios:**
    - Capturar `BTCUSDT` interval `15m` desde Binance — 365 días × 24h × 4 velas = **35,040 velas**
    - Almacenar en `raw_klines` (misma tabla, `interval='15m'`)
    - Backfill completo antes de ejecutar el experimento
    - Campos relevantes por vela: `open`, `high`, `low`, `close`, `volume`, `taker_buy_volume`
  - **Features por vela 15m (dimensiones del input secuencial):**
    - `ret_15m`: retorno porcentual `(close - open) / open`
    - `range_15m`: rango relativo `(high - low) / open` (volatilidad intravela)
    - `body_ratio_15m`: `(close - open) / (high - low)` — dirección e intensidad del movimiento (positivo = alcista, negativo = bajista)
    - `upper_wick_15m`: `(high - max(open, close)) / (high - low)` — presión vendedora superior
    - `lower_wick_15m`: `(min(open, close) - low) / (high - low)` — presión compradora inferior
    - `volume_ratio_15m`: volumen de esta vela / volumen medio de las últimas 8 velas 15m
    - `taker_buy_ratio_15m`: `taker_buy_volume / volume` (presión de compra agresiva)
  - **Ventanas de secuencia a probar:**
    - N=4: últimas 4 velas 15m = 1 hora de historia (16 dimensiones si flat, 4×7=28 si preservamos estructura)
    - N=8: 2 horas de historia (56 features si flat)
    - N=16: 4 horas de historia (112 features si flat)
    - N=32: 8 horas de historia (224 features si flat)
  - **Modelos a probar:**
    - **Flat input + LightGBM/LogReg**: aplanar la secuencia en un vector (N×7 features), tratar como tabular. Simple, baseline sólido. Si LightGBM supera a LogReg aquí (a diferencia de H-011), indicaría no-linealidad real en la estructura de la secuencia.
    - **LSTM (si PyTorch disponible)**: input secuencial preservando el orden temporal. Solo justificado si el flat + LightGBM muestra señal — no introducir complejidad sin evidencia previa.
  - **Validación:**
    - Walk-forward: 240h train / 168h test / step 168h, ~49 folds
    - Target: `1` si `close_{t+1h} > close_t`, `0` si no (mismo target que todos los experimentos anteriores)
    - Comparar vs EXP-008 baseline (50.7% acc, 0.513 AUC)
  - **Análisis adicional propuesto:**
    - ¿Qué posiciones en la secuencia tienen mayor importancia? (¿importan más las últimas 15m o las de hace 2 horas?)
    - ¿Hay patrones de velas de 15m (ej: 3 velas alcistas seguidas) que correlacionen con el target?
    - Comparar con H-011 (retornos horarios): ¿añade información la granularidad de 15m sobre los retornos 1h?
  - **Implementación:**
    - Nuevo script: `apps/ml/scripts/train_h015_mtf_15m_to_1h.py`
    - Modificar collector para capturar interval `15m` si no está configurado
    - Backfill 365 días de 15m antes de ejecutar
  - **Criterio de éxito:** AUC > 0.53 con flat+LightGBM en 49 folds
  - **Criterio de rechazo:** AUC < 0.52 — la microestructura de 15m no aporta información predictiva para 1h
  - **Prioridad:** Alta — datos accesibles, potencial de capturar información que la vela horaria destruye
  - **Resultado EXP-011:** Best AUC 0.510 (N=16, Config B + LightGBM, 130 features, 49 folds) — por debajo del baseline 0.513. Config A (seq sola): AUC ≤ 0.506. Todas las ventanas (N=4,8,16,32) y ambos modelos dan resultados indistinguibles del azar. Importancia uniforme entre posiciones — sin patrón estructural en la secuencia.
  - **Estado:** ❌ Refutada

- [ ] **H-016: Features horarias → predicción de dirección en 15 minutos (top-down, Polymarket 15m)**
  - **Idea:** Usar las features del modelo horario (tendencia, régimen, volumen, retornos 1h) como contexto para predecir si BTC subirá o bajará en los próximos **15 minutos**. Cambiar el target de predicción de 1h a 15m abre la posibilidad de operar en los **mercados de predicción de 15 minutos de Polymarket**, que actualmente no estamos aprovechando.
  - **Por qué esta hipótesis es estratégicamente diferente a todas las anteriores:**
    - Todos los experimentos (EXP-001 a EXP-008) predicen la dirección de **1 hora**. Este experimento predice **15 minutos** — un problema fundamentalmente distinto.
    - Polymarket ofrece contratos de 15 minutos para BTC (además de los horarios). Si encontramos edge en 15m, tenemos **4 oportunidades de trading por hora** en lugar de 1.
    - Los movimientos de 15m pueden ser más predecibles en el contexto de la tendencia horaria: si el mercado está en tendencia alcista 1h, la probabilidad de que los próximos 15m sean alcistas puede ser mayor.
    - Los mercados de predicción de 15m en Polymarket tienen menos liquidez y participantes sofisticados que los horarios — potencialmente menos eficientes y con más edge disponible.
  - **Datos necesarios:**
    - Los mismos 35,040 velas de 15m que H-015 (compartido, un solo backfill sirve para ambas hipótesis)
    - El target cambia: `1` si `close_{t+15m} > close_t`, `0` si no
    - Sincronización temporal: alinear las features 1h con los timestamps 15m (interpolar o usar el último valor 1h disponible antes de cada timestamp 15m)
    - **Captura de contratos Polymarket 15m**: verificar si la API de Polymarket tiene series de 15m (serie diferente a `series_id=10114` que es horaria). Investigar y añadir al collector si existe.
  - **Features de input (contexto horario + microestructura 15m):**
    - **Bloque A — Features 1h (contexto macro):** las 18 features seleccionadas en EXP-005 (retornos 1h/4h/12h/24h, volatilidad, volumen ratio, regime HMM, lags) — proporcionan el contexto de tendencia horaria
    - **Bloque B — Features 15m (contexto micro):** para cada timestamp 15m, características de las últimas 4 velas 15m:
      - `ret_15m_t-1`, `ret_15m_t-2`, `ret_15m_t-3`, `ret_15m_t-4`: retornos de los últimos 4 períodos de 15m
      - `vol_15m_ratio`: volumen actual 15m / media 8 velas 15m
      - `taker_ratio_15m`: taker_buy / total_volume en última vela 15m
      - `intra_hour_position`: qué fracción de la hora actual ha transcurrido (0.0, 0.25, 0.5, 0.75)
      - `intra_hour_ret`: retorno acumulado desde inicio de la hora actual
    - **Bloque C — Polymarket 15m (si disponible):** precio YES del contrato Polymarket 15m activo como señal de mercado de predicción
  - **Configuraciones a probar:**
    - Config A: Solo Bloque B (features 15m puras) — ¿tiene señal el contexto 15m solo?
    - Config B: Bloque A + Bloque B (contexto 1h + micro 15m) — ¿mejora añadir el contexto macro?
    - Config C: Bloque A + B + C (si Polymarket 15m disponible) — ¿es el precio Polymarket la señal más informativa?
  - **Validación (diferente a los experimentos anteriores):**
    - Ahora hay 4 predicciones por hora → ~4× más muestras: ~35,000 puntos vs ~8,500 en 1h
    - Walk-forward: mantener la misma lógica temporal pero con step de 672 períodos de 15m (= 7 días)
    - Cuidado con la autocorrelación: predicciones de 15m consecutivas son más correlacionadas que las horarias → SE menor pero también se infla el N de muestras aparente
    - Comparar AUC vs un baseline de 50%/0.500 (el target 15m es más ruidoso que el horario)
  - **Análisis específico para Polymarket:**
    - Si el modelo alcanza AUC > 0.53 en 15m, calcular el edge teórico vs precio Polymarket 15m
    - Estimar cuántos contratos por día habría para operar (frecuencia de señal con P > 55%)
    - Calcular P&L hipotético con Kelly fraccionario (1/4 Kelly, bankroll constante)
  - **Implementación:**
    - Nuevo script: `apps/ml/scripts/train_h016_mtf_1h_to_15m.py`
    - Modificar `collector.py` para capturar `BTCUSDT 15m`
    - Investigar y añadir captura de contratos Polymarket 15m a `collector.py`
    - Nuevo endpoint en ml-api: `GET /api/v1/predict/15m` (cuando el modelo tenga edge real)
  - **Criterio de éxito:** AUC > 0.53 en walk-forward. Edge > 2% sobre precios Polymarket 15m.
  - **Criterio de rechazo:** AUC < 0.52 — el contexto horario no mejora la predicción de 15m.
  - **Por qué puede tener más señal que los experimentos 1h:**
    - Los movimientos de 15m dentro de una hora tienen mayor continuidad que los movimientos entre horas distintas
    - El contexto de tendencia horaria puede actuar como "prior" que sesga la probabilidad base de la siguiente vela 15m
    - Menos capital institucional opera en el timeframe de 15m (más ruido explotable)
    - Los mercados Polymarket de 15m son menos líquidos → mayor spread → mayor tolerancia al error del modelo
  - **Riesgo principal:** El target de 15m es mucho más ruidoso que el de 1h (más reversión a la media intradía). Puede que ningún contexto sea suficiente para predecir 15m con edge.
  - **Prioridad:** Muy alta — si funciona, es la hipótesis con aplicación práctica más directa de todo el proyecto
  - **Resultado EXP-012:** Best AUC 0.524 (Config B: Block A+B, 26 features, LightGBM, 49 folds). Config A (micro 15m solas): AUC 0.513-0.522. Config C (ret lags): AUC 0.508-0.521. Baseline: 50%. Threshold: 0.53. La primera vela de la hora (:00) alcanza AUC 0.534 — la señal se degrada hacia :45 (AUC 0.511). Hourly features dominan la importancia (64.8% vs 35.2% micro). Señal estadísticamente significativa (p<0.001, N=34K) pero magnitud insuficiente (1.8pp sobre azar).
  - **Estado:** ⏳ Inconclusa — señal débil real pero no alcanza threshold 0.53 global. Primera vela de hora (:00) marginalmente tradeable (AUC 0.534)

- [x] **H-017: Modelo especializado en la primera vela de cada hora (derivada de H-016)** → ❌ EXP-013
  - **Origen:** EXP-012 (H-016) reveló que el AUC se degrada progresivamente dentro de la hora: posición :00 → AUC 0.534, :15 → 0.529, :30 → 0.521, :45 → 0.511. La señal es 2.3× más fuerte en la primera vela que en la última. H-017 explota exclusivamente este hallazgo.
  - **Idea:** Entrenar un modelo usando **únicamente los datos de la posición :00** (primera vela de cada hora) para predecir la dirección de ese período de 15 minutos. Al eliminar las 3 velas restantes, el modelo aprende con datos más limpios y homogéneos — todas las muestras comparten el mismo contexto (features horarias recién actualizadas, sin información obsoleta).
  - **Hipótesis central:** El modelo entrenado solo con posición :00 tendrá mayor AUC que el modelo general de H-016 en esa misma posición (0.534), porque:
    1. El dataset es homogéneo — todas las muestras tienen el mismo nivel de frescura de la información horaria
    2. El modelo no necesita aprender a discriminar entre posiciones (no se confunde mezclando :00 con :45)
    3. Con ~8.760 muestras exclusivamente de :00 (365 días), el ratio features/muestras mejora respecto al dataset completo 15m
  - **Justificación teórica:**
    - La señal detectada en H-016 proviene del contexto horario recién actualizado al inicio de cada hora. Al entrenar con datos mixtos (las 4 posiciones), el modelo aprende una media que diluye la señal. Un modelo especializado solo en :00 puede capturar patrones específicos de ese momento: la primera reacción del mercado tras el cierre de la vela horaria.
    - En trading, este fenómeno se conoce como **"opening range breakout"** — el movimiento en los primeros minutos de un período suele ser más predecible que los intermedios porque incorpora la información acumulada del período anterior.
    - La posición :00 es el único momento donde el modelo tiene información horaria completamente sincronizada con el timestamp. Es el único punto donde la señal horaria y la señal de 15m coinciden perfectamente en el tiempo.
  - **Dataset:**
    - Filtrar el dataset de H-016 para usar solo filas con `intra_hour_position == 0.0` (posición :00)
    - ~8.760 muestras (1 por hora × 365 días) — misma cantidad que el dataset horario
    - Target: `1` si `close[:00+15m] > close[:00]`, `0` si no
    - Target distribution esperada: ~50/50 (confirmar)
  - **Features (las mismas que Config B de H-016):**
    - **Bloque A (18 features horarias):** retornos 1h/4h/12h/24h, volatilidad, volumen ratio, regime HMM, lags 1-6
    - **Bloque B (micro 15m, sin intra_hour_position ni intra_hour_ret):** ret_15m_lag1..lag4, vol_15m_ratio, taker_ratio_15m
    - Total: 24 features (se elimina `intra_hour_position` = siempre 0.0, e `intra_hour_ret` = siempre ~0 al inicio de hora)
  - **Validación:**
    - Walk-forward: 240 muestras train (~10 días de posiciones :00) / 168 muestras test (~7 días) / step 168
    - ~25 folds (menos que H-016 por tener 1/4 de los datos)
    - Comparar vs H-016 posición :00 (AUC 0.534) — ¿el modelo especializado supera al general en este slot?
  - **Configuraciones:**
    - Config A: 18 features horarias solas (sin contexto 15m) — ¿toda la señal viene del contexto 1h?
    - Config B: 18 horarias + 6 micro 15m = 24 features (modelo completo)
    - Config C: Solo 4 retornos lag 15m — ¿la autocorrelación de 15m sola es suficiente?
  - **Análisis adicional:**
    - Si AUC > 0.53: calcular edge teórico vs precio Polymarket (si disponible) o vs 50% base
    - Estimar P&L con Kelly fraccionario (f=0.25) asumiendo fee de Polymarket ~2%
    - ¿Cuántas horas al día daría señal si aplicamos filtro de confianza (P > 55%)?
    - Curva de calibración: ¿las probabilidades predichas son realistas?
  - **Criterio de éxito:** AUC > 0.55 en walk-forward (superar umbral original del proyecto). Si AUC > 0.53 pero < 0.55: señal débil pero real, explorar con datos de Polymarket 15m reales.
  - **Criterio de rechazo:** AUC ≤ 0.52 — la especialización no aporta sobre el modelo general.
  - **Riesgo principal:** Con solo ~8.760 muestras y walk-forward, cada fold de test tiene ~168 muestras → SE ≈ 3.9%. Resultado menos robusto estadísticamente que H-016 (que tenía 34K muestras).
  - **Coste de implementación:** Muy bajo — reutilizar exactamente el script de H-016, filtrar por posición :00 y reentrenar.
  - **Prioridad:** Muy alta — es la hipótesis con mayor potencial real de todo el proyecto hasta ahora
  - **Resultado EXP-013:** Best AUC 0.526 (Config C: 4 ret lags 15m + LogReg, 49 folds) — por debajo del baseline H-016 :00 (AUC 0.534). Config A (18 hourly solas): AUC 0.508-0.511. Config B (24 full): AUC 0.511. La especialización pierde 3/4 de los datos de entrenamiento sin ganar homogeneidad suficiente. La señal en :00 de H-016 proviene de la autocorrelación débil de retornos 15m amplificada por 4× más datos de entrenamiento, no de un patrón específico de "opening range".
  - **Estado:** ❌ Refutada

- [ ] **H-023: Binance Top Trader Long/Short Ratio como señal de smart money**
  - **Idea:** Binance publica cada 5 minutos el ratio largo/corto de sus cuentas de futuros, segmentado en tres niveles: traders globales, top traders por cuenta y top traders por posición. Los "top traders" son las cuentas con mayor volumen operado — probablemente institucionales y traders profesionales. Cuando este ratio es extremo (demasiados largos o demasiados cortos), el mercado tiende a revertir porque esas posiciones deben liquidarse eventualmente.
  - **Por qué este dato es diferente a todo lo probado hasta ahora:**
    - No deriva del precio (como indicadores técnicos, retornos, volatilidad)
    - Refleja el posicionamiento REAL de otros participantes del mercado — qué están haciendo, no qué ha hecho el precio
    - El ratio de top traders es especialmente valioso: estas cuentas tienen más información y recursos que el trader retail medio
    - Es accesible en tiempo real vía API pública de Binance sin autenticación — directamente usable en producción
  - **Fuente de datos:** Binance Futures API (pública, sin API key):
    - `GET https://fapi.binance.com/futures/data/globalLongShortAccountRatio?symbol=BTCUSDT&period=1h&limit=500`
    - `GET https://fapi.binance.com/futures/data/topLongShortAccountRatio?symbol=BTCUSDT&period=1h&limit=500`
    - `GET https://fapi.binance.com/futures/data/topLongShortPositionRatio?symbol=BTCUSDT&period=1h&limit=500`
    - Histórico disponible: ~30 días por endpoint (limit=500 a 1h). Para 365 días hay que empezar a capturar.
    - **Nota crítica:** Binance solo guarda ~30 días de histórico para estos endpoints. El backfill máximo disponible hoy es ~500 horas (~21 días). Para este experimento usaremos los datos disponibles y aceptaremos el dataset reducido.
  - **Features a generar:**
    - `ls_global_ratio`: ratio global largo/corto (>1 = más largos, <1 = más cortos)
    - `ls_top_account_ratio`: ratio de top traders por cuenta
    - `ls_top_position_ratio`: ratio de top traders por posición (el más relevante — tamaño de posición)
    - `ls_top_vs_global`: diferencia entre top traders y ratio global (si top traders están más cortos que el retail = señal bajista fuerte)
    - `ls_top_extreme_long`: 1 si ls_top_position_ratio > percentil 75 histórico (crowd demasiado largo = señal contrarian bajista)
    - `ls_top_extreme_short`: 1 si ls_top_position_ratio < percentil 25 histórico (señal contrarian alcista)
    - `ls_top_ratio_change_3h`: cambio del ratio de top traders en las últimas 3 horas (¿están acumulando o distribuyendo?)
  - **Experimento:**
    - Backfill inmediato de los ~500h disponibles (~21 días) de los tres endpoints
    - Almacenar en nueva tabla `raw_long_short` en la BD
    - Entrenar con los datos disponibles (~500 muestras), walk-forward adaptado: 240 train / 60 test / step 60 (~4 folds — pocas, pero es lo que hay)
    - Si señal prometedora: continuar capturando y re-evaluar en 30-60 días con más datos
    - Configuraciones: (A) 7 features LS solas, (B) 18 base + 7 LS = 25 features
    - Modelos: LightGBM + LogReg
  - **Limitación principal:** ~500h de histórico → muy pocos folds de walk-forward. Los resultados serán indicativos, no conclusivos. Necesitan validación con más datos.
  - **Uso en producción:** Si hay señal, este dato se puede consultar en tiempo real cada hora antes de decidir si operar en Polymarket. Zero infraestructura adicional — misma API de Binance que ya usamos.
  - **Criterio de éxito:** AUC > 0.55 con los datos disponibles (umbral más alto porque el dataset es pequeño y los resultados menos robustos).
  - **Criterio de rechazo:** AUC < 0.52 — sin señal incluso con datos frescos.
  - **Prioridad:** Muy alta — máximo potencial práctico, mínima fricción de implementación
  - **Resultado EXP-015:** **Best AUC 0.557** (Config A: 7 LS features only + LightGBM, 4 folds, 494 muestras). Config A + LogReg: AUC 0.554. Config B (25 combined): AUC 0.428-0.487 (overfitting por 25f/240 muestras). **Primer resultado del proyecto que supera AUC 0.55.** La señal es contrarian: ls_top_position_ratio correlaciona -0.063 con target (muchos largos → baja). `ls_top_ratio_change_3h` es la feature #1 (27% importancia). Las features binarias extremas (P25/P75) no aportan. Top traders son más cautos que retail (ls_top_vs_global = -0.657).
  - **LIMITACIÓN:** Solo 4 folds / 494 muestras / 21 días. SE ≈ 3.2%. Resultado borderline significativo. Necesita ≥60 días más de datos para validación robusta.
  - **Estado:** ⏳ Indicativa positiva — señal prometedora pero insuficientes datos para confirmar. Capturar datos continuamente y re-evaluar en 30-60 días.

- [ ] **H-018: CVD (Cumulative Volume Delta) como señal de divergencia precio-flujo**
  - **Origen:** Literatura 2023-2025 identifica CVD como señal accionable para predicción horaria. Los datos necesarios (taker_buy_volume) ya están en raw_klines.
  - **Idea:** CVD = suma acumulada de (taker_buy_volume - taker_sell_volume) en una ventana rodante. Cuando el precio sube pero CVD baja (divergencia bajista) o el precio baja pero CVD sube (divergencia alcista), el precio tiende a revertir hacia CVD. Esta divergencia captura presión "oculta" del mercado que el precio todavía no ha reflejado.
  - **Diferencia con OFI (EXP-007):** OFI midió el ratio taker_buy/total en ventanas de 5-30 minutos. CVD acumula el delta neto (compras - ventas) en ventanas más largas y construye señales de divergencia con el precio — algo fundamentalmente distinto.
  - **Features a generar:**
    - `cvd_1h`: CVD acumulado de la última hora (taker_buy - taker_sell sumado en 12 velas 5m)
    - `cvd_4h`: CVD acumulado de las últimas 4 horas
    - `cvd_24h`: CVD acumulado de las últimas 24 horas
    - `cvd_price_divergence_1h`: correlación entre retorno de precio y CVD en la última hora (si < 0, divergencia)
    - `cvd_momentum`: CVD_1h / CVD_4h (¿está acelerando o desacelerando el flujo neto?)
    - `cvd_cumulative_zscore`: z-score del CVD acumulado vs media y std de últimas 168h
  - **Validación:** walk-forward 49 folds, 365 días. Config: 18 base + 6 CVD = 24 features. Baseline: EXP-008 (0.513 AUC).
  - **Datos disponibles:** `taker_buy_volume` en raw_klines 5m y 1h. `taker_sell_volume = volume - taker_buy_volume`. No requiere nuevas fuentes.
  - **Prioridad:** Alta — datos disponibles, señal respaldada por literatura reciente (arXiv 2025)
  - **Estado:** ⏳ Pendiente

- [ ] **H-019: Fear & Greed Index como filtro de régimen y señal contrarian**
  - **Origen:** Literatura identifica el Fear & Greed Index como indicador contrarian: miedo extremo = oportunidad de compra, avaricia extrema = señal de techo.
  - **Idea:** El Fear & Greed Index (alternative.me) mide el sentimiento del mercado crypto en escala 0-100 (0=miedo extremo, 100=avaricia extrema). Es dato diario, gratuito, y captura psicología del mercado de forma más directa que Google Trends. A diferencia de Trends (que busca volumen de búsquedas), F&G agrega volumen, dominancia BTC, momentum, redes sociales y encuestas.
  - **Por qué puede funcionar donde Google Trends falló:** F&G está específicamente diseñado para crypto, se actualiza diariamente (vs Trends que es semanal) y tiene interpretación contrarian clara: cuando todo el mundo tiene miedo es cuando hay que comprar, y viceversa.
  - **Features a generar:**
    - `fng_value`: valor actual del índice (0-100)
    - `fng_zscore_30d`: z-score del valor vs media 30 días (extremos estadísticos)
    - `fng_change_3d`: cambio en 3 días (¿está el sentimiento girando?)
    - `fng_extreme_fear`: 1 si fng_value < 25 (señal contrarian alcista), 0 si no
    - `fng_extreme_greed`: 1 si fng_value > 75 (señal contrarian bajista), 0 si no
    - `fng_regime`: 0=miedo extremo, 1=miedo, 2=neutral, 3=avaricia, 4=avaricia extrema
  - **Implementación:** API gratuita `https://api.alternative.me/fng/?limit=365` devuelve 365 días de histórico. Añadir al collector con frecuencia diaria.
  - **Validación:** Igual que H-018. Combinar con las 18 features base.
  - **Prioridad:** Media-alta — bajo coste, datos históricos disponibles inmediatamente
  - **Estado:** ⏳ Pendiente

- [x] **H-020: Log-returns + rolling z-score (normalización correcta para series no-estacionarias)** → ❌ EXP-014
  - **Origen:** Literatura (López de Prado, múltiples estudios 2023-2025) indica que usar retornos simples en lugar de log-returns y normalización global en lugar de rolling puede sesgar los modelos y ocultar señal real.
  - **Idea:** Todos los experimentos anteriores usarían retornos simples y normalización global. Cambiar a log-returns + rolling z-score puede mejorar la señal.
  - **HALLAZGO DE AUDITORÍA:** El pipeline **YA usa log-returns** (`np.log(current/past)` en `price.py:71`) desde el primer experimento. La premisa de la hipótesis era incorrecta. Solo se probó el efecto de rolling z-score (ventana 168h, clip ±5) vs normalización actual (StandardScaler global para LogReg, nada para LightGBM).
  - **Resultado EXP-014:** Rolling z-score → LogReg AUC 0.516 (+0.005 vs raw 0.511), LightGBM AUC 0.507 (-0.006 vs raw 0.513). Delta dentro del ruido (per-fold std ~0.045). Ningún modelo supera 0.52 AUC. La normalización funciona técnicamente (centra features, reduce skewness) pero no aporta señal nueva. LightGBM es invariante a normalización (tree-based). LogReg mejora calibración ligeramente (Brier -0.004) pero no discriminación.
  - **Estado:** ❌ Refutada — premisa incorrecta (ya se usaban log-returns) y rolling z-score no mejora predicción

- [ ] **H-021: Arbitraje de latencia en Polymarket 15m (estrategia sin predicción)**
  - **Origen:** El hallazgo más importante del documento externo. Los bots más rentables de Polymarket NO predicen dirección — explotan el retraso entre el movimiento de precio en Binance y la actualización de precios en Polymarket. Un bot documentado convirtió $313 en $414,000 en un mes con tasa de éxito del 98%.
  - **Idea:** Esta hipótesis es un cambio de paradigma completo. En lugar de predecir si BTC subirá o bajará, detectar cuándo BTC YA ha subido o bajado en Binance pero Polymarket todavía no ha actualizado su precio. En ese momento, el resultado ya está prácticamente decidido — solo hay que apostar rápido en el lado correcto antes de que Polymarket se actualice.
  - **Funcionamiento:**
    - Monitorear precio BTC en Binance en tiempo real (websocket 1s o 1m)
    - Monitorear precio YES/NO del contrato activo de 15m en Polymarket CLOB API
    - Si en los últimos 2-3 minutos BTC ha subido X% en Binance y el contrato YES sigue en ~50%, el contrato está MIS-PRICED
    - Comprar YES inmediatamente — el precio de Polymarket actualizará en segundos
  - **El edge no viene de predecir: viene de detectar retraso de información**
    - Binance procesa millones de operaciones por segundo con latencia de microsegundos
    - Polymarket es un smart contract en Polygon con latencia de segundos-minutos para actualizar precios
    - Este gap de latencia es el edge — no necesitas ser más inteligente que el mercado, solo más rápido que la actualización de Polymarket
  - **Implementación técnica:**
    - Websocket a Binance: `wss://stream.binance.com/ws/btcusdt@kline_1m` (velas 1m en tiempo real)
    - Polling a Polymarket CLOB: `GET /markets/{market_id}/orderbook` cada 5-10 segundos
    - Señal de entrada: si `|ret_btc_2m| > umbral` (ej: 0.15%) Y `|polymarket_price - 0.5| < 0.05` → hay lag
    - Umbral de entrada calibrado para cubrir fees de Polymarket (~2% por lado = necesitas >4% de edge)
  - **Limitaciones a considerar:**
    - Polymarket puede tener market makers sofisticados que ya actualizan precios antes que nosotros
    - La liquidez (~$5,000-15,000 por lado) limita el tamaño de posición
    - La competencia de otros bots puede erosionar el edge rápidamente
    - Requiere ejecución en tiempo real (infraestructura diferente al pipeline batch actual)
  - **Validación:**
    - No es un experimento ML tradicional — es un backtest de estrategia
    - Usar datos históricos de Binance 1m + precio histórico de contratos Polymarket 15m (si disponible)
    - Simular: cada vez que BTC movió >X% en 2m, ¿cuánto tardó Polymarket en actualizar? ¿Era la señal explotable?
    - Calcular P&L esperado después de fees con diferentes umbrales de entrada
  - **Prioridad:** MUY ALTA — el mayor potencial de ROI de todas las hipótesis. Es la estrategia documentada como más exitosa en Polymarket.
  - **Estado:** ⏳ Pendiente (requiere investigar disponibilidad de datos históricos Polymarket CLOB)

- [ ] **H-022: Fibonacci lag sequences como features multi-escala**
  - **Origen:** El ganador de la competición G-Research Crypto Forecasting (Kaggle) usó lags en secuencia Fibonacci (55, 210, 340, 890, 3750 minutos) — un enfoque elegante que captura múltiples escalas temporales sin redundancia entre features.
  - **Idea:** En lugar de usar lags en intervalos regulares (1h, 4h, 12h, 24h), usar la secuencia de Fibonacci en minutos para capturar dependencias a múltiples escalas con mínima correlación entre features. La progresión Fibonacci crece exponencialmente, espaciando los lags de forma que cubran tanto el corto plazo (55m ≈ 1h) como el medio plazo (3750m ≈ 62h) sin solapamiento.
  - **Lags de Fibonacci en minutos → horas equivalentes:**
    - 55m ≈ 1h (corto plazo, captura momentum inmediato)
    - 210m = 3.5h (captura movimiento de media sesión)
    - 340m ≈ 5.7h (captura dinámica de sesión completa)
    - 890m ≈ 14.8h (captura ciclo día/noche)
    - 3750m = 62.5h (captura tendencia de 2-3 días)
  - **Ventaja sobre lags regulares:** Los lags de 1h, 4h, 12h, 24h están altamente correlacionados entre sí. Los lags Fibonacci están más ortogonales — cada uno captura una escala temporal diferente con mínima redundancia.
  - **Features a generar (para predicción 1h):** `ret_fib_55m`, `ret_fib_210m`, `ret_fib_340m`, `ret_fib_890m`, `ret_fib_3750m` (retorno desde hace exactamente ese número de minutos hasta ahora)
  - **Datos necesarios:** raw_klines 15m (ya disponibles) para calcular lags precisos en minutos
  - **Validación:** Sustituir los 6 lags actuales (r_lag_1 a r_lag_6) por los 5 lags Fibonacci + re-ejecutar con 18 features base modificadas. Walk-forward 49 folds, 365 días.
  - **Prioridad:** Media — bajo coste de implementación, respaldado por evidencia empírica (ganador de Kaggle)
  - **Estado:** ⏳ Pendiente

## Refutadas

- [x] **H-000: Indicadores técnicos estándar predicen BTC 1h** → ❌ EXP-001
  - 32 features técnicas + temporales. Accuracy 49.4%, ROC-AUC 0.505. Coin flip.

- [x] **H-002: Funding rate divergence predice reversión** → ❌ EXP-002
  - 6 funding features (rate, zscore, ma, change, extreme, cumulative_3d). Todas con importancia 0.

- [x] **H-003: Order flow imbalance en ventana corta** → ❌ EXP-007
  - 7 features OFI (5m/15m/30m/60m, momentum, extreme, volume_spike). Combined 25 → 51.8%/0.517 AUC (peor que 52.7% baseline). OFI sola → 50.0%. Sin señal.

- [ ] **H-011: Autocorrelación de retornos horarios** → ⏳ EXP-004 (re-run 180d)
  - Re-run con 4,320 klines: LogReg N=6 → 52.2% acc, AUC 0.531 (baseline 50.1%). Señal débil, inconclusa.

- [x] **H-012: HMM 3 estados de tendencia** → ❌ EXP-009
  - HMM 3 estados sobre retornos horarios (no volatilidad). 8 features (probabilidades de estado, transiciones, persistencia, confianza). Config A (replace): AUC 0.509, Config B (solo): AUC 0.490-0.493, Config C (ablation): AUC 0.507-0.508. Todo por debajo del baseline 0.513. El régimen de mercado es descriptivo pero no predictivo para BTC 1h.

- [x] **H-013: Exponente de Hurst** → ❌ EXP-010
  - Hurst R/S en ventanas rodantes 168h/336h/720h. 6 features (3 Hurst continuos + trend + regime + momentum_signal). Config A (18+6=24f): AUC 0.508-0.509. Config B (6 Hurst solas): AUC 0.505-0.506. Config C (2 destiladas): AUC 0.501-0.511. Baseline 0.513. El Hurst varía (mean=0.56, std=0.12, 59.5% momentum) pero no predice dirección 1h.

- [x] **H-015: Secuencia de velas 15m → predicción horaria (bottom-up)** → ❌ EXP-011
  - 35,040 velas 15m (365d), 7 features/vela (ret, range, body_ratio, upper/lower_wick, volume_ratio, taker_buy_ratio). Secuencias flat N=4,8,16,32. Config A (seq sola): AUC ≤ 0.506. Config B (18 base + seq): AUC ≤ 0.510. Baseline 0.513. La microestructura de 15m no predice dirección 1h. Importancia uniforme entre posiciones — sin patrón temporal.

- [x] **H-017: Modelo especializado en primera vela de cada hora** → ❌ EXP-013
  - 8,590 muestras (posición :00 only, 365d). 3 configs: A (18 hourly), B (24 full), C (4 ret lags 15m). Best AUC 0.526 (Config C + LogReg, 49 folds) — por debajo del baseline H-016 :00 (AUC 0.534). La especialización pierde 3/4 de los datos de entrenamiento sin ganar suficiente homogeneidad. La señal viene de autocorrelación 15m, no de "opening range".

- [x] **H-020: Rolling z-score normalization** → ❌ EXP-014
  - Premisa incorrecta: el pipeline ya usaba log-returns, no retornos simples. Solo se probó rolling z-score (168h) vs normalización global. LogReg AUC 0.516 (+0.005), LightGBM AUC 0.507 (-0.006) — ambos dentro del ruido. La normalización no es el problema.

---

## H-024: Bybit Long/Short Ratio — Full Historical Dataset

**Motivación:** Bybit API soporta paginación con cursor, proveyendo 500+ días de ratio L/S global. Con datos desde 2022-09-21 se obtienen 49 folds reales (vs 4 de EXP-015), permitiendo validación estadísticamente robusta de la señal L/S encontrada en EXP-015.
**Dependencia:** EXP-015 (H-023)
**Diferencia respecto a H-023:** Usa Bybit (global account ratio) en lugar de Binance (top-trader ratios); walk-forward estándar 240/168/168 en lugar de 240/60/60.
**Features:** 8 derivadas del ratio L/S de Bybit: long_ratio, short_ratio, ls_ratio, cambios 1h/3h/6h, extremos largo/corto.
**Estado:** ❌ REFUTADA (EXP-016, 2026-02-22) — AUC 0.515 con 49 folds. EXP-015 era ruido estadístico (4 folds insuficientes).
**Aprendizaje:** El ratio global de cuentas no tiene señal. La señal específica de top traders de Binance requiere validación con 60+ días de datos continuos.

---

## H-025: Smart Money 5m — Predicción de Mercado 5m BTC

**Motivación:** El posicionamiento de holders en mercados Polymarket de 5 minutos de BTC, ponderado por su PnL histórico, podría predecir el outcome del mercado. Los traders más rentables (mayor PnL) tienden a posicionarse correctamente.
**Dependencia:** Smart money 5m collector (series_id=10684, operativo desde 2026-02-25).
**Diferencia respecto a pipeline horario:** Cada mercado de 5m resuelto es una muestra. No usa tabla `features` ni `FeaturePipeline`. Pipeline standalone con ~12× más datos de entrenamiento.
**Features:** ~21 features en 5 grupos: holder positioning (8), market prices (3), temporal evolution (3), BTC context (5), temporal cyclic (2). Feature estrella: `sm5_pnl_weighted_lean` — lean ponderado por PnL de traders.
**Walk-forward:** 864/288/288 (~3 días train / 1 día test / 1 día step). Con 7 días → 4 folds.
**Estado:** 🧪 EN PRUEBA (EXP-017, 2026-02-26) — Script y features implementados, pendiente acumulación de datos (>= 7 días desde 2026-02-25).
**Umbral éxito:** AUC > 0.55. Marginal: 0.52-0.55. Refutada: < 0.52.

**Resultado final (2026-03-14):**
- AUC inicial reportado: 0.815 — FALSO por leakage doble
- **Leakage 1:** BTC features computadas con `end_date` (cierre del mercado) en lugar de T-10min pre-apertura. `btc_return_5m` ≈ label.
- **Leakage 2:** `polymarket_trader_stats.pnl` sin corte temporal — PnL futuro en folds del pasado.
- AUC limpio (13 folds, sin leakage): **0.664 (LogReg, C_full)**
  - Config A (solo holders): 0.503 — ruido
  - Config B (holders + BTC): 0.518 — ruido
  - Config C_full (completo): 0.664 — señal real (requiere combinación de todos los grupos)
- Features PnL excluidas permanentemente hasta reconstrucción histórica
- Modelo `sm5_logreg_clean v1` en producción desde 2026-03-14 15:01 UTC

---

## H-026: BTC Basis (perp/spot) como señal de apalancamiento

**Motivación:** El basis perp/spot mide la prima que los traders pagan por exposición apalancada. Un basis positivo y creciente sugiere presión compradora apalancada; un basis negativo o comprimido puede preceder reversión.
**Features:** `btc_basis` (perp_close - spot_close)/spot_close, `btc_basis_change_15m` (cambio en 3 velas), `btc_funding_premium` (basis anualizado como proxy de funding rate).
**Diferencia respecto a H-002:** H-002 usó funding rates discretos (cada 8h) sin señal. H-026 usa el basis continuo 5m como proxy sintético de funding.
**Estado:** 🧪 EN PRUEBA (EXP-018, 2026-03-15)

**Resultado preliminar (EXP-018):**
- CV AUC: 0.5322 (+0.0315 vs anterior 0.5007) — mayor delta individual en pipeline sm5
- Correlaciones modestas (0.04) pero consistentes
- `btc_basis` y `btc_funding_premium` son linealmente idénticos; evaluar consolidar en una sola feature
- Modelo `sm5_logreg_clean v4` en producción desde 2026-03-15
**Umbral confirmación:** AUC sostenida > 0.53 en validación con más datos (~30+ días).

---

## H-027: Derived signals (rolling imbalance, VWAP, interactions)

**Motivación:** Raw scanner correlations (ρ up to +0.273 for VWAP deviation) suggest derived features from existing data may carry predictive power for BTC direction.
**Features tested (EXP-020):** taker_imbalance_3c/5c/10c, vwap_deviation, oi_change_rate_1h/4h, holder_velocity×btc_return_15m, btc_basis×btc_return_15m, holder_count×btc_return_15m
**Estado:** ❌ REFUTADA (EXP-020, 2026-03-15)

**Resultado:**
- Scanner found 12 approved signals with ρ up to +0.273 (vwap_deviation)
- But in the Polymarket model (5,104 samples, pre-market snapshots), no improvement: AUC 0.5142 vs baseline 0.5286
- Key insight: scanner measures raw kline-to-kline correlation (30,663 samples) which doesn't transfer to Polymarket pre-market prediction
- Interaction features cause overfitting (largest coefficient but negative AUC delta)
- Alternative architectures (polynomial LogReg, regularized LightGBM) also degrade

**Lección:** High scanner ρ on raw time series data is necessary but not sufficient for Polymarket feature improvement. The scanner and model operate on fundamentally different data slices.

---

## H-028: Black-Scholes touch probability for barrier option markets (series 10016)

- **Origen:** Polymarket "Bitcoin Hit Price Monthly" (series 10016) are barrier options — "Will BTC touch $X by month end?" The key inputs are distance to barrier, realized volatility, and time remaining.
- **Idea:** Black-Scholes barrier touch formula gives theoretical probability. If our vol estimate is better than the crowd's, BS_prob will be miscalibrated vs market price, creating exploitable edge.
- **Features:** `abs_distance_pct`, `btc_vol_24h/7d/30d`, `days_remaining`, `bs_prob_nodrift`, `bs_prob_withdrift`, `distance_pct` (sign = up vs down barrier)
- **Validación:** Fetch all historical resolved markets from Gamma API, compute BS prob, compare to outcomes (Spearman ρ), calibration curve, edge distribution.
- **Criterio de éxito:** Spearman ρ(bs_prob, outcome) > 0.3 AND identifiable systematic mispricing.
- **Criterio de rechazo:** ρ < 0.1 or data too sparse (< 50 markets).
- **Estado:** 🧪 En prueba — infrastructure built (EXP-026), awaiting data collection + analysis
