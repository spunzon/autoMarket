"""API route for data pipeline health monitoring."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.api.deps import get_db
from src.data.db.health_queries import get_all_health, get_feature_stats

router = APIRouter(tags=["data-health"])

CRITICAL_SOURCES = {"btc_klines_1h", "btc_klines_5m"}


class SourceHealthResponse(BaseModel):
    source: str
    status: str
    last_success_at: str | None
    last_check_at: str | None
    total_records: int
    gap_count: int
    details: dict


class DataHealthResponse(BaseModel):
    overall_status: str
    sources: list[SourceHealthResponse]
    feature_count: int
    latest_feature_at: str | None


@router.get("/data-health", response_model=DataHealthResponse)
def get_data_health(db: Session = Depends(get_db)) -> DataHealthResponse:
    """Return health status for all data sources.

    overall_status logic:
    - "healthy": ALL sources have status "healthy"
    - "degraded": at least one non-critical source is not healthy
    - "unhealthy": any CRITICAL source (btc_klines_1h, btc_klines_5m) is bad
    - "unknown": data_health table is empty (data-worker hasn't run yet)
    """
    health_rows = get_all_health(db)

    if not health_rows:
        feat = get_feature_stats(db)
        return DataHealthResponse(
            overall_status="unknown",
            sources=[],
            feature_count=feat["total"],
            latest_feature_at=feat["latest_at"].isoformat() if feat["latest_at"] else None,
        )

    sources: list[SourceHealthResponse] = []
    has_critical_issue = False
    has_any_issue = False

    for row in health_rows:
        sources.append(
            SourceHealthResponse(
                source=row.source,
                status=row.status,
                last_success_at=(
                    row.last_success_at.isoformat() if row.last_success_at else None
                ),
                last_check_at=(
                    row.last_check_at.isoformat() if row.last_check_at else None
                ),
                total_records=row.total_records or 0,
                gap_count=row.gap_count or 0,
                details=row.details or {},
            )
        )

        if row.status != "healthy":
            has_any_issue = True
            if row.source in CRITICAL_SOURCES:
                has_critical_issue = True

    if has_critical_issue:
        overall = "unhealthy"
    elif has_any_issue:
        overall = "degraded"
    else:
        overall = "healthy"

    feat = get_feature_stats(db)
    return DataHealthResponse(
        overall_status=overall,
        sources=sources,
        feature_count=feat["total"],
        latest_feature_at=feat["latest_at"].isoformat() if feat["latest_at"] else None,
    )
