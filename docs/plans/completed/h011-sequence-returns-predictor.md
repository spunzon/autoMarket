# H-011: Autocorrelación de Retornos Horarios como Predictor

**Hipótesis:** Los retornos porcentuales de las últimas N horas contienen señal suficiente para predecir la dirección de la hora siguiente.

**Input:** `[r_{t-n}, ..., r_{t-2}, r_{t-1}]` — secuencia de retornos horarios  
**Output:** `P(r_t > 0)` — probabilidad de subida en la próxima hora  
**Sin features externas.** Solo el histórico de retornos propios de BTC.

---

## Contexto

- **Experimentos previos (EXP-001 a EXP-003):** features técnicas + cross-asset + sentiment → 48-49% accuracy (coin flip)
- **Por qué puede funcionar:** LightGBM tabular no preserva el orden de la secuencia. Un modelo secuencial (LSTM) sí puede capturar patrones como "3 horas bajando seguidas tienden a rebotar"
- **Si falla:** confirmaría que los retornos horarios de BTC son ruido blanco → hipótesis refutada limpiamente

---

## Datos disponibles

- Tabla `raw_klines` en PostgreSQL (TimescaleDB): BTCUSDT 1h, ~2,000 velas (180 días)
- Columnas relevantes: `timestamp`, `close`
- Retorno: `(close_t - close_{t-1}) / close_{t-1}`

---

## Fase 1 — Preparar el dataset

### Script: `apps/ml/scripts/build_sequence_dataset.py`

**Lógica:**
```
Para cada hora t (desde t=N hasta t=T):
    X[t] = [r_{t-N}, r_{t-N+1}, ..., r_{t-1}]   # N retornos anteriores
    y[t] = 1 si close_t > close_{t-1} else 0       # target: subió o bajó
```

**Parámetros configurables:**
- `--window` (N): tamaño de ventana. Probar: 6, 12, 24, 48, 72
- `--symbol`: BTCUSDT (default)
- `--interval`: 1h (default)
- `--output`: ruta del archivo `.npz` de salida (guardar X, y, timestamps)

**Output esperado:**
```
Window=24: 1976 samples × 24 features
Target distribution: 51.2% up / 48.8% down
Saved to: data/sequence_dataset_w24.npz
```

**Validaciones a incluir:**
- No NaN ni Inf en retornos
- Target balanceado (verificar que no hay desplazamiento temporal / look-ahead bias)
- Imprimir estadísticas básicas: media, std, min, max de retornos

---

## Fase 2 — Modelos

### Script: `apps/ml/scripts/train_sequence_models.py`

Entrena 3 modelos sobre el mismo dataset. Cada modelo recibe X como vector flat `(N,)` salvo LSTM que recibe `(N, 1)`.

---

### Modelo A — Logistic Regression (baseline lineal)

```python
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
```

- Input: vector flat de N retornos, normalizado con StandardScaler
- Por qué: detecta si hay autocorrelación **lineal** en los retornos
- Si supera 52%: hay señal lineal explotable

---

### Modelo B — LightGBM tabular

```python
from lightgbm import LGBMClassifier
```

- Input: vector flat de N retornos (sin normalizar, LightGBM no lo necesita)
- Feature names: `["r_t-N", "r_t-N+1", ..., "r_t-1"]`
- Parámetros: `n_estimators=200, learning_rate=0.05, num_leaves=31, min_child_samples=20`
- Por qué: captura no-linealidades pero sin preservar orden temporal. Comparar con EXP-001.

---

### Modelo C — LSTM (modelo principal)

```python
import torch
import torch.nn as nn
```

Arquitectura:
```python
class LSTMPredictor(nn.Module):
    def __init__(self, input_size=1, hidden_size=32, num_layers=2, dropout=0.2):
        # LSTM(input_size, hidden_size, num_layers, dropout, batch_first=True)
        # Linear(hidden_size, 1)
        # Sigmoid()
```

- Input shape: `(batch, N, 1)` — secuencia de N retornos, 1 feature cada uno
- Output: probabilidad [0, 1]
- Loss: BCELoss
- Optimizer: Adam(lr=0.001)
- Epochs: 50 (con early stopping si val_loss no mejora en 5 epochs)
- Batch size: 32

**Normalización:** StandardScaler sobre los retornos del set de entrenamiento (ajustar solo en train, aplicar en test).

**Dependencias necesarias:**
```
torch>=2.0  # verificar si está instalado en el container ml-api
```
Si torch no está disponible, usar como alternativa `keras`/`tensorflow` o simplemente reportar que LSTM queda pendiente y avanzar con LogReg + LightGBM.

---

## Fase 3 — Evaluación con Walk-Forward

**Mismo esquema que experimentos anteriores:**
- `train_window`: 720 muestras (~30 días)
- `test_window`: 168 muestras (~1 semana)  
- `step`: 168 (ventanas de test no solapadas)
- `min_train_size`: 336

**Para cada fold y cada modelo:**
- Accuracy, ROC-AUC, Brier Score

