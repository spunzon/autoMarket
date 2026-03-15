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
| regime_transition_prob | Estructura | 002/003/005 | **#1 (6.7%)** | 🧪 | HMM 3 estados. #5 en EXP-002, **#1 en EXP-005** (18 features). Señal contribuyente. |
| regime_max_prob | Estructura | 002/003 | pequeña | 🧪 | |
| regime_low_vol_prob | Estructura | 002/003 | pequeña | 🧪 | |
| regime_high_vol_prob | Estructura | 002/003 | pequeña | 🧪 | |
| oi_current | Derivados | 003 | 0 | ❌ | H-004. Sin señal para 1h. |
| oi_change_1h / oi_change_4h / oi_change_24h | Derivados | 003 | 0 | ❌ | H-004. Sin señal. |
| gt_interest / gt_interest_ma7 / gt_interest_zscore | Sentimiento | 003 | 0 | ❌ | H-007. Trends diarios no predicen movimiento horario. |
| eth_return_1h / eth_return_4h / eth_return_24h | Cross-asset | 003 | pequeña | ❌ | H-010. Marginal, no mejora el modelo. |
| eth_volatility_1h / eth_btc_return_diff_1h | Cross-asset | 003 | pequeña | ❌ | H-010. Marginal. |
| sp500_return_1h / sp500_return_24h / sp500_volatility_24h | Macro | 003 | pequeña | ❌ | H-010. Marginal. |
| gold_return_1h / gold_return_24h / gold_volatility_24h | Macro | 003 | pequeña | ❌ | H-010. Marginal. |
| dxy_return_1h / dxy_return_24h / dxy_volatility_24h | Macro | 003 | pequeña | ❌ | H-010. Marginal. |
| pm_* (Polymarket) | Sentimiento | 003 | 0 | ⏳ | Solo datos recientes. Re-evaluar en 30+ días de datos reales. |
| return_7d | Returns | — | N/A | ❌ | Null (datos insuficientes al inicio del backfill). Descartada. |
| sequence_returns_6h | Secuencia | 004 | N/A (flat) | ❌ | H-011. 50.6% LogReg / 48.4% LightGBM. Peor que majority baseline |
| sequence_returns_12h | Secuencia | 004 | N/A (flat) | ❌ | H-011. 48.9% / 51.5%. Sin señal |
| sequence_returns_24h | Secuencia | 004 | Uniforme | ❌ | H-011. Mejor ventana: 52.7% LightGBM pero < 54.7% majority baseline |
| sequence_returns_48h | Secuencia | 004 | Uniforme | ❌ | H-011. 50.5% / 50.9%. Sin señal |
| sequence_returns_72h | Secuencia | 004 | Uniforme | ❌ | H-011. 50.7% / 49.3%. Sin señal |
| r_lag_1..r_lag_6 (como features) | Lagged returns | 005 | 5.3-6.6% | 🧪 | H-009/H-011. Integrados como features en set seleccionado. Contribuyen señal complementaria. |
| selected_18_features | Meta/combinación | 005/006 | — | 🧪 | H-009. 12 pipeline + 6 lags. 50.9% LogReg (720h), **52.7% LightGBM (240h)**. Mejor que 68-feature baseline. |
| ofi_5m | Microestructura | 007 | 4.5% (combined) | ❌ | H-003. taker_buy/total últimos 5min. Activa pero sin edge. |
| ofi_15m | Microestructura | 007 | 3.9% (combined) | ❌ | H-003. Promedio 15min. Sin señal adicional. |
| ofi_30m | Microestructura | 007 | 4.4% (combined) | ❌ | H-003. Promedio 30min. Sin señal adicional. |
| ofi_60m | Microestructura | 007 | 0.0% (combined) | ❌ | H-003. Hora completa = buy_sell_ratio existente. Redundante. |
| ofi_momentum | Microestructura | 007 | 4.2% (combined) | ❌ | H-003. ofi_15m - ofi_60m. Sin señal adicional. |
| ofi_extreme | Microestructura | 007 | 0.1% (combined) | ❌ | H-003. Binaria (ofi_5m >0.7 o <0.3). Casi sin uso. |
| volume_spike | Microestructura | 007 | 4.5% (combined) | ❌ | H-003. Vol última vela / media 12 velas. Sin señal adicional. |
| regime3_bull_prob | Estructura/HMM | 009 | 2.8% | ❌ | H-012. P(estado alcista) HMM 3 estados trend. Sin señal predictiva. |
| regime3_bear_prob | Estructura/HMM | 009 | 3.0% | ❌ | H-012. P(estado bajista). Sin señal. |
| regime3_side_prob | Estructura/HMM | 009 | 3.4% | ❌ | H-012. P(estado lateral). Sin señal. |
| regime3_current | Estructura/HMM | 009 | 0.1% | ❌ | H-012. Estado más probable (0/1/2). Casi sin uso por LightGBM. |
| regime3_transition_bull_bear | Estructura/HMM | 009 | 3.1% | ❌ | H-012. P(transición alcista→bajista). Sin señal. |
| regime3_transition_bear_bull | Estructura/HMM | 009 | 3.0% | ❌ | H-012. P(transición bajista→alcista). Sin señal. |
| regime3_persistence | Estructura/HMM | 009 | 3.5% | ❌ | H-012. P(mantenerse en estado actual). Más usada de las 8, sin edge. |
| regime3_confidence | Estructura/HMM | 009 | 2.6% | ❌ | H-012. 1-entropía normalizada. Sin señal. |
| hurst_168h | Estructura/Hurst | 010 | 4.4% (combined) | ❌ | H-013. Hurst R/S 7d. Varía (mean=0.56, std=0.12) pero sin poder predictivo. |
| hurst_336h | Estructura/Hurst | 010 | 5.3% (combined, #1) | ❌ | H-013. Hurst R/S 14d. Más usada de las 6 pero sin edge. |
| hurst_720h | Estructura/Hurst | 010 | 4.4% (combined) | ❌ | H-013. Hurst R/S 30d. Sin señal. |
| hurst_trend | Estructura/Hurst | 010 | 4.4% (combined) | ❌ | H-013. hurst_168h - hurst_720h. Sin señal. |
| hurst_regime | Estructura/Hurst | 010 | 0.0% (combined) | ❌ | H-013. Categórica (0/1/2). Sin uso por LightGBM. |
| hurst_momentum_signal | Estructura/Hurst | 010 | 0.6% (combined) | ❌ | H-013. sign(ret) condicionado por régimen. Casi sin uso. |

| mtf_15m_seq_N4 (28 features) | Secuencia 15m | 011 | Uniforme (~1.8% cada) | ❌ | H-015. 4 velas 15m × 7 features flat. Config A: AUC 0.499, Config B: AUC 0.500. Sin señal. |
| mtf_15m_seq_N8 (56 features) | Secuencia 15m | 011 | Uniforme (~0.9% cada) | ❌ | H-015. 8 velas × 7 features. Config A: AUC 0.499, Config B: AUC 0.506. Sin señal. |
| mtf_15m_seq_N16 (112 features) | Secuencia 15m | 011 | Uniforme (~0.5% cada) | ❌ | H-015. Mejor ventana. Config A: AUC 0.506, Config B: AUC 0.510. Aún bajo baseline 0.513. |
| mtf_15m_seq_N32 (224 features) | Secuencia 15m | 011 | Uniforme (~0.2% cada) | ❌ | H-015. 32 velas × 7 features. AUC 0.500. Ratio features/muestras > 1.0. |

| ret_15m_lag1 | Micro 15m | 012 | 5.1% (Config B) | ⏳ | H-016. Retorno vela 15m previa completada. AUC 0.521 (solo lags, LogReg). |
| ret_15m_lag2 | Micro 15m | 012 | 5.0% (Config B) | ⏳ | H-016. Retorno 2ª vela previa. |
| ret_15m_lag3 | Micro 15m | 012 | 5.4% (Config B, #1) | ⏳ | H-016. Retorno 3ª vela previa. |
| ret_15m_lag4 | Micro 15m | 012 | 4.8% (Config B) | ⏳ | H-016. Retorno 4ª vela previa. |
| vol_15m_ratio | Micro 15m | 012 | 4.7% (Config B) | ⏳ | H-016. Vol vela previa / media 8 velas. |
| taker_ratio_15m | Micro 15m | 012 | 4.9% (Config B) | ⏳ | H-016. taker_buy/vol de vela previa. |
| intra_hour_position | Micro 15m | 012 | 0.7% (Config B) | ❌ | H-016. Posición dentro de hora (0/0.25/0.5/0.75). Casi sin uso. |
| intra_hour_ret | Micro 15m | 012 | 4.6% (Config B) | ⏳ | H-016. Retorno acumulado desde inicio de hora (usando close[t-1]). |

| rolling_zscore_168h (all 18 features) | Normalización | 014 | N/A | ❌ | H-020. Rolling z-score (168h ventana, clip ±5) sobre las 18 features seleccionadas. LogReg AUC +0.005, LightGBM AUC -0.006 vs raw. Delta dentro del ruido. La normalización no es el problema. |

| ls_global_ratio | Smart money/L-S | 015 | 16.1% (Config A) | 🧪 | H-023. Ratio L/S global Binance Futures. AUC 0.557 en Config A (7 LS solas). Indicativa positiva. |
| ls_top_account_ratio | Smart money/L-S | 015 | 19.7% (Config A) | 🧪 | H-023. Ratio L/S top traders por cuenta. |
| ls_top_position_ratio | Smart money/L-S | 015 | 21.7% (Config A) | 🧪 | H-023. Ratio L/S top traders por posición. Corr -0.063 con target (contrarian). |
| ls_top_vs_global | Smart money/L-S | 015 | 15.5% (Config A) | 🧪 | H-023. Divergencia top traders vs retail. Mean=-0.657 (top más cautos). |
| ls_top_extreme_long | Smart money/L-S | 015 | 0.0% (Config A) | ❌ | H-023. Binaria P75. Sin uso por LightGBM. |
| ls_top_extreme_short | Smart money/L-S | 015 | 0.1% (Config A) | ❌ | H-023. Binaria P25. Casi sin uso. |
| ls_top_ratio_change_3h | Smart money/L-S | 015 | **27.0%** (Config A, #1) | 🧪 | H-023. Cambio 3h en top_position ratio. Feature más importante — ¿acumulando o distribuyendo? |

## Smart Money 5m Features (H-025 / EXP-017)

| Feature | Categoría | EXP | Importancia | Veredicto | Notas |
|---------|-----------|-----|-------------|-----------|-------|
| sm5_holder_count | SM 5m / Holder | 017 | — | 🧪 | Número de holders en último snapshot |
| sm5_up_concentration | SM 5m / Holder | 017 | — | 🧪 | Fracción de holders apostando Up |
| sm5_whale_lean | SM 5m / Holder | 017 | — | 🧪 | Lean de top-3 holders por amount |
| sm5_pnl_weighted_lean | SM 5m / Holder | 017 | — | 🧪 | **Feature estrella**: lean ponderado por PnL de traders |
| sm5_verified_lean | SM 5m / Holder | 017 | — | 🧪 | Lean solo de traders verificados |
| sm5_avg_pnl_up | SM 5m / Holder | 017 | — | 🧪 | PnL promedio de holders apostando Up |
| sm5_avg_pnl_down | SM 5m / Holder | 017 | — | 🧪 | PnL promedio de holders apostando Down |
| sm5_pnl_divergence | SM 5m / Holder | 017 | — | 🧪 | avg_pnl_up - avg_pnl_down |
| sm5_up_price | SM 5m / Market | 017 | — | 🧪 | Precio Up del mercado |
| sm5_spread | SM 5m / Market | 017 | — | 🧪 | up_price - (1 - down_price) |
| sm5_volume | SM 5m / Market | 017 | — | 🧪 | Volumen del mercado |
| sm5_price_momentum | SM 5m / Evolution | 017 | — | 🧪 | Cambio up_price entre primer y último snapshot |
| sm5_conviction_change | SM 5m / Evolution | 017 | — | 🧪 | Cambio up_concentration entre snapshots |
| sm5_holder_velocity | SM 5m / Evolution | 017 | — | 🧪 | Cambio holder_count entre snapshots |
| sm5_btc_return_5m | SM 5m / BTC Context | 017 | — | 🧪 | Log-return BTC últimos 5m |
| sm5_btc_return_15m | SM 5m / BTC Context | 017 | — | 🧪 | Log-return BTC últimos 15m |
| sm5_btc_return_1h | SM 5m / BTC Context | 017 | — | 🧪 | Log-return BTC última hora |
| sm5_btc_volatility_5m | SM 5m / BTC Context | 017 | — | 🧪 | Std de log-returns en últimas 12 velas 5m |
| sm5_btc_volume_ratio | SM 5m / BTC Context | 017 | — | 🧪 | Vol última vela / media 12 velas |
| sm5_hour_sin | SM 5m / Temporal | 017 | — | 🧪 | sin(2π × hour/24) |
| sm5_hour_cos | SM 5m / Temporal | 017 | — | 🧪 | cos(2π × hour/24) |

## Basis / Perp-Spot Features (H-026 / EXP-018)

| Feature | Categoría | EXP | Importancia | Veredicto | Notas |
|---------|-----------|-----|-------------|-----------|-------|
| btc_basis | Derivados/Basis | 018 | 3.76% | 🧪 | (perp_close - spot_close) / spot_close en T-10m. Corr 0.0406. |
| btc_basis_change_15m | Derivados/Basis | 018 | -0.07% | 🧪 | Cambio de basis en últimas 3 velas (15m). Corr 0.0244. Casi sin contribución. |
| btc_funding_premium | Derivados/Basis | 018 | 3.76% | 🧪 | Basis anualizado (basis × 365×24×12). Corr 0.0406. Idéntico a btc_basis (proxy). |

## Taker Volume Features (EXP-019)

| Feature | Categoría | EXP | Importancia | Veredicto | Notas |
|---------|-----------|-----|-------------|-----------|-------|
| btc_taker_buy_ratio | Volumen/Taker | 019 | 0.77% | ❌ | taker_buy / total. Scanner ρ=+0.093 but no model improvement. |
| btc_taker_sell_ratio | Volumen/Taker | 019 | 0.77% | ❌ | taker_sell / total. Scanner ρ=-0.080 but no model improvement. |
| btc_taker_imbalance | Volumen/Taker | 019 | 0.77% | ❌ | (buy - sell) / total. No improvement. |

## Derived Features (EXP-020)

| Feature | Categoría | EXP | Importancia | Veredicto | Notas |
|---------|-----------|-----|-------------|-----------|-------|
| taker_imbalance_3c | Volumen/Rolling | 020 | 4.57% | ❌ | Rolling 3-candle taker imbalance. Scanner ρ=+0.167 but -0.014 AUC delta. |
| taker_imbalance_5c | Volumen/Rolling | 020 | 2.48% | ❌ | Rolling 5-candle. Scanner ρ=+0.112. |
| taker_imbalance_10c | Volumen/Rolling | 020 | 3.55% | ❌ | Rolling 10-candle. Scanner ρ=+0.066. |
| vwap_deviation | Precio/VWAP | 020 | 9.19% | ❌ | (close - VWAP_12) / VWAP_12. Scanner ρ=+0.273 but -0.032 corr in model. |
| oi_change_rate_1h | Derivados/OI | 020 | 1.26% | ❌ | OI change rate 1h. Low corr (+0.005). |
| oi_change_rate_4h | Derivados/OI | 020 | 0.82% | ❌ | OI change rate 4h. Low corr (+0.009). |
| holder_velocity × btc_return_15m | Interacción | 020 | 22.45% | ❌ | Highest coefficient but degrades model. Overfitting. |
| btc_basis × btc_return_15m | Interacción | 020 | 0.62% | ❌ | Weak signal. Scanner ρ=+0.033. |
| holder_count × btc_return_15m | Interacción | 020 | 7.68% | ❌ | Notable coefficient but degrades model. |

## Alternative Architectures (EXP-020)

| Model | CV AUC | Train AUC | Veredicto | Notas |
|-------|--------|-----------|-----------|-------|
| sm5_logreg_poly (PolynomialFeatures) | 0.5171 | 0.6543 | ❌ | Massive overfit (gap=0.137). 528 poly features too many for 5,104 samples. |
| sm5_lgbm_light (regularized LightGBM) | 0.5002 | 0.6445 | ❌ | Still overfits despite n_est=50, max_depth=3, min_child=100. |

## Pre-market 1h Features (EXP-021 to EXP-025)

| Feature | Categoría | EXP | Importancia | Veredicto | Notas |
|---------|-----------|-----|-------------|-----------|-------|
| p1h_funding_rate | Derivados/Funding | 022 | **11.19%** | ✅ | Latest 8h funding rate. +0.0145 AUC over base. Active in best model (v4). |
| p1h_funding_change_8h | Derivados/Funding | 022 | **7.17%** | ✅ | Current - 8h ago funding. Strong contributor. |
| p1h_funding_zscore | Derivados/Funding | 022 | **6.00%** | ✅ | (funding - 7d mean) / 7d std. Active signal. |
| p1h_funding_direction | Derivados/Funding | 022 | 3.3% | 🧪 | sign(funding_change_8h). Less important but included. |
| p1h_ls_ratio | Smart money/L-S | 023 | 8.53% | ❌ | top_account L/S ratio. Active but degrades model (-0.025 AUC when added). |
| p1h_ls_ratio_change_1h | Smart money/L-S | 023 | 8.83% | ❌ | 1h L/S change. Heavily used but overfits. |
| p1h_ls_ratio_change_4h | Smart money/L-S | 023 | 8.81% | ❌ | 4h L/S change. Same issue. |
| p1h_ls_extreme | Smart money/L-S | 023 | 1.3% | ❌ | Extreme ratio indicator. Low usage. |
| p1h_btc_basis_1h | Derivados/Basis | 024 | 7.25% | ❌ | 1h perp/spot basis. Active but cumulative degradation. |
| p1h_btc_basis_change_4h | Derivados/Basis | 024 | 5.94% | ❌ | 4h basis change. Active but not enough to help. |
| p1h_btc_funding_premium_ann | Derivados/Basis | 024 | 3.8% | ❌ | Annualized basis. Redundant with basis_1h. |
| p1h_eth_btc_spread_1h | Cross-asset | 025 | 2.5% | ❌ | ETH-BTC 1h return spread. Low usage. |
| p1h_eth_btc_spread_4h | Cross-asset | 025 | 4.59% | ❌ | ETH-BTC 4h spread. Moderate usage. |
| p1h_eth_btc_corr_24h | Cross-asset | 025 | **8.03%** | ❌ | 24h rolling BTC/ETH correlation. #2 feature but cumulative model degrades. |

## Features pendientes de evaluar

| Feature candidata | Categoría | Hipótesis | Estado |
|-------------------|-----------|-----------|--------|
| Order flow imbalance (7 features) | Microestructura | H-003 | ❌ Probado (EXP-007). Sin señal. |
| Feature selection (top 18) | Meta | H-009 | ✅ Probado (EXP-005/006). Mejora marginal. |
| Ensemble models | Modelo | H-008 | ⏳ |
| Shorter train window (240h) | Parámetro | H-009 | ✅ Probado (EXP-006). LightGBM +1.9pp con 240h. |
| HMM 3-state trend regime (8 features) | Estructura | H-012 | ❌ Probado (EXP-009). AUC 0.509 < baseline 0.513. Sin señal. |
| Hurst exponent rolling (6 features) | Estructura | H-013 | ❌ Probado (EXP-010). AUC 0.511 < baseline 0.513. Sin señal. |
| MTF 15m candle sequences (N=4,8,16,32) | Secuencia 15m | H-015 | ❌ Probado (EXP-011). AUC 0.510 < baseline 0.513. Sin señal. |
| 1h→15m MTF (8 micro + 18 hourly = 26f) | MTF 15m target | H-016 | ⏳ Probado (EXP-012). Best AUC 0.524. Marginal — :00 position AUC 0.534. |
| Binance L/S ratio (7 features) | Smart money | H-023 | 🧪 Probado (EXP-015). **Best AUC 0.557** (7 LS solas). Primer resultado >0.55. Indicativa positiva, requiere más datos. |
| Smart money 5m positioning (21 features) | SM 5m | H-025 | 🧪 Implementado (EXP-017). Pendiente >= 7 días de datos para walk-forward. |
| BS touch prob (abs_distance, vol_24h/7d/30d, days_remaining, bs_prob_nodrift/withdrift) | Barrier option | H-028 | 🧪 Infraestructura construida (EXP-026). Pendiente ejecución + análisis. |
