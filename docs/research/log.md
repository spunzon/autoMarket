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
