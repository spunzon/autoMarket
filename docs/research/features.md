# Feature Registry

Catálogo de todas las features probadas. Antes de implementar una feature nueva, verificar que no esté aquí.

**Veredictos:** ✅ Útil | ❌ Descartada | 🧪 En prueba | ⏳ Pendiente

---

## Features evaluadas

| Feature | Categoría | EXP | Importancia | Veredicto | Notas |
|---------|-----------|-----|-------------|-----------|-------|
| buy_sell_divergence | Volumen | 001 | Alta (relativa) | ❌ | Más usada por el modelo pero sin edge real |
| trades_per_minute | Volumen | 001 | Alta (relativa) | ❌ | |
| volume_ratio_4h | Volumen | 001 | Media-alta | ❌ | |
| distance_to_low_24h | Precio | 001 | Media-alta | ❌ | |
| volatility_1h | Volatilidad | 001 | Media | ❌ | |
| return_1h | Returns | 001 | Media | ❌ | |
| return_12h | Returns | 001 | Media | ❌ | |
| volume_ratio_1h | Volumen | 001 | Media | ❌ | |
| return_4h | Returns | 001 | Media | ❌ | |
| buy_sell_ratio | Volumen | 001 | Media | ❌ | |
| distance_to_high_24h | Precio | 001 | Media | ❌ | |
| buy_sell_ratio_ma | Volumen | 001 | Media | ❌ | |
| trades_ratio | Volumen | 001 | Media | ❌ | |
| volume_trend | Volumen | 001 | Media | ❌ | |
| sma_ratio_50 | Técnico | 001 | Media-baja | ❌ | |
| volatility_ratio | Volatilidad | 001 | Media-baja | ❌ | |
| volatility_24h | Volatilidad | 001 | Media-baja | ❌ | |
| volatility_4h | Volatilidad | 001 | Media-baja | ❌ | |
| sma_ratio_20 | Técnico | 001 | Media-baja | ❌ | |
| return_24h | Returns | 001 | Baja | ❌ | |
| ema_crossover | Técnico | 001 | Baja | ❌ | |
| range_position_24h | Precio | 001 | Baja | ❌ | |
| hour_sin / hour_cos | Temporal | 001 | Baja | ❌ | |
| dow_sin / dow_cos | Temporal | 001 | Muy baja | ❌ | |
| is_asia/europe/us_market_hours | Temporal | 001 | ~0 | ❌ | |
| is_market_open/close_hour | Temporal | 001 | ~0 | ❌ | |
| is_weekend | Temporal | 001 | ~0 | ❌ | |
| funding_rate | Derivados | 002 | #0 (sin uso) | ❌ | Backfilled (270 rates). Sin señal para 1h |
| funding_rate_zscore | Derivados | 002 | #29 (leve) | ❌ | Apenas usada |
| funding_rate_ma | Derivados | 002 | #0 | ❌ | Nueva en EXP-002. Sin señal |
| funding_rate_change | Derivados | 002 | #0 | ❌ | Nueva en EXP-002. Sin señal |
| funding_extreme | Derivados | 002 | #0 | ❌ | Nueva en EXP-002. Sin señal |
| funding_cumulative_3d | Derivados | 002 | #0 | ❌ | Nueva en EXP-002. Sin señal |
| regime_transition_prob | Estructura | 002 | **#5** | 🧪 | HMM 3 estados. Prometedora, necesita más datos |
| regime_max_prob | Estructura | 002 | #14 | 🧪 | Confianza de asignación de estado |
| regime_low_vol_prob | Estructura | 002 | #17 | 🧪 | P(régimen calmo) |
| regime_high_vol_prob | Estructura | 002 | #23 | 🧪 | P(régimen volátil) |
| pm_* (Polymarket) | Sentimiento | — | N/A | ⏳ | Null en backfill (no se recogía) |
| return_7d | Returns | — | N/A | ⏳ | Null (datos insuficientes al inicio del backfill) |

## Features pendientes de evaluar

| Feature candidata | Categoría | Hipótesis | Estado |
|-------------------|-----------|-----------|--------|
| Order flow imbalance | Microestructura | H-003 | ⏳ |
| Open interest changes | Derivados | H-004 | ⏳ |
| Google Trends sentiment | Sentimiento | H-007 | ⏳ |
| Ensemble models (LSTM+GRU) | Modelo | H-008 | ⏳ |
| Shorter train window (240h) | Parámetro | H-009 | ⏳ |
| Cross-asset (ETH, S&P, DXY, oro) | Macro/Cross-asset | H-010 | ⏳ |
