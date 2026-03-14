"""Risk management: circuit breakers, position limits, daily loss caps."""

from __future__ import annotations

import logging
import os

from sqlalchemy.orm import Session

from src.trading.order_tracker import get_daily_pnl, get_open_trades

logger = logging.getLogger(__name__)


class RiskManager:
    """Enforces trading limits read from environment variables."""

    def __init__(self) -> None:
        self.enabled = os.environ.get(
            "LIVE_TRADING_ENABLED", "false"
        ).lower() == "true"
        self.daily_limit_usd = float(
            os.environ.get("LIVE_TRADING_DAILY_LIMIT_USD", "50")
        )
        self.max_open_trades = int(
            os.environ.get("LIVE_TRADING_MAX_OPEN_TRADES", "5")
        )
        self.max_bet_usd = float(
            os.environ.get("LIVE_TRADING_MAX_BET_USD", "25")
        )
        self._circuit_breaker_active = False
        self._circuit_breaker_reason: str | None = None

    def can_place_trade(
        self, session: Session, bet_size: float
    ) -> tuple[bool, str]:
        """Check all risk constraints. Returns (allowed, reason)."""
        if not self.enabled:
            return False, "LIVE_TRADING_ENABLED is false"

        if self._circuit_breaker_active:
            return False, f"circuit breaker active: {self._circuit_breaker_reason}"

        if bet_size > self.max_bet_usd:
            return False, f"bet_size ${bet_size:.2f} exceeds max ${self.max_bet_usd:.2f}"

        daily_pnl = get_daily_pnl(session)
        if daily_pnl <= -self.daily_limit_usd:
            return False, (
                f"daily loss ${daily_pnl:.2f} hit limit "
                f"-${self.daily_limit_usd:.2f}"
            )

        open_trades = get_open_trades(session)
        if len(open_trades) >= self.max_open_trades:
            return False, (
                f"{len(open_trades)} open trades, max is {self.max_open_trades}"
            )

        return True, "ok"

    def get_daily_pnl(self, session: Session) -> float:
        """Proxy to order_tracker.get_daily_pnl."""
        return get_daily_pnl(session)

    def get_exposure_summary(self, session: Session) -> dict:
        """Current risk metrics snapshot."""
        open_trades = get_open_trades(session)
        daily_pnl = get_daily_pnl(session)
        total_exposure = sum(
            (t.filled_size or t.requested_size) for t in open_trades
        )
        return {
            "enabled": self.enabled,
            "circuit_breaker_active": self._circuit_breaker_active,
            "daily_pnl": daily_pnl,
            "daily_limit_usd": self.daily_limit_usd,
            "open_trades": len(open_trades),
            "max_open_trades": self.max_open_trades,
            "total_exposure_usd": total_exposure,
            "max_bet_usd": self.max_bet_usd,
        }

    def trigger_circuit_breaker(self, reason: str) -> None:
        """Activate circuit breaker (in-memory flag, does not modify env)."""
        self._circuit_breaker_active = True
        self._circuit_breaker_reason = reason
        logger.critical("CIRCUIT BREAKER triggered: %s", reason)
