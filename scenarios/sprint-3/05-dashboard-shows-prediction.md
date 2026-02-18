# Scenario: Dashboard displays current prediction and model metrics

## Setup
- All services running
- At least one model trained
- Predict endpoint returning valid data

## Execution
1. Open http://localhost:3000 in browser
2. Navigate to dashboard (home page)
3. Navigate to /models page

## Evaluation (Dashboard home)
- [ ] PredictionCard visible showing P(up) as percentage
- [ ] PredictionCard shows "Up" or "Down" prediction
- [ ] PredictionCard shows model name used
- [ ] Edge vs Polymarket shown (or "No market data" if unavailable)
- [ ] No JavaScript errors in browser console

## Evaluation (/models page)
- [ ] Table of models with at least 1 row
- [ ] Each row shows: model name, accuracy, Brier score, AUC, training date
- [ ] Calibration plot renders (chart visible, not empty)
- [ ] No JavaScript errors in browser console
- [ ] Page loads in < 3 seconds
