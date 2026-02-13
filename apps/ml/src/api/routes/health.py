from fastapi import APIRouter
from sqlalchemy import text

from src.data.db.session import get_engine

router = APIRouter()


@router.get("/health")
async def health_check():
    db_status = "unknown"

    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "healthy"
    except Exception:
        db_status = "unhealthy"

    overall = "healthy" if db_status == "healthy" else "degraded"

    return {
        "status": overall,
        "services": {
            "database": {"status": db_status},
        },
    }
