# Scenario: Predict endpoint returns valid prediction

## Setup
- All services running via `docker compose up`
- At least 30 days of kline data backfilled
- At least one model trained and registered

## Execution
```bash
curl -s http://localhost:8000/api/v1/predict | python3 -m json.tool
```

## Evaluation
- [ ] HTTP 200 response
- [ ] Response contains `probability_up` as float between 0.0 and 1.0
- [ ] Response contains `prediction` as "up" or "down"
- [ ] Response contains `model_name` as non-empty string
- [ ] Response contains `timestamp` as valid ISO datetime
- [ ] Response contains `edge` (difference vs market price, can be null if no market data)
- [ ] Response time < 2 seconds
