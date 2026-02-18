# Scenario: Model save/load roundtrip produces identical predictions

## Setup
- All services running
- At least one model trained

## Execution
```bash
docker compose exec ml-api python -c "
import numpy as np
from src.models.gradient_boost import LightGBMPredictor
from pathlib import Path

# Train on synthetic data
model = LightGBMPredictor()
X = np.random.randn(500, 40)
y = (np.random.rand(500) > 0.5).astype(int)
model.fit(X, y)

# Predict before save
pred_before = model.predict_proba(X[:10])

# Save and reload
model.save(Path('/tmp/test_model'))
loaded = LightGBMPredictor.load(Path('/tmp/test_model'))
pred_after = loaded.predict_proba(X[:10])

# Compare
diff = np.max(np.abs(pred_before - pred_after))
print(f'Max prediction diff: {diff}')
print(f'Match: {diff < 1e-6}')
"
```

## Evaluation
- [ ] Runs without errors
- [ ] Max prediction difference < 1e-6
- [ ] Model file exists at specified path after save
- [ ] Loaded model has same `model_name` as original
