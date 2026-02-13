# PLAN DE PROYECTO: Polymarket BTC Hourly Predictor

## Contexto del proyecto

Estamos construyendo un sistema de predicción para apostar en contratos horarios de Bitcoin en Polymarket. El sistema debe predecir si BTC sube o baja en la próxima hora y comparar esa predicción con el precio de Polymarket para encontrar apuestas con valor esperado positivo.

**Principio clave**: No necesitamos predecir Bitcoin perfectamente. Necesitamos predecir MEJOR que el consenso del mercado reflejado en el precio de Polymarket. Solo apostamos cuando nuestro modelo diverge significativamente del precio del mercado.

**Stack tecnológico**: Python 3.11+, PostgreSQL con TimescaleDB (o SQLite + Parquet para MVP), PyMC/NumPyro, LightGBM, scikit-learn.

---

## Estructura del proyecto

```
polymarket-btc-predictor/
├── README.md
├── pyproject.toml
├── .env.example                  # API keys template
├── config/
│   └── settings.py               # Configuración centralizada (Pydantic Settings)
├── src/
│   ├── __init__.py
│   ├── data/                     # CAPA 1: Data Layer
│   │   ├── __init__.py
│   │   ├── collectors/
│   │   │   ├── __init__.py
│   │   │   ├── binance.py        # Recolector de datos de Binance
│   │   │   ├── polymarket.py     # Recolector de datos de Polymarket
│   │   │   └── macro.py          # Datos macro (S&P500 futures, DXY) - placeholder
│   │   ├── storage.py            # Abstracción de almacenamiento (Parquet para MVP)
│   │   └── schemas.py            # Schemas de datos (dataclasses/pydantic)
│   ├── features/                 # CAPA 2: Feature Layer
│   │   ├── __init__.py
│   │   ├── price_features.py     # Features de price action
│   │   ├── volume_features.py    # Features de volumen y microestructura
│   │   ├── temporal_features.py  # Features temporales (hora, día, mercados)
│   │   └── pipeline.py           # Pipeline completo de features
│   ├── models/                   # CAPA 3: Model Layer
│   │   ├── __init__.py
│   │   ├── base.py               # Clase base abstracta para modelos
│   │   ├── bayesian_logistic.py  # Modelo 1: Regresión logística bayesiana (PyMC)
│   │   ├── hmm_regime.py         # Modelo 2: HMM + logística por régimen
│   │   ├── gradient_boost.py     # Modelo 3: LightGBM calibrado
│   │   └── ensemble.py           # Ensemble de modelos
│   ├── evaluation/               # Evaluación y backtesting
│   │   ├── __init__.py
│   │   ├── walk_forward.py       # Walk-forward validation engine
│   │   ├── metrics.py            # Brier score, calibración, expected value
│   │   └── polymarket_edge.py    # Análisis de edge vs Polymarket
│   ├── decision/                 # CAPA 4: Decision Layer
│   │   ├── __init__.py
│   │   ├── kelly.py              # Criterio de Kelly fraccionario
│   │   └── strategy.py           # Lógica de decisión de apuestas
│   └── orchestrator.py           # Orquestador principal del pipeline
├── notebooks/
│   ├── 01_eda_polymarket.ipynb   # Análisis exploratorio de Polymarket
│   ├── 02_feature_analysis.ipynb # Análisis de features
│   └── 03_model_comparison.ipynb # Comparación de modelos
├── scripts/
│   ├── collect_data.py           # Script para recolección continua
│   ├── backfill_history.py       # Script para cargar datos históricos
│   ├── train_models.py           # Entrenamiento de modelos
│   ├── evaluate.py               # Evaluación walk-forward
│   └── paper_trade.py            # Paper trading en tiempo real
└── tests/
    ├── test_features.py
    ├── test_models.py
    └── test_decision.py
```

---

## FASE 1: Data Layer

### 1.1 Configuración (`config/settings.py`)

```python
"""
Usar pydantic-settings para configuración.
Cargar API keys y parámetros desde .env
"""
# Parámetros clave:
# - BINANCE_API_KEY, BINANCE_API_SECRET (solo lectura, no necesita trading)
# - DATA_DIR: directorio para almacenar Parquet files (default: ./data)
# - COLLECTION_INTERVAL_SECONDS: 300 (5 minutos)
# - TARGET_HORIZON_MINUTES: 60 (predicción a 1 hora)
# - LOOKBACK_DAYS: 90 (datos históricos para entrenamiento)
```

