from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import data_health, health, models, paper_trading, trading

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting ML API")
    yield
    logger.info("Shutting down ML API")


app = FastAPI(
    title="Polymarket BTC Predictor - ML API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api/v1")
app.include_router(models.router, prefix="/api/v1")
app.include_router(data_health.router, prefix="/api/v1")
app.include_router(paper_trading.router, prefix="/api/v1")
app.include_router(trading.router, prefix="/api/v1")
