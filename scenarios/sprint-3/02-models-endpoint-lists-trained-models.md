# Scenario: Models endpoint lists trained models with metrics

## Setup
- All services running
- At least one model trained via walk-forward evaluation

## Execution
```bash
curl -s http://localhost:8000/api/v1/models | python3 -m json.tool
```

## Evaluation
- [ ] HTTP 200 response
- [ ] Response is a JSON array with at least 1 model
- [ ] Each model has: `name`, `version`, `trained_at`, `metrics`
- [ ] `metrics` contains at minimum: `accuracy`, `brier_score`, `roc_auc`
- [ ] `accuracy` is between 0.0 and 1.0
- [ ] `brier_score` is between 0.0 and 1.0 (lower is better)
- [ ] `roc_auc` is between 0.0 and 1.0
- [ ] `trained_at` is a valid ISO datetime in the past