### 1.2 Schemas de datos (`src/data/schemas.py`)

Definir dataclasses o modelos Pydantic para:

```python
# OHLCVData: timestamp, open, high, low, close, volume, 
#            quote_volume, taker_buy_volume, taker_sell_volume, num_trades
# FundingRateData: timestamp, funding_rate, mark_price, index_price
# PolymarketData: timestamp, contract_id, yes_price, no_price, volume, liquidity
# FeatureVector: timestamp, feature_dict, target (1=subió, 0=bajó)
```

### 1.3 Recolector Binance (`src/data/collectors/binance.py`)

```python
"""
Usar la API REST pública de Binance (no requiere autenticación para datos de mercado).
Endpoints necesarios:
- GET /api/v3/klines - OHLCV candlesticks (par: BTCUSDT)
- GET /fapi/v1/fundingRate - Funding rates de futuros perpetuos (par: BTCUSDT)
- GET /fapi/v1/ticker/24hr - Estadísticas 24h

Implementar:
- fetch_klines(symbol, interval, start_time, end_time) -> List[OHLCVData]
  * interval="5m" para recolección en tiempo real
  * interval="1h" para backfill histórico
- fetch_funding_rate(symbol) -> FundingRateData
- fetch_24h_stats(symbol) -> dict con volume, high, low, etc.
- backfill_history(days=90) -> descarga histórico completo

NOTAS:
- Binance devuelve max 1000 candles por request, paginar si necesario
- Rate limit: 1200 requests/min (más que suficiente)
- Usar aiohttp o httpx para requests async
- Manejar errores de red con retry exponencial (tenacity)
- Timestamps en UTC siempre
"""
```

### 1.4 Recolector Polymarket (`src/data/collectors/polymarket.py`)

```python
"""
Polymarket usa la API de CLOB (Central Limit Order Book).
Documentación: https://docs.polymarket.com/

Necesitamos:
- Buscar mercados activos de BTC hourly (buscar por tag o nombre)
- Obtener precios actuales (probabilidades implícitas)
- Obtener histórico de precios/trades de contratos pasados

Implementar:
- fetch_active_btc_markets() -> List[PolymarketData]
  * Filtrar mercados que sean del tipo "Will BTC be above $X at Y time?"
- fetch_market_history(condition_id) -> List[PolymarketData]
- fetch_orderbook(token_id) -> dict con bids, asks, spread

NOTAS:
- La API de Polymarket puede cambiar. Verificar docs actuales.
- Los contratos horarios pueden tener estructura variable.
- Guardar el spread bid-ask porque afecta al edge real.
- Si la API de Polymarket es difícil de acceder, como alternativa
  empezar con datos simulados basados en el precio real de BTC
  (asumiendo que Polymarket refleja ~50% cuando el precio está flat).
"""
```

### 1.5 Almacenamiento (`src/data/storage.py`)

```python
"""
Para el MVP usar Parquet files organizados por tipo y fecha.
Estructura:
  data/
    raw/
      binance_klines/    # Un parquet por día: 2024-01-15.parquet
      binance_funding/
      polymarket/
    features/            # Feature vectors calculados
      features.parquet   # Un archivo consolidado
    models/              # Modelos serializados
    results/             # Resultados de backtesting

Implementar:
- save_dataframe(df, category, date) -> path
- load_dataframe(category, start_date, end_date) -> pd.DataFrame
- load_all(category) -> pd.DataFrame (concat de todos los parquet)

NOTAS:
- Parquet es eficiente, columnar, y con tipos fuertes.
- Para producción futura migrar a TimescaleDB.
- Asegurar que no hay duplicados al guardar (upsert por timestamp).
"""
```

---

## FASE 2: Feature Layer

### 2.1 Features de Price Action (`src/features/price_features.py`)

