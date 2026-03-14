"""DB helpers for paper trading (insert, settle, read)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from src.data.db.models import PaperTrade

logger = logging.getLogger(__name__)


def insert_paper_trade(session: Session, data: dict) -> str:
    """Insert a paper trade. Returns the trade id (UUID str)."""
    trade_id = str(uuid.uuid4())
    row = {"id": trade_id, **data}
    stmt = pg_insert(PaperTrade).values(row)
    stmt = stmt.on_conflict_do_nothing(constraint="uq_paper_trade_market_model")
    session.execute(stmt)
    session.commit()
    logger.info("Inserted paper trade %s for %s", trade_id, data.get("condition_id"))
    return trade_id


def trade_exists(session: Session, condition_id: str, model_name: str) -> bool:
    """Check if a trade already exists for this market + model (dedup)."""
    row = session.execute(
        select(PaperTrade.id).where(
            PaperTrade.condition_id == condition_id,
            PaperTrade.model_name == model_name,
        )
    ).scalar_one_or_none()
    return row is not None


def get_unsettled_trades(session: Session) -> list[PaperTrade]:
    """Return open trades whose market has ended (eligible for settlement)."""
    now = datetime.now(UTC)
    return list(
        session.execute(
            select(PaperTrade).where(
                PaperTrade.outcome.is_(None),
                PaperTrade.market_end_date < now,
            )
        )
        .scalars()
        .all()
    )


def settle_trade(session: Session, trade_id: str, outcome: int, pnl: float) -> None:
    """Settle a trade with outcome and P&L."""
    session.execute(
        update(PaperTrade)
        .where(PaperTrade.id == trade_id)
        .values(outcome=outcome, pnl=pnl, settled_at=datetime.now(UTC))
    )
    session.commit()
    logger.info("Settled trade %s: outcome=%d, pnl=%.4f", trade_id, outcome, pnl)


def get_recent_trades(session: Session, limit: int = 50) -> list[PaperTrade]:
    """Return most recent paper trades."""
    return list(
        session.execute(select(PaperTrade).order_by(PaperTrade.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )


def get_daily_pnl(session: Session, model_name: str | None = None) -> float:
    """Sum of settled P&L for today (UTC). Returns 0.0 if no trades."""
    today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    stmt = select(func.coalesce(func.sum(PaperTrade.pnl), 0.0)).where(
        PaperTrade.settled_at.isnot(None),
        PaperTrade.settled_at >= today_start,
    )
    if model_name is not None:
        stmt = stmt.where(PaperTrade.model_name == model_name)
    return float(session.execute(stmt).scalar_one())


def get_total_settled_pnl(session: Session, model_name: str | None = None) -> float:
    """Sum of all settled P&L. Optionally filtered by model_name."""
    stmt = select(func.coalesce(func.sum(PaperTrade.pnl), 0.0)).where(
        PaperTrade.pnl.isnot(None),
    )
    if model_name is not None:
        stmt = stmt.where(PaperTrade.model_name == model_name)
    return float(session.execute(stmt).scalar_one())


def get_trading_summary(session: Session) -> dict:
    """Aggregate stats for all paper trades."""
    trades = list(
        session.execute(select(PaperTrade).order_by(PaperTrade.created_at.asc())).scalars().all()
    )
    if not trades:
        return {
            "total_trades": 0,
            "open_trades": 0,
            "settled_trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate": None,
            "total_pnl": 0.0,
            "avg_edge": None,
        }

    settled = [t for t in trades if t.outcome is not None]
    wins = [t for t in settled if t.pnl is not None and t.pnl > 0]
    total_pnl = sum(t.pnl for t in settled if t.pnl is not None)
    edges = [abs(t.edge) for t in trades]

    return {
        "total_trades": len(trades),
        "open_trades": len(trades) - len(settled),
        "settled_trades": len(settled),
        "wins": len(wins),
        "losses": len(settled) - len(wins),
        "win_rate": (len(wins) / len(settled)) if settled else None,
        "total_pnl": round(total_pnl, 4),
        "avg_edge": round(sum(edges) / len(edges), 4) if edges else None,
    }
