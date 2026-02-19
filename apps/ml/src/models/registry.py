"""Model registry: save/load trained models with metadata."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from src.data.db.models import ModelRegistry
from src.models.base import BasePredictor

ARTIFACTS_DIR = Path("/app/models")


def save_model(
    db: Session,
    model: BasePredictor,
    metrics: dict,
    training_samples: int,
    artifacts_dir: Path | None = None,
) -> ModelRegistry:
    """Save a trained model: artifact to disk, metadata to DB."""
    artifacts_dir = artifacts_dir or ARTIFACTS_DIR
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    # Determine next version
    latest = (
        db.query(ModelRegistry)
        .filter(ModelRegistry.model_name == model.model_name)
        .order_by(ModelRegistry.version.desc())
        .first()
    )
    version = (latest.version + 1) if latest else 1

    # Save artifact
    artifact_path = artifacts_dir / f"{model.model_name}_v{version}.pkl"
    model.save(artifact_path)

    # Save metadata
    entry = ModelRegistry(
        model_name=model.model_name,
        version=version,
        trained_at=datetime.now(UTC),
        training_samples=training_samples,
        train_brier_score=metrics.get("train_brier_score"),
        val_brier_score=metrics.get("val_brier_score"),
        artifact_path=str(artifact_path),
        config=metrics,
        is_active=False,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def load_active_model(
    db: Session,
    model_name: str,
    model_class: type[BasePredictor],
) -> BasePredictor | None:
    """Load the currently active model for a given name."""
    entry = (
        db.query(ModelRegistry)
        .filter(ModelRegistry.model_name == model_name, ModelRegistry.is_active.is_(True))
        .first()
    )
    if entry is None:
        return None
    return model_class.load(Path(entry.artifact_path))


def activate_model(db: Session, model_name: str, version: int) -> bool:
    """Set a specific version as active, deactivating others."""
    db.query(ModelRegistry).filter(ModelRegistry.model_name == model_name).update(
        {"is_active": False}
    )
    updated = (
        db.query(ModelRegistry)
        .filter(ModelRegistry.model_name == model_name, ModelRegistry.version == version)
        .update({"is_active": True})
    )
    db.commit()
    return updated > 0


def list_models(db: Session) -> list[dict]:
    """List all model entries as dicts."""
    entries = (
        db.query(ModelRegistry).order_by(ModelRegistry.model_name, ModelRegistry.version).all()
    )
    return [
        {
            "model_name": e.model_name,
            "version": e.version,
            "trained_at": e.trained_at.isoformat() if e.trained_at else None,
            "training_samples": e.training_samples,
            "val_brier_score": e.val_brier_score,
            "is_active": e.is_active,
        }
        for e in entries
    ]
