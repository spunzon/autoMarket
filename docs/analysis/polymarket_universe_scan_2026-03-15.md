# Polymarket Universe Scan — 2026-03-15 17:09 UTC

## Overview

- **Total active series scanned:** 1238
- **Total active markets analyzed:** 3822
- **Series with markets fetched (top 50 by volume):** 50

## Top 10 Series by Opportunity Score

| Rank | Series | Score | Edge | Freq | Liq | Data | Comp | Markets | Volume | Categories |
|------|--------|-------|------|------|-----|------|------|---------|--------|------------|
| 1 | Bitcoin Hit Price Monthly | **7.6** | 8 | 10 | 10 | 10 | 0 | 54 | $68,215,025 | A1, B, C |
| 2 | Bitcoin Hit Price Weekly | **7.6** | 8 | 10 | 4 | 10 | 6 | 14 | $2,482,664 | A1, C |
| 3 | Ethereum Hit Price Monthly | **7.2** | 8 | 10 | 8 | 10 | 0 | 36 | $12,694,219 | A1, B |
| 4 | FOMC | **7.0** | 7 | 10 | 10 | 8 | 0 | 13 | $427,529,543 | A2, B, C |
| 5 | Counter Strike | **6.6** | 5 | 10 | 0 | 8 | 10 | 505 | $387,121 | A5, B |
| 6 | BTC Multi Strikes Weekly | **6.6** | 8 | 10 | 1 | 10 | 4 | 77 | $3,104,858 | A1, B, C |
| 7 | Ligue 1 2025 | **6.6** | 5 | 10 | 4 | 8 | 6 | 156 | $2,138,225 | A5, C |
| 8 | Premier League 2025 | **6.4** | 5 | 10 | 9 | 8 | 0 | 168 | $10,103,691 | A5, B, C |
| 9 | Serie A 2025 | **6.4** | 5 | 10 | 3 | 8 | 6 | 180 | $2,314,105 | A5, B, C |
| 10 | Fed 3-Parlay | **6.2** | 7 | 10 | 1 | 8 | 5 | 27 | $2,867,409 | A2, B |

### Scoring Dimensions (0-10 each)

- **Edge**: How predictable with quantitative data (crypto=8, econ=7, earnings=6)
- **Frequency**: Markets per week (more = better)
- **Liquidity**: Average market liquidity (log scale)
- **Data availability**: Can we get the required prediction data?
- **Competition**: Inverse of total volume (lower volume = less competition)

## Top 5 Markets for Intraday Trading (Category B)

| Market | Vol 24h | Spread % | Liquidity | End Date |
|--------|---------|----------|-----------|----------|
| Will the Fed increase interest rates by 25+ bps after the Ma | $17,045,733 | 0.00% | $9,270,416 | 2026-03-18 |
| Will the Fed decrease interest rates by 50+ bps after the Ma | $3,867,497 | 0.00% | $6,915,614 | 2026-03-18 |
| Will there be no change in Fed interest rates after the Marc | $1,654,178 | 0.10% | $3,617,166 | 2026-03-18 |
| Will the Iranian regime fall by March 31? | $1,399,233 | 3.70% | $1,401,309 | 2026-03-31 |
| Will the Iranian regime fall by June 30? | $1,163,218 | 3.33% | $566,023 | 2026-06-30 |

## CLOB Trade Analysis (Top Candidates)

| Market | Trades | Price Range % | Mean | StDev |
|--------|--------|--------------|------|-------|

## Arbitrage Opportunities

| Market 1 | Market 2 | P1 | P2 | Sum | Dev % |
|----------|----------|----|----|-----|-------|
| Jonas Valančiūnas: Assists O/U 2.5 | Mavericks vs. Cavaliers | 0.102 | 0.105 | 0.206 | 79.3% |
| Jonas Valančiūnas: Assists O/U 2.5 | Pacers vs. Knicks | 0.102 | 0.105 | 0.206 | 79.3% |
| Nuggets vs. Grizzlies: O/U 221.5 | Knicks vs. Nets | 0.895 | 0.895 | 1.790 | 79.0% |
| Mavericks vs. Cavaliers | Pacers vs. Knicks | 0.105 | 0.105 | 0.210 | 79.0% |
| SS Lazio vs. AC Milan: O/U 4.5 | Spread: ACF Fiorentina (-2.5) | 0.105 | 0.105 | 0.210 | 79.0% |
| SS Lazio vs. AC Milan: O/U 4.5 | Genoa CFC vs. Udinese Calcio: O/U 4.5 | 0.105 | 0.105 | 0.210 | 79.0% |
| SS Lazio vs. AC Milan: O/U 4.5 | Will Torino FC win on 2026-03-21? | 0.105 | 0.105 | 0.210 | 79.0% |
| SS Lazio vs. AC Milan: O/U 4.5 | Will Hellas Verona FC win on 2026-03-22? | 0.105 | 0.105 | 0.210 | 79.0% |
| Spread: ACF Fiorentina (-2.5) | Genoa CFC vs. Udinese Calcio: O/U 4.5 | 0.105 | 0.105 | 0.210 | 79.0% |
| Spread: ACF Fiorentina (-2.5) | Will Torino FC win on 2026-03-21? | 0.105 | 0.105 | 0.210 | 79.0% |

## Recommended Next Experiments (Priority Order)

1. **Expand BTC hourly model** (A1, series 10114) — Already have pipeline, 4,252 samples. Run EXP-021-025 to improve AUC with more data + new features.
2. **ETH hourly markets** (A1) — Same structure as BTC hourly. Can reuse pipeline with minimal changes.
3. **Crypto daily/weekly markets** (A1) — Longer horizons may be more predictable. Higher volume per market, fewer markets.
4. **Economic data markets** (A2) — CPI/NFP/Fed rate very quantifiable. Needs new data sources (FRED API) but high edge potential.
5. **Intraday mean-reversion** (B) — For high-volume markets, build price monitoring + reversion signals. Requires real-time infra.
6. **Market making** (C) — Only viable for highest-liquidity markets. Needs careful inventory management.

## Strategy Assessment

### Most Promising: Crypto Price Prediction (A1)
- We already have a working pipeline for BTC hourly
- Rich quantitative data (Binance klines, funding, L/S, OI, liquidations)
- High frequency (24 markets/day for hourly, 7/week for daily)
- Main challenge: competition from sophisticated quant traders

### High Potential: Economic Data (A2)
- CPI, NFP, Fed rate decisions are highly predictable from leading indicators
- Lower frequency but potentially higher edge per trade
- Less competition from automated traders
- Needs: FRED API integration, economic feature engineering

### Risky but Interesting: Intraday Trading (B)
- Does NOT require predicting the final outcome
- Exploits short-term price dislocations
- Needs: real-time price feed, fast execution, order management
- Higher infrastructure complexity