```python
"""
Todas las features se calculan sobre el DataFrame de OHLCV.
Input: DataFrame con columnas [timestamp, open, high, low, close, volume]
Output: DataFrame con las features calculadas

Features a implementar:

RETORNOS (capturan momentum):
- return_1h: retorno logarítmico de la última hora
- return_4h: retorno logarítmico de las últimas 4 horas
- return_12h: retorno logarítmico de las últimas 12 horas  
- return_24h: retorno logarítmico de las últimas 24 horas
- return_7d: retorno logarítmico de los últimos 7 días

VOLATILIDAD (capturan régimen de mercado):
- volatility_1h: std de retornos de 5min en la última hora (12 datos)
- volatility_4h: std de retornos de 5min en las últimas 4h (48 datos)
- volatility_24h: std de retornos de 5min en las últimas 24h (288 datos)
- volatility_ratio: volatility_1h / volatility_24h 
  (>1 = volatilidad creciente, <1 = mercado calmándose)

RANGO Y POSICIÓN:
- distance_to_high_24h: (close - high_24h) / close
  (qué tan lejos estamos del máximo de 24h, siempre <=0)
- distance_to_low_24h: (close - low_24h) / close
  (qué tan lejos estamos del mínimo de 24h, siempre >=0)
- range_position_24h: (close - low_24h) / (high_24h - low_24h)
  (0 = en mínimo, 1 = en máximo, captura mean reversion)

MEDIAS MÓVILES:
- sma_ratio_20: close / SMA(20h) - 1
  (>0 = por encima de la media, momentum alcista)
- sma_ratio_50: close / SMA(50h) - 1
- ema_crossover: EMA(12h) - EMA(26h), normalizado por precio
  (similar a MACD simplificado)

NOTAS:
- Todos los retornos deben ser logarítmicos: log(close_t / close_t-n)
- Normalizar features para que estén en rangos comparables.
- Manejar NaN en las primeras filas (no hay suficiente historia).
- Las features deben ser DETERMINISTAS: mismo input = mismo output.
- NO usar información futura (data leakage). Cada feature solo usa datos
  disponibles ANTES del momento de predicción.
"""
```

### 2.2 Features de Volumen (`src/features/volume_features.py`)

```python
"""
Features basadas en volumen y microestructura.
Input: DataFrame OHLCV con columnas adicionales de Binance 
       (taker_buy_volume, taker_sell_volume, quote_volume, num_trades)

Features a implementar:

VOLUMEN RELATIVO:
- volume_ratio_1h: volumen última hora / media volumen 24h
  (>1 = actividad inusual, puede preceder movimientos grandes)
- volume_ratio_4h: volumen últimas 4h / media volumen 24h
- volume_trend: pendiente de regresión lineal de volumen en últimas 6h
  (volumen creciente vs decreciente)

PRESIÓN COMPRADORA/VENDEDORA:
- buy_sell_ratio: taker_buy_volume / (taker_buy_volume + taker_sell_volume)
  (>0.5 = presión compradora, <0.5 = presión vendedora)
- buy_sell_ratio_ma: media móvil de 4h del buy_sell_ratio
  (suaviza ruido, captura tendencia de flujo)
- buy_sell_divergence: buy_sell_ratio - buy_sell_ratio_ma
  (cambio reciente en la presión)

ACTIVIDAD:
- trades_per_minute: num_trades / intervalo_en_minutos
- trades_ratio: trades_per_minute actual / media 24h
  (actividad inusual en número de operaciones)

FUNDING RATE (de futuros perpetuos):
- funding_rate: tasa de funding actual
  (muy positiva = exceso de largos, suele preceder correcciones;
   muy negativa = exceso de cortos, suele preceder rebotes)
- funding_rate_zscore: (funding_rate - media_30d) / std_30d
  (normalizado para comparar históricamente)

NOTAS:
- El funding rate se actualiza cada 8h en Binance (00:00, 08:00, 16:00 UTC).
  Entre actualizaciones, usar el último valor conocido.
- taker_buy_volume viene directamente del endpoint de klines de Binance.
  taker_sell_volume = volume - taker_buy_volume.
"""
```

### 2.3 Features Temporales (`src/features/temporal_features.py`)

```python
"""
Features basadas en el tiempo y contexto de mercados tradicionales.

HORA DEL DÍA (codificación cíclica):
- hour_sin: sin(2π * hour / 24)
- hour_cos: cos(2π * hour / 24)
  (Codificación cíclica: hora 23 está cerca de hora 0)
  
DÍA DE LA SEMANA (codificación cíclica):
- dow_sin: sin(2π * day_of_week / 7)
- dow_cos: cos(2π * day_of_week / 7)

SESIONES DE MERCADO (variables binarias):
- is_us_market_hours: 1 si estamos entre 14:30-21:00 UTC (NYSE abierto)
- is_europe_market_hours: 1 si estamos entre 08:00-16:30 UTC (LSE abierto)
- is_asia_market_hours: 1 si estamos entre 00:00-06:00 UTC (TSE abierto)
- is_market_open_hour: 1 si es la hora de apertura de NYSE (14:00-15:00 UTC)
  (Momento de alta correlación BTC-SPX, alta volatilidad)
- is_market_close_hour: 1 si es la hora de cierre de NYSE (20:00-21:00 UTC)

WEEKEND:
- is_weekend: 1 si es sábado o domingo
  (Mercados tradicionales cerrados, BTC tiene dinámicas diferentes)

NOTAS:
- Todos los tiempos en UTC.
- La codificación cíclica con sin/cos es ESENCIAL para variables temporales.
  Si usamos one-hot encoding, hora 23 y hora 0 están muy lejos.
  Con sin/cos están adyacentes, que es la realidad.
"""
```

