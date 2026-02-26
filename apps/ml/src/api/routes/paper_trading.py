"""API routes for paper trading results."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.api.deps import get_db
from src.data.db.paper_trade_queries import (
    get_recent_trades,
    get_trading_summary,
)

router = APIRouter(tags=["paper-trading"])


class PaperTradeResponse(BaseModel):
    id: str
    condition_id: str
    market_end_date: str
    model_name: str
    model_version: int
    model_prob: float
    market_prob: float
    edge: float
    direction: str
    entry_price: float
    bet_size: float
    kelly_fraction: float
    outcome: int | None
    pnl: float | None
    settled_at: str | None
    created_at: str | None


class PaperTradingSummary(BaseModel):
    total_trades: int
    open_trades: int
    settled_trades: int
    wins: int
    losses: int
    win_rate: float | None
    total_pnl: float
    avg_edge: float | None


def _trade_to_response(trade) -> PaperTradeResponse:
    return PaperTradeResponse(
        id=str(trade.id),
        condition_id=trade.condition_id,
        market_end_date=trade.market_end_date.isoformat() if trade.market_end_date else "",
        model_name=trade.model_name,
        model_version=trade.model_version,
        model_prob=trade.model_prob,
        market_prob=trade.market_prob,
        edge=trade.edge,
        direction=trade.direction,
        entry_price=trade.entry_price,
        bet_size=trade.bet_size,
        kelly_fraction=trade.kelly_fraction,
        outcome=trade.outcome,
        pnl=trade.pnl,
        settled_at=trade.settled_at.isoformat() if trade.settled_at else None,
        created_at=trade.created_at.isoformat() if trade.created_at else None,
    )


@router.get("/paper-trades", response_model=list[PaperTradeResponse])
def list_paper_trades(limit: int = 50, db: Session = Depends(get_db)):
    """List recent paper trades."""
    trades = get_recent_trades(db, limit=min(limit, 200))
    return [_trade_to_response(t) for t in trades]


@router.get("/paper-trading/summary", response_model=PaperTradingSummary)
def paper_trading_summary(db: Session = Depends(get_db)):
    """Get aggregate paper trading stats."""
    return get_trading_summary(db)


@router.get("/paper-trades/latest", response_model=PaperTradeResponse)
def latest_paper_trade(db: Session = Depends(get_db)):
    """Get the most recent paper trade."""
    trades = get_recent_trades(db, limit=1)
    if not trades:
        raise HTTPException(status_code=404, detail="No paper trades found")
    return _trade_to_response(trades[0])
