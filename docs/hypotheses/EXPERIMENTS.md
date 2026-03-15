# Experiment Registry

Complete record of all experiments run in the BTC prediction pipeline.

## Completed Experiments

| ID | Hypothesis | Features | Model | AUC | Status | Date |
|----|-----------|---------|-------|-----|--------|------|
| EXP-001 | Technical features standard (H-000) | 32 std technical | LightGBM | 0.505 | REFUTED | 2026-02-19 |
| EXP-002 | Regime HMM + Funding (H-001, H-002) | +4 regime, +6 funding | LightGBM | 0.421 | REFUTED | 2026-02-20 |
| EXP-003 | Full feature set 68f (H-004, H-007, H-010) | 68 (OI, Trends, macro) | LightGBM | 0.500 | REFUTED | 2026-02-20 |
| EXP-004 | Autocorrelation of hourly returns (H-011) | N=6 lagged returns | LogReg | 0.531 | INCONCLUSIVE | 2026-02-22 |
| EXP-005 | Feature selection 18f (H-009a) | 12 pipeline + 6 lags | LogReg | 0.514 | MARGINAL | 2026-02-22 |
| EXP-006 | Short training window 240h (H-009b) | 18 selected | LightGBM | 0.528 | PARTIAL | 2026-02-22 |
| EXP-007 | Order flow imbalance (H-003) | +7 OFI features | LightGBM | 0.517 | REFUTED | 2026-02-22 |
| EXP-008 | Re-run EXP-006 with 365d data | 18 selected, 365d | LightGBM | 0.513 | REFUTED | 2026-02-22 |
| EXP-009 | HMM 3-state trend regime (H-012) | +8 regime3 features | LightGBM | 0.509 | REFUTED | 2026-02-22 |
| EXP-010 | Hurst exponent (H-013) | +6 Hurst features | LightGBM | 0.509 | REFUTED | 2026-02-22 |
| EXP-011 | Multi-timeframe 15m candles (H-015) | N*7 candle sequences | LightGBM | 0.510 | REFUTED | 2026-02-22 |
| EXP-012 | 1h features for 15m prediction (H-016) | 18 hourly + 8 micro | LightGBM | 0.524 | INCONCLUSIVE | 2026-02-22 |
| EXP-013 | Specialized hour-open model (H-017) | 4 ret lags, :00 only | LogReg | 0.526 | REFUTED | 2026-02-22 |
| EXP-014 | Rolling z-score normalization (H-020) | 18 z-scored | LogReg | 0.516 | REFUTED | 2026-02-22 |
| EXP-015 | Binance top trader L/S ratio (H-023) | 7 LS features | LightGBM | 0.557 | INDICATIVE (4 folds) | 2026-02-22 |
| EXP-016 | Bybit L/S ratio full historical (H-024) | 8 Bybit LS features | LightGBM | 0.515 | REFUTED | 2026-02-22 |
| EXP-017 | Smart Money 5m early validation (H-025) | 17 holder+BTC features | LightGBM | 0.789 | EARLY (2 folds) | 2026-02-26 |
| EXP-018 | BTC basis perp/spot (H-026) | +3 basis features | LogReg | 0.532 | PARTIAL | 2026-03-15 |

## Key Findings

- **Technical indicators are fully arbitraged** in BTC hourly (EXP-001 to EXP-014). No combination of price/volume features predicts 1h direction.
- **Alternative data shows promise**: Smart money positioning (EXP-017, AUC 0.789) and L/S ratios (EXP-015, AUC 0.557) but need more data for confirmation.
- **BTC basis** (EXP-018) provides modest but consistent signal (+0.031 AUC improvement).
- **LogReg > LightGBM** for most features — signal is linear, LightGBM overfits with small samples.

## Auto-Generated Queue (from scan_hypotheses.py)

See [queue.json](queue.json) for the latest scan results.

Run the scanner:
```bash
docker compose exec ml-api python scripts/scan_hypotheses.py
```

## Automation Schedule

- Weekly scan: `python scripts/scan_hypotheses.py` (Sundays)
- Scan looks for: new data signals, distribution changes, emerging correlations
- Auto-approved hypotheses: available for ExperimentRunner (Phase 2)
- Human checkpoint: Samu reviews queue before Phase 2 runs experiments