### 2.4 Pipeline de Features (`src/features/pipeline.py`)

```python
"""
Orquesta el cálculo de todas las features.

Implementar clase FeaturePipeline:
- __init__(self, config): configuración de qué features usar
- fit(self, df): calcula estadísticas necesarias (medias, stds para normalización)
- transform(self, df) -> pd.DataFrame: genera todas las features
- fit_transform(self, df) -> pd.DataFrame

El pipeline debe:
1. Recibir DataFrame raw con OHLCV + funding + polymarket
2. Calcular features de cada grupo (price, volume, temporal)
3. Crear la variable TARGET:
   target = 1 si close[t+1h] > close[t], else 0
   CUIDADO: el target usa información FUTURA. Solo se puede calcular
   para datos históricos, nunca para la predicción en tiempo real.
4. Eliminar filas con NaN (primeras filas sin suficiente historia)
5. Opcionalmente normalizar features (StandardScaler o RobustScaler)
6. Devolver DataFrame limpio con [timestamp, features..., target]

NOTAS:
- El pipeline debe ser serializable (pickle/joblib) para usar en producción
  con los mismos parámetros de normalización que en entrenamiento.
- Loggear cuántas filas se pierden por NaN.
- Verificar que no hay data leakage: ninguna feature correlaciona >0.9 con target
  (si lo hace, probablemente hay un bug).
"""
```

---

## FASE 3: Model Layer

### 3.1 Clase base (`src/models/base.py`)

```python
"""
Interfaz abstracta que todos los modelos deben implementar.

class BasePredictor(ABC):
    @abstractmethod
    def fit(self, X: pd.DataFrame, y: pd.Series) -> None:
        '''Entrena el modelo'''
    
    @abstractmethod
    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        '''Devuelve probabilidad de subida para cada fila.
        Retorna array de shape (n_samples,) con valores entre 0 y 1.'''
    
    @abstractmethod
    def predict_with_uncertainty(self, X: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
        '''Devuelve (probabilidad_media, std_de_incertidumbre).
        Para modelos no bayesianos, std puede ser 0.'''
    
    def save(self, path: str) -> None: ...
    def load(self, path: str) -> None: ...

NOTA: La interfaz está diseñada para que todos los modelos devuelvan
PROBABILIDADES, no predicciones binarias. Esto es fundamental para
la comparación con Polymarket.
"""
```

### 3.2 Modelo 1: Regresión Logística Bayesiana (`src/models/bayesian_logistic.py`)

```python
"""
Modelo baseline usando PyMC.
Es una regresión logística con priors bayesianos sobre los coeficientes.

ARQUITECTURA:
- Prior de coeficientes: Normal(0, 1) para cada feature
  (Esto es como una regularización L2: asumimos que ninguna feature
  tiene un efecto masivo, que es la creencia correcta para mercados)
- Prior del intercepto: Normal(0, 0.5)
  (Centrado en 0 = 50/50, con poca incertidumbre porque 
  históricamente BTC sube ~50-52% de las horas)
- Likelihood: Bernoulli(logit(X @ beta + intercept))

IMPLEMENTACIÓN:
- Usar PyMC con sampler NUTS
- 2000 samples, 1000 tuning, 4 cadenas
- Para predicción: usar la media de la posterior como probabilidad,
  y la std de la posterior como incertidumbre
- Para predicción rápida en producción: se puede usar la media de los
  coeficientes como una logística normal (pierde incertidumbre pero es rápido)

HIPERPARÁMETROS A EXPLORAR DESPUÉS:
- Priors más informativos basados en el análisis exploratorio
- Horseshoe prior para automatic feature selection
- Student-t likelihood en vez de Bernoulli (más robusta a outliers)

EJEMPLO CONCEPTUAL:
```
with pm.Model() as model:
    # Priors
    intercept = pm.Normal("intercept", mu=0, sigma=0.5)
    betas = pm.Normal("betas", mu=0, sigma=1, shape=n_features)
    
    # Linear combination
    mu = intercept + pm.math.dot(X_shared, betas)
    
    # Likelihood
    p = pm.math.sigmoid(mu)
    y_obs = pm.Bernoulli("y_obs", p=p, observed=y_train)
    
    # Sample
    trace = pm.sample(2000, tune=1000, cores=4, target_accept=0.9)
