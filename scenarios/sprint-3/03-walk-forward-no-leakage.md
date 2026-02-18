# Scenario: Walk-forward validation produces realistic metrics

## Setup
- All services running
- 90 days of kline data backfilled
- Features computed for all available data

## Execution
```bash
docker compose exec ml-api python -c "
from src.evaluation.walk_forward import walk_forward_evaluate
from src.models.gradient_boost import LightGBMPredictor
from src.features.pipeline import FeaturePipeline
from src.data.db.queries import get_features_dataframe

df = get_features_dataframe(days=90)
result = walk_forward_evaluate(LightGBMPredictor(), df, train_days=30, test_days=7)
print(f'Folds: {result.n_folds}')
print(f'Mean accuracy: {result.mean_accuracy:.3f}')
print(f'Mean Brier: {result.mean_brier:.3f}')
print(f'Mean AUC: {result.mean_auc:.3f}')
"
```

## Evaluation
- [ ] Runs without errors
- [ ] At least 5 folds completed
- [ ] Mean accuracy between 0.45 and 0.65 (not suspiciously high — BTC is hard to predict)
- [ ] Mean accuracy NOT above 0.70 (would indicate data leakage)
- [ ] Mean Brier score below 0.30
- [ ] Mean AUC between 0.45 and 0.70
- [ ] No fold has accuracy > 0.80 (leakage indicator)
- [ ] Training data never overlaps with test data (verify fold boundaries are chronological)
