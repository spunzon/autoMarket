"""API routes for model management and predictions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.api.deps import get_db
from src.models.registry import list_models

router = APIRouter(tags=["models"])


class PredictionResponse(BaseModel):
    model_name: str
    probability: float
    edge: float | None = None
    polymarket_price: float | None = None
    direction: str


class ModelListItem(BaseModel):
    model_name: str
    version: int
    trained_at: str | None
    training_samples: int | None
    val_brier_score: float | None
    is_active: bool


class RetrainResponse(BaseModel):
    status: str
    message: str


class MetricsResponse(BaseModel):
    n_folds: int | None = None
    aggregate: dict | None = None
    per_fold: list[dict] | None = None


@router.get("/predict", response_model=PredictionResponse)
def get_prediction(db: Session = Depends(get_db)):
    """Get current prediction from the active model."""
    from src.data.db.models import Prediction

    latest = db.query(Prediction).order_by(Prediction.timestamp.desc()).first()
    if latest is None:
        raise HTTPException(status_code=404, detail="No predictions available")
    return PredictionResponse(
        model_name=str(latest.model_name),
        probability=float(latest.probability),
        edge=float(latest.edge) if latest.edge is not None else None,
        polymarket_price=(
            float(latest.polymarket_price) if latest.polymarket_price is not None else None
        ),
        direction="up" if float(latest.probability) > 0.5 else "down",
    )


@router.get("/models", response_model=list[ModelListItem])
def get_models(db: Session = Depends(get_db)):
    """List all trained models."""
    return list_models(db)


@router.post("/models/{name}/retrain", response_model=RetrainResponse)
def retrain_model(name: str):
    """Trigger model retraining (async in production)."""
    valid_models = {"lightgbm", "bayesian_logistic"}
    if name not in valid_models:
        raise HTTPException(status_code=404, detail=f"Unknown model: {name}")
    # In production this would queue a background task
    return RetrainResponse(status="queued", message=f"Retraining {name} queued")


@router.get("/metrics", response_model=MetricsResponse)
def get_metrics():
    """Get latest walk-forward validation results."""
    # In production, load from stored evaluation results
    return MetricsResponse(n_folds=None, aggregate=None, per_fold=None)