```

predict_proba: media de sigmoid(intercept + X @ betas) sobre todas las muestras
predict_with_uncertainty: (media, std) de lo anterior
"""
```

### 3.3 Modelo 2: HMM + Logística por Régimen (`src/models/hmm_regime.py`)

```python
"""
Modelo de dos etapas:
1. Hidden Markov Model identifica el régimen de mercado actual
2. Una regresión logística diferente para cada régimen

ETAPA 1 - HMM:
- Usar hmmlearn (GaussianHMM)
- Input: [return_1h, volatility_1h] (2 features observables)
- 3 estados ocultos (trending_up, trending_down, sideways)
- Entrenar con EM algorithm (fit)
- En producción: dado el estado observado, calcular P(estado_oculto)
  con forward algorithm (predict_proba)

ETAPA 2 - Logística por régimen:
- 3 modelos de regresión logística (sklearn o bayesiana), uno por régimen
- Cada modelo se entrena solo con datos de su régimen
- Predicción final: sum over regimes of P(up|regime) * P(regime|observations)

VENTAJA: El mercado de BTC se comporta MUY diferente en cada régimen.
En un rally, momentum features funcionan bien.
En un rango, mean-reversion features funcionan mejor.
Este modelo captura eso automáticamente.

NOTAS:
- El HMM necesita bastante datos (>1000 observaciones) para estimar bien.
- Los regímenes no tienen etiquetas a priori. Después de entrenar,
  inspeccionar las medias de cada estado para interpretar:
  * Estado con media de return positiva alta = trending_up
  * Estado con media de return negativa = trending_down
  * Estado con media cercana a 0 y baja volatilidad = sideways
- Entrenar el HMM primero, luego las logísticas. No end-to-end.
"""
```

### 3.4 Modelo 3: LightGBM Calibrado (`src/models/gradient_boost.py`)

```python
"""
Gradient Boosted Trees como benchmark no-bayesiano.
LightGBM es rápido, maneja bien features heterogéneas, y encuentra 
interacciones no lineales que la logística no puede capturar.

CONFIGURACIÓN:
- objective: 'binary'
- metric: 'binary_logloss'
- num_leaves: 31 (default, conservador para evitar overfit)
- max_depth: 6 (limitar profundidad)
- learning_rate: 0.05
- n_estimators: 500 con early stopping (patience=50)
- min_child_samples: 50 (mínimo datos por hoja, conservador)
- subsample: 0.8, colsample_bytree: 0.8 (regularización)
- reg_alpha: 0.1, reg_lambda: 1.0 (regularización L1/L2)

CALIBRACIÓN:
- LightGBM da probabilidades pero no siempre bien calibradas.
- Aplicar calibración POST-HOC:
  * CalibratedClassifierCV con method='isotonic' (o 'sigmoid')
  * Entrenar calibrador en un hold-out set separado del train/test
  * Verificar con reliability diagram (calibration curve)

predict_proba: output del modelo calibrado
predict_with_uncertainty: (proba, 0.0) - no tiene incertidumbre nativa
  Alternativa: usar un ensemble de N modelos LightGBM (bagging) y 
  reportar media y std de las predicciones.

USO: Este modelo sirve como UPPER BOUND. Si LightGBM no encuentra señal
con estas features, probablemente no hay señal explotable y debemos
añadir features o replantear el approach.
"""
```

### 3.5 Ensemble (`src/models/ensemble.py`)

```python
"""
Combina las predicciones de múltiples modelos.

MÉTODO SIMPLE (para empezar):
- Media ponderada de las probabilidades
- Pesos iniciales iguales: [1/3, 1/3, 1/3]
- Actualizar pesos basándose en Brier score reciente de cada modelo
  en una ventana rolling de las últimas 200 predicciones

MÉTODO AVANZADO (para después):
- Bayesian Model Averaging: los pesos son distribuciones, no puntos fijos
- Se actualizan con cada nueva observación
- Modelos que aciertan más ganan peso automáticamente

predict_proba: weighted_mean(model_probas, weights)
predict_with_uncertainty: combinar incertidumbre de modelos individuales
  + incertidumbre por desacuerdo entre modelos (variance of predictions)

NOTA: Si los modelos siempre predicen lo mismo, el ensemble no aporta.
El valor del ensemble está en que cada modelo captura diferentes patrones
y el ensemble es más robusto que cualquier modelo individual.
"""
```

