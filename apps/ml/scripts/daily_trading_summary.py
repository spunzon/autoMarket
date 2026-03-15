#!/usr/bin/env python3
"""Daily trading summary — generates P&L report for Telegram notification.

Shows paper + live trading results for today, including:
- Trades count and win rate
- P&L (paper vs live)
- Bankroll
- Backtest comparison
- Model drift (AUC rolling 7d)
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from src.data.db.models import LiveTrade, PaperTrade
from src.data.db.session import SessionLocal
from src.trading.notifier import TelegramNotifier

log = logging.getLogger(__name__)

MODEL_NAME = "sm5_logreg_clean"
STARTING_BANKROLL = 1000.0
BACKTEST_DAILY_PNL = 950.0  # Expected $/day from backtest with $1000 bankroll


def _today_start() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def get_paper_stats(session) -> dict:
    """Get paper trading stats for today."""
    today = _today_start()

    # Today's settled trades
    stmt = select(PaperTrade).where(
        PaperTrade.model_name == MODEL_NAME,
        PaperTrade.settled_at.isnot(None),
        PaperTrade.settled_at >= today,
    )
    today_trades = list(session.execute(stmt).scalars().all())

    wins = [t for t in today_trades if t.pnl is not None and t.pnl > 0]
    pnl_today = sum(t.pnl for t in today_trades if t.pnl is not None)
    win_rate = len(wins) / len(today_trades) if today_trades else 0.0

    # Total bankroll
    total_pnl_stmt = select(func.coalesce(func.sum(PaperTrade.pnl), 0.0)).where(
        PaperTrade.model_name == MODEL_NAME,
        PaperTrade.pnl.isnot(None),
    )
    total_pnl = float(session.execute(total_pnl_stmt).scalar_one())
    bankroll = STARTING_BANKROLL + total_pnl

    return {
        "trades": len(today_trades),
        "wins": len(wins),
        "win_rate": win_rate,
        "pnl_today": round(pnl_today, 2),
        "bankroll": round(bankroll, 2),
    }


def get_live_stats(session) -> dict:
    """Get live trading stats for today (real trades only)."""
    today = _today_start()

    stmt = select(LiveTrade).where(
        LiveTrade.model_name == MODEL_NAME,
        LiveTrade.settled_at.isnot(None),
        LiveTrade.settled_at >= today,
        LiveTrade.is_dry_run.is_(False),
    )
    today_trades = list(session.execute(stmt).scalars().all())

    wins = [t for t in today_trades if t.pnl is not None and t.pnl > 0]
    pnl_today = sum(t.pnl for t in today_trades if t.pnl is not None)
    win_rate = len(wins) / len(today_trades) if today_trades else 0.0

    # Live bankroll (total settled P&L of real trades)
    total_pnl_stmt = select(func.coalesce(func.sum(LiveTrade.pnl), 0.0)).where(
        LiveTrade.model_name == MODEL_NAME,
        LiveTrade.pnl.isnot(None),
        LiveTrade.is_dry_run.is_(False),
    )
    total_pnl = float(session.execute(total_pnl_stmt).scalar_one())

    return {
        "trades": len(today_trades),
        "wins": len(wins),
        "win_rate": win_rate,
        "pnl_today": round(pnl_today, 2),
        "bankroll": round(500.0 + total_pnl, 2),  # $500 live capital
    }


def compute_auc_7d(session) -> float | None:
    """AUC rolling 7 days for paper trades (model drift indicator)."""
    cutoff = datetime.now(UTC) - timedelta(days=7)
    stmt = select(PaperTrade).where(
        PaperTrade.model_name == MODEL_NAME,
        PaperTrade.outcome.isnot(None),
        PaperTrade.settled_at.isnot(None),
        PaperTrade.settled_at >= cutoff,
    )
    trades = list(session.execute(stmt).scalars().all())
    if len(trades) < 10:
        return None

    from scripts.paper_validation_report import _auc_manual

    y_true = [1 if t.outcome == 1 else 0 for t in trades]
    y_score = [t.model_prob for t in trades]
    return _auc_manual(y_true, y_score)


def generate_summary() -> str:
    """Generate the daily summary text."""
    session = SessionLocal()
    try:
        paper = get_paper_stats(session)
        live = get_live_stats(session)
        auc = compute_auc_7d(session)

        today_str = datetime.now(UTC).strftime("%Y-%m-%d")
        total_pnl = paper["pnl_today"] + live["pnl_today"]

        lines = [
            f"📊 *Daily Trading Summary — {today_str}*",
            "",
            "*Paper Trading:*",
            f"  Trades: {paper['trades']} (W: {paper['wins']})",
            f"  Win rate: {paper['win_rate']:.1%}",
            f"  P&L today: ${paper['pnl_today']:+.2f}",
            f"  Bankroll: ${paper['bankroll']:.2f}",
            "",
        ]

        if live["trades"] > 0:
            lines.extend(
                [
                    "*Live Trading:*",
                    f"  Trades: {live['trades']} (W: {live['wins']})",
                    f"  Win rate: {live['win_rate']:.1%}",
                    f"  P&L today: ${live['pnl_today']:+.2f}",
                    f"  Bankroll: ${live['bankroll']:.2f}",
                    "",
                ]
            )
        else:
            lines.extend(
                [
                    "*Live Trading:* inactive",
                    "",
                ]
            )

        # Backtest comparison
        pnl_vs_backtest = total_pnl - BACKTEST_DAILY_PNL
        lines.extend(
            [
                f"*Total P&L today:* ${total_pnl:+.2f}",
                f"*vs Backtest expected:* ${BACKTEST_DAILY_PNL:.0f}/day ({pnl_vs_backtest:+.2f})",
                "",
            ]
        )

        # Model drift
        if auc is not None:
            drift_icon = "✅" if auc >= 0.58 else "⚠️"
            lines.append(f"*Model AUC 7d:* {auc:.3f} {drift_icon}")
        else:
            lines.append("*Model AUC 7d:* N/A (< 10 trades)")

        return "\n".join(lines)
    finally:
        session.close()


def main() -> None:
    """Generate and send daily summary."""
    summary = generate_summary()
    print(summary)
    print()

    notifier = TelegramNotifier()
    if notifier.enabled:
        notifier._send(summary)
        print("[Sent via Telegram]")
    else:
        print("[Telegram not configured — printed only]")


if __name__ == "__main__":
    main()
