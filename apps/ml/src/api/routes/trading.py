"""API routes for trading status (paper + live)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.api.deps import get_db
from src.data.db.models import LiveTrade, PaperTrade

router = APIRouter(tags=["trading"])

MODEL_NAME = "sm5_logreg_clean"
STARTING_PAPER_BANKROLL = 1000.0


class TradingStatusResponse(BaseModel):
    live_trading_enabled: bool
    paper_bankroll: float
    live_bankroll: float
    paper_pnl_today: float
    live_pnl_today: float
    open_live_trades: int
    paper_win_rate_7d: float | None
    live_win_rate_7d: float | None
    last_trade_at: str | None


def _is_live_enabled() -> bool:
    import os
    return os.environ.get("LIVE_TRADING_ENABLED", "false").lower() == "true"


def _pnl_today(session: Session, model, is_paper: bool) -> float:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if is_paper:
        stmt = select(func.coalesce(func.sum(PaperTrade.pnl), 0.0)).where(
            PaperTrade.model_name == MODEL_NAME,
            PaperTrade.settled_at.isnot(None),
            PaperTrade.settled_at >= today,
        )
    else:
        stmt = select(func.coalesce(func.sum(LiveTrade.pnl), 0.0)).where(
            LiveTrade.model_name == MODEL_NAME,
            LiveTrade.settled_at.isnot(None),
            LiveTrade.settled_at >= today,
            LiveTrade.is_dry_run.is_(False),
        )
    return float(session.execute(stmt).scalar_one())


def _win_rate_7d(session: Session, is_paper: bool) -> float | None:
    cutoff = datetime.now(UTC) - timedelta(days=7)
    if is_paper:
        tbl = PaperTrade
        stmt = select(tbl).where(
            tbl.model_name == MODEL_NAME,
            tbl.outcome.isnot(None),
            tbl.settled_at.isnot(None),
            tbl.settled_at >= cutoff,
        )
    else:
        tbl = LiveTrade
        stmt = select(tbl).where(
            tbl.model_name == MODEL_NAME,
            tbl.outcome.isnot(None),
            tbl.settled_at.isnot(None),
            tbl.settled_at >= cutoff,
            tbl.is_dry_run.is_(False),
        )
    trades = list(session.execute(stmt).scalars().all())
    if not trades:
        return None
    wins = [t for t in trades if t.pnl is not None and t.pnl > 0]
    return round(len(wins) / len(trades), 4)


@router.get("/trading/status", response_model=TradingStatusResponse)
def trading_status(db: Session = Depends(get_db)):
    """Current trading system status (paper + live)."""
    # Paper bankroll
    paper_total = select(
        func.coalesce(func.sum(PaperTrade.pnl), 0.0)
    ).where(
        PaperTrade.model_name == MODEL_NAME,
        PaperTrade.pnl.isnot(None),
    )
    paper_bankroll = STARTING_PAPER_BANKROLL + float(
        db.execute(paper_total).scalar_one()
    )

    # Live bankroll
    live_total = select(
        func.coalesce(func.sum(LiveTrade.pnl), 0.0)
    ).where(
        LiveTrade.model_name == MODEL_NAME,
        LiveTrade.pnl.isnot(None),
        LiveTrade.is_dry_run.is_(False),
    )
    live_bankroll = 500.0 + float(db.execute(live_total).scalar_one())

    # Open live trades
    open_count = db.execute(
        select(func.count()).select_from(LiveTrade).where(
            LiveTrade.status.in_(["pending", "open"]),
            LiveTrade.is_dry_run.is_(False),
        )
    ).scalar_one()

    # Last trade (paper or live)
    last_paper = db.execute(
        select(PaperTrade.created_at)
        .where(PaperTrade.model_name == MODEL_NAME)
        .order_by(PaperTrade.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    last_live = db.execute(
        select(LiveTrade.created_at)
        .where(LiveTrade.model_name == MODEL_NAME)
        .order_by(LiveTrade.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    last_at = None
    if last_paper and last_live:
        last_at = max(last_paper, last_live)
    elif last_paper:
        last_at = last_paper
    elif last_live:
        last_at = last_live

    return TradingStatusResponse(
        live_trading_enabled=_is_live_enabled(),
        paper_bankroll=round(paper_bankroll, 2),
        live_bankroll=round(live_bankroll, 2),
        paper_pnl_today=round(_pnl_today(db, PaperTrade, is_paper=True), 2),
        live_pnl_today=round(_pnl_today(db, LiveTrade, is_paper=False), 2),
        open_live_trades=open_count,
        paper_win_rate_7d=_win_rate_7d(db, is_paper=True),
        live_win_rate_7d=_win_rate_7d(db, is_paper=False),
        last_trade_at=last_at.isoformat() if last_at else None,
    )