---

## FASE 4: Evaluación

### 4.1 Métricas (`src/evaluation/metrics.py`)

```python
"""
Métricas específicas para nuestro caso de uso.
NO optimizamos accuracy. Optimizamos calibración y edge.

MÉTRICAS A IMPLEMENTAR:

1. Brier Score: mean((predicted_proba - actual_outcome)^2)
   - Rango [0, 1], menor es mejor
   - Brier score de un modelo que siempre dice 0.5 = 0.25
   - Si nuestro Brier score es > 0.25, somos peores que tirar una moneda

2. Calibration Curve (reliability diagram):
   - Binear predicciones en grupos (0.0-0.1, 0.1-0.2, ..., 0.9-1.0)
   - Para cada bin, calcular la frecuencia real de subidas
   - Un modelo calibrado: cuando dice 0.7, sube el 70% de las veces
   - Visualizar con matplotlib

3. Log Loss: -mean(y*log(p) + (1-y)*log(1-p))
   - Penaliza predicciones confiantes y equivocadas

4. Expected Value vs Polymarket:
   - Para cada predicción donde hubo edge:
     EV = model_proba * payout_if_correct - (1 - model_proba) * cost
   - Calcular EV acumulado en todo el backtest
   - ESTA ES LA MÉTRICA MÁS IMPORTANTE: ¿ganamos dinero?

5. Sharpe Ratio de las apuestas:
   - Retorno medio / std de retornos
   - Ajustado para la frecuencia de apuestas

6. Hit Rate by Confidence:
   - Accuracy segmentada por nivel de confianza del modelo
   - Esperamos: mayor confianza → mayor accuracy
   - Si no se cumple, el modelo no está bien calibrado
"""
```

### 4.2 Walk-Forward Validation (`src/evaluation/walk_forward.py`)

```python
"""
ESTO ES CRÍTICO. NO NEGOCIABLE.
Nada de train/test split aleatorio. Nada de cross-validation estándar.

ESQUEMA WALK-FORWARD:

1. Definir ventanas:
   - train_window: 8 semanas (1344 horas)
   - test_window: 1 semana (168 horas)
   - step: 1 semana (avanzar 168 horas entre iteraciones)

2. Proceso:
   Iteración 1: train semanas 1-8,  test semana 9
   Iteración 2: train semanas 2-9,  test semana 10
   Iteración 3: train semanas 3-10, test semana 11
   ...
   
3. En cada iteración:
   a. Entrenar modelo en train_window
   b. Generar predicciones para test_window
   c. Calcular métricas en test_window
   d. Guardar predicciones y métricas

4. Al final:
   - Concatenar todas las predicciones de test
   - Calcular métricas agregadas
   - Verificar que métricas son estables entre iteraciones
     (si la iteración 3 es genial pero la 7 es terrible, hay un problema)

IMPLEMENTAR:
class WalkForwardValidator:
    def __init__(self, model, train_window, test_window, step)
    def run(self, X, y, timestamps) -> WalkForwardResults
    
WalkForwardResults:
    - predictions: DataFrame con [timestamp, predicted_proba, actual, fold_number]
    - fold_metrics: lista de métricas por fold
    - aggregate_metrics: métricas sobre todas las predicciones concatenadas

NOTAS:
- El feature pipeline se debe RE-FIT en cada fold (para evitar data leakage 
  en la normalización). Esto significa que fit_transform se llama en train, 
  y solo transform en test, usando los parámetros del train.
- Si un modelo tarda mucho en entrenar (PyMC), considerar re-entrenar solo
  cada N folds, no en cada uno.
"""
```

### 4.3 Análisis de Edge vs Polymarket (`src/evaluation/polymarket_edge.py`)

