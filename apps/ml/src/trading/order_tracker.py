"""DB helpers for live trade lifecycle (insert, update, settle, query)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from src.data.db.models import LiveTrade

logger = logging.getLogger(__name__)


def insert_live_trade(session: Session, order_data: dict) -> str:
    """Insert a live trade record. Returns the trade id (UUID str)."""
    trade_id = uuid.uuid4()
    trade = LiveTrade(id=trade_id, **order_data)
    session.add(trade)
    session.commit()
    trade_id_str = str(trade_id)
    logger.info(
        "Inserted live trade %s order=%s cond=%s",
        trade_id_str,
        order_data.get("order_id"),
        order_data.get("condition_id"),
    )
    return trade_id_str


def update_fill_status(
    session: Session,
    order_id: str,
    filled_size: float,
    avg_price: float,
    status: str,
) -> None:
    """Update fill information for an order."""
    session.execute(
        update(LiveTrade)
        .where(LiveTrade.order_id == order_id)
        .values(
            filled_size=filled_size,
            avg_fill_price=avg_price,
            status=status,
        )
    )
    session.commit()
    logger.info(
        "Updated order %s: status=%s filled=%.4f avg_price=%.4f",
        order_id,
        status,
        filled_size,
        avg_price,
    )


def settle_live_trade(
    session: Session,
    trade_id: str,
    outcome: int,
    pnl: float,
) -> None:
    """Settle a live trade with outcome and P&L."""
    tid = uuid.UUID(trade_id) if isinstance(trade_id, str) else trade_id
    session.execute(
        update(LiveTrade)
        .where(LiveTrade.id == tid)
        .values(outcome=outcome, pnl=pnl, settled_at=datetime.now(UTC), status="settled")
    )
    session.commit()
    logger.info("Settled trade %s: outcome=%d pnl=%.4f", trade_id, outcome, pnl)


def get_open_trades(
    session: Session, model_name: str | None = None
) -> list[LiveTrade]:
    """Return trades with status pending or open."""
    stmt = select(LiveTrade).where(
        LiveTrade.status.in_(["pending", "open"])
    )
    if model_name is not None:
        stmt = stmt.where(LiveTrade.model_name == model_name)
    return list(session.execute(stmt).scalars().all())


def get_unsettled_trades(
    session: Session, model_name: str | None = None
) -> list[LiveTrade]:
    """Return filled/open/LIVE trades that have no outcome yet."""
    stmt = select(LiveTrade).where(
        LiveTrade.status.in_(["filled", "open", "LIVE", "pending"]),
        LiveTrade.outcome.is_(None),
    )
    if model_name is not None:
        stmt = stmt.where(LiveTrade.model_name == model_name)
    return list(session.execute(stmt).scalars().all())


def get_daily_pnl(
    session: Session, model_name: str | None = None
) -> float:
    """Sum of settled P&L for today (UTC), only real trades (not dry run)."""
    today_start = datetime.now(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    stmt = select(func.coalesce(func.sum(LiveTrade.pnl), 0.0)).where(
        LiveTrade.settled_at.isnot(None),
        LiveTrade.settled_at >= today_start,
        LiveTrade.is_dry_run.is_(False),
    )
    if model_name is not None:
        stmt = stmt.where(LiveTrade.model_name == model_name)
    return float(session.execute(stmt).scalar_one())


def get_total_pnl(
    session: Session, model_name: str | None = None
) -> float:
    """Sum of all settled P&L, only real trades (not dry run)."""
    stmt = select(func.coalesce(func.sum(LiveTrade.pnl), 0.0)).where(
        LiveTrade.pnl.isnot(None),
        LiveTrade.is_dry_run.is_(False),
    )
    if model_name is not None:
        stmt = stmt.where(LiveTrade.model_name == model_name)
    return float(session.execute(stmt).scalar_one())