**Output esperado (tabla resumen):**
```
=== Window N=24 ===
         LogReg   LightGBM   LSTM
Accuracy  51.2%    50.8%     53.1%
ROC-AUC   0.512    0.508     0.531
Brier     0.289    0.291     0.284
```

**Repetir para N = 6, 12, 24, 48, 72.**

---

## Fase 4 — Interpretación de resultados

### Criterios de decisión

| Resultado | Conclusión |
|-----------|-----------|
| Ningún modelo > 51% en ningún N | H-011 refutada. Retornos BTC 1h ≈ ruido blanco |
| LogReg > 52% | Autocorrelación lineal confirmada |
| Solo LightGBM > 52% | Patrón no-lineal tabular (orden no importa) |
| Solo LSTM > 52% | Patrón secuencial confirmado. El orden temporal aporta señal |
| Mejor N es pequeño (6-12h) | Momentum a corto plazo |
| Mejor N es grande (48-72h) | Reversión a medio plazo |

### Si LSTM > 52%: siguiente paso
Probar arquitecturas más potentes: Bi-LSTM, Temporal Fusion Transformer. Añadir retornos de múltiples timeframes como canales (1h + 5m).

### Si nada funciona
Considerar que el edge no está en autocorrelación de retornos, y pivotar a datos de microestructura (order book imbalance, liquidaciones real-time).

---

## Fase 5 — Documentar en sistema de research

Actualizar **obligatoriamente**:

1. **`docs/research/log.md`** — entrada EXP-004 (o el número que corresponda) con:
   - Setup completo (window size, arquitectura, nº samples)
   - Tabla de resultados por modelo y por N
   - Feature importance de LightGBM (¿qué horas pasadas importan más, t-1, t-2...?)
   - Conclusión clara

2. **`docs/research/hypotheses.md`** — actualizar H-011 con status (✅/❌/⏳) y enlace al EXP

3. **`docs/research/features.md`** — añadir `sequence_returns_Nh` con veredicto

4. **`docs/CHANGELOG.md`** — entrada con fecha y resumen

---

## Estructura de archivos a crear

```
apps/ml/scripts/
├── build_sequence_dataset.py     # Fase 1
└── train_sequence_models.py      # Fases 2 + 3

data/                             # (crear si no existe, en .gitignore)
├── sequence_dataset_w6.npz
├── sequence_dataset_w12.npz
├── sequence_dataset_w24.npz
├── sequence_dataset_w48.npz
└── sequence_dataset_w72.npz
```

---

## Cómo ejecutar (dentro del container ml-api)

```bash
# Fase 1: construir datasets para todas las ventanas
for W in 6 12 24 48 72; do
    python scripts/build_sequence_dataset.py --window $W --output data/sequence_dataset_w${W}.npz
done

# Fase 2+3: entrenar y evaluar todos los modelos
python scripts/train_sequence_models.py --data-dir data/

# Verificar PyTorch disponible
python -c "import torch; print(torch.__version__)"
```

---

## Notas importantes para Claude Code

- **No leer `scenarios/`** (holdout sets, off-limits)
- **Seguir Research Protocol** de CLAUDE.md antes de cualquier cambio
- **Commit y push** tras cada fase completada
- **Actualizar CHANGELOG.md** con cada avance
- Los datos ya están en PostgreSQL — usar `src.data.db.session.SessionLocal` y SQLAlchemy para acceder
- El helper `src.data.db.queries.get_klines()` ya existe y devuelve `RawKline` ordenados por timestamp ASC
- No modificar código existente de `src/` salvo que sea estrictamente necesario — los scripts van en `scripts/`

---

## Progress Log

### 2026-02-22 — Ejecución completa

**Fase 1 — Dataset:** ✅ Completada
- Script `build_sequence_dataset.py` creado y ejecutado para N=6,12,24,48,72
- Solo 506 klines disponibles (~21 días, no 180 días esperados)
- Muestras: N=6→499, N=12→493, N=24→481, N=48→457, N=72→433
- Target imbalanceado: 45.3% up / 54.7% down

**Fase 2 — Modelos:** ✅ LogReg + LightGBM completados. ⏭️ LSTM omitido (PyTorch no disponible)
- Walk-forward adaptado: train_window ~160, test_window ~60, 5 folds

**Fase 3 — Evaluación:** ✅ Completada
- Mejor accuracy: 52.7% (LightGBM N=24) — PERO por debajo de majority baseline (54.7%)
- Mejor AUC: 0.526 (LogReg N=24) — no significativamente distinto de 0.5 (SE ≈ 0.029)
- Alta varianza por fold (43% a 65%) confirma ruido

**Fase 4 — Interpretación:** ✅ H-011 REFUTADA
- Ningún modelo supera el baseline majority-class
- Retornos horarios BTC ≈ ruido blanco en los 21 días testeados
- Sin autocorrelación lineal ni no-lineal explotable

**Fase 5 — Documentación:** ✅ Completada
- EXP-004 registrado en `docs/research/log.md`
- H-011 actualizada en `docs/research/hypotheses.md` → ❌
- Features registradas en `docs/research/features.md`
- CHANGELOG actualizado
- Plan movido a `docs/plans/completed/`