```python
"""
ANTES de construir ningún modelo, analizar si hay edge posible.

ANÁLISIS 1: Calibración de Polymarket
- Descargar histórico de precios de contratos horarios de Polymarket
- Para cada bin de precio (0.4-0.45, 0.45-0.5, ..., 0.55-0.6):
  calcular qué % de las veces BTC realmente subió
- Si cuando Polymarket dice 0.55, sube el 55% de las veces: 
  el mercado está bien calibrado y es MUY difícil tener edge
- Si hay sesgos sistemáticos: ahí es donde construimos el modelo

ANÁLISIS 2: Edge por hora del día
- ¿Polymarket está peor calibrado en ciertas horas?
  (ej: horario asiático con menos liquidez)
- ¿Hay horas donde el spread es mayor? (mayor coste, necesitamos más edge)

ANÁLISIS 3: Edge por régimen de volatilidad
- ¿Polymarket reacciona lento en momentos de alta volatilidad?
- ¿Sobrestima probabilidades de continuación en tendencias?

ESTE ANÁLISIS DEBE HACERSE PRIMERO. Si Polymarket está perfectamente
calibrado, el proyecto entero no tiene sentido económico y es mejor
saberlo antes de invertir semanas en modelos.
"""
```

---

## FASE 5: Decision Layer

### 5.1 Criterio de Kelly (`src/decision/kelly.py`)

```python
"""
El criterio de Kelly determina qué fracción del bankroll apostar.

FÓRMULA para apuestas binarias con payout fijo:
  kelly_fraction = (p * b - q) / b
  donde:
    p = nuestra probabilidad estimada de ganar
    q = 1 - p = probabilidad de perder
    b = ratio de payout (cuánto ganamos por cada 1 que apostamos)
    
  En Polymarket, si el precio YES es 0.55:
    Coste de comprar YES = 0.55
    Payout si gana = 1.00
    b = (1.00 - 0.55) / 0.55 = 0.818
    
KELLY FRACCIONARIO:
  NO usar Kelly completo. Usar fraction * kelly_fraction.
  Empezar con fraction = 0.25 (cuarto de Kelly).
  
  Razón: Kelly asume que tu estimación de p es perfecta.
  No lo es. Kelly fraccionario sacrifica retorno esperado a cambio
  de reducir dramáticamente la varianza y el riesgo de ruina.

IMPLEMENTAR:
def kelly_fraction(model_proba, market_price, kelly_multiplier=0.25):
    '''
    Args:
        model_proba: nuestra P(sube) estimada
        market_price: precio YES en Polymarket (P implícita del mercado)
        kelly_multiplier: fracción de Kelly a usar (default 0.25)
    Returns:
        fraction: fracción del bankroll a apostar (0 si no hay edge)
        side: 'YES' o 'NO' (a qué lado apostar)
    '''

NOTAS:
- Si model_proba > market_price: apostar YES
- Si model_proba < (1 - market_price): apostar NO (equivalente)
- Si el kelly_fraction es negativo: NO APOSTAR (no hay edge)
- Poner un cap máximo de 5% del bankroll por apuesta incluso si Kelly
  dice más. Protección contra errores del modelo.
"""
```

### 5.2 Estrategia de Decisión (`src/decision/strategy.py`)

```python
"""
Lógica completa de decisión.

REGLAS:
1. Calcular model_proba y model_uncertainty
2. Calcular edge = |model_proba - market_price|
3. SOLO apostar si:
   a. edge > MIN_EDGE (default: 0.05, es decir 5 puntos porcentuales)
   b. model_uncertainty < MAX_UNCERTAINTY (default: 0.15)
   c. kelly_fraction > 0
   d. No hemos excedido MAX_BETS_PER_DAY (default: 10)
   e. No hemos excedido MAX_DAILY_LOSS (default: 10% del bankroll)

4. Si todas las condiciones se cumplen:
   - Calcular bet_size con kelly fraccionario
   - Registrar la apuesta en un log
   - Ejecutar (en paper trading: solo registrar)

PAPER TRADING:
- Implementar un PaperTrader que simula apuestas sin dinero real
- Registra: timestamp, side, model_proba, market_price, bet_size, outcome, pnl
- Corre durante al menos 2-4 semanas antes de considerar dinero real
- Genera reports diarios/semanales con métricas

class TradingStrategy:
    def __init__(self, min_edge, max_uncertainty, kelly_mult, max_bets_day, max_daily_loss)
    def evaluate(self, model_proba, model_uncertainty, market_price, current_bankroll) -> Decision
    
Decision:
    should_bet: bool
    side: 'YES' | 'NO' | None
    bet_size: float
    edge: float
    reasoning: str (para logging/debugging)
"""
```

