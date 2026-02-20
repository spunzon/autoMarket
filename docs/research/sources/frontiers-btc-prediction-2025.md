# Source: Predicting Bitcoin's Price Using AI

- **URL:** https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2025.1519805/full
- **Journal:** Frontiers in Artificial Intelligence (2025)
- **Reviewed:** 2026-02-20

## Summary

Compares three BTC trading strategies over 2018-2024:
- **AI (ChatGPT-o1 designed):** Ensemble FNN+LSTM+GRU + Google Trends sentiment + RSI/MACD → **1640% return**
- **ML only:** Random Forest + RSI/MACD → **304% return**
- **Buy & Hold:** **223% return**

## Key Takeaways

1. **Sentiment data matters:** Google Trends como proxy de sentimiento aporta señal significativa
2. **Ensemble > individual:** Weighted ensemble (FNN 0.4 + LSTM 0.3 + GRU 0.3) supera modelos individuales
3. **Rolling window corta (10 días):** Mejor adaptación a cambios de régimen
4. **Indicadores técnicos solos no bastan:** ML puro (RF + técnicos) funciona pero muy por debajo del ensemble con sentiment

## Limitaciones / Crítica

- **Timeframe diario**, no horario — conclusiones no directamente transferibles
- **Sin out-of-sample real** — backtest sobre periodo que incluye bull run 2020-21
- **Transaction costs simplificados** — 1% flat, sin slippage ni latencia
- **ChatGPT como diseñador** — el "AI strategy" es un LLM eligiendo pesos, no un modelo entrenado e2e. Reproducibilidad cuestionable.
- **No modelan drawdown temporal** — Sharpe ratio reportado pero sin análisis de peor racha

## Hipótesis derivadas

- H-007: Google Trends como feature
- H-008: Ensemble de modelos heterogéneos
- H-009: Ventanas de entrenamiento más cortas