---

## FASE 6: Orquestador

### 6.1 Pipeline Principal (`src/orchestrator.py`)

```python
"""
Conecta todas las capas y ejecuta el flujo completo.

MODO BACKTEST:
1. Cargar datos históricos
2. Calcular features
3. Ejecutar walk-forward validation con cada modelo
4. Comparar modelos
5. Generar reporte

MODO PAPER TRADING (tiempo real):
1. Cada 5 minutos: recoger datos nuevos de Binance
2. Cada hora (antes de que cierre el contrato de Polymarket):
   a. Calcular features con datos actualizados
   b. Generar predicción con el modelo
   c. Obtener precio actual de Polymarket
   d. Evaluar si hay edge y dimensionar apuesta
   e. Registrar decisión
3. Cuando cierra el contrato: registrar resultado real, actualizar métricas

Implementar:
class Orchestrator:
    def __init__(self, config)
    def run_backtest(self, start_date, end_date) -> BacktestResults
    def run_live(self) -> None  # loop infinito para paper/live trading
    
NOTAS:
- Usar logging extensivo. Cada decisión debe ser trazable.
- Implementar health checks: si la data pipeline falla, no apostar.
- Guardar estado para poder retomar si se cae el proceso.
"""
```

---

## Priorización de implementación

### Sprint 1 (Semana 1-2): Datos y Features
1. `config/settings.py`
2. `src/data/schemas.py`
3. `src/data/collectors/binance.py` + tests
4. `src/data/storage.py`
5. `scripts/backfill_history.py` — descargar 90 días de datos
6. `src/features/price_features.py` + tests
7. `src/features/volume_features.py` + tests
8. `src/features/temporal_features.py` + tests
9. `src/features/pipeline.py` + tests
10. `notebooks/01_eda_polymarket.ipynb` — ANÁLISIS DE EDGE PRIMERO

### Sprint 2 (Semana 2-3): Modelos y Evaluación
1. `src/models/base.py`
2. `src/models/bayesian_logistic.py` + tests
3. `src/models/gradient_boost.py` + tests
4. `src/evaluation/metrics.py` + tests
5. `src/evaluation/walk_forward.py` + tests
6. `src/evaluation/polymarket_edge.py`
7. `notebooks/02_feature_analysis.ipynb`
8. `notebooks/03_model_comparison.ipynb`

### Sprint 3 (Semana 3-4): Decision Layer y Paper Trading
1. `src/decision/kelly.py` + tests
2. `src/decision/strategy.py` + tests
3. `src/models/hmm_regime.py` + tests
4. `src/models/ensemble.py` + tests
5. `src/orchestrator.py`
6. `scripts/paper_trade.py`

---

## Criterios de calidad

- **Tests**: Cada módulo debe tener tests unitarios. Mínimo 80% coverage.
- **Type hints**: Todo el código debe tener type hints completos.
- **Docstrings**: Cada función/clase con docstring explicando qué hace, inputs, outputs.
- **Logging**: Usar `structlog` o `logging` estándar. Nivel INFO para operaciones normales, DEBUG para detalles.
- **Error handling**: Errores de red con retry (tenacity). Validación de datos en schemas.
- **Reproducibilidad**: Fijar seeds donde haya aleatoriedad. Guardar configuración con cada experimento.
- **No data leakage**: Verificar explícitamente que ninguna feature usa información futura.

---

## Dependencias principales

```toml
[project]
name = "polymarket-btc-predictor"
requires-python = ">=3.11"
dependencies = [
    "pandas>=2.0",
    "numpy>=1.24",
    "pymc>=5.0",           # Modelo bayesiano
    "arviz>=0.15",         # Diagnósticos bayesianos
    "lightgbm>=4.0",       # Gradient boosting
    "hmmlearn>=0.3",       # Hidden Markov Models
    "scikit-learn>=1.3",   # Calibración, métricas, preprocesamiento
    "httpx>=0.25",         # HTTP client async
    "pydantic>=2.0",       # Schemas y settings
    "pydantic-settings>=2.0",
    "pyarrow>=14.0",       # Parquet files
    "structlog>=23.0",     # Logging estructurado
    "tenacity>=8.0",       # Retry logic
    "matplotlib>=3.7",     # Visualización
    "seaborn>=0.12",       # Visualización
    "jupyter>=1.0",        # Notebooks
    "pytest>=7.0",         # Testing
    "pytest-cov>=4.0",     # Coverage
]
```