#!/usr/bin/env python3
"""Paper trading validation report — go/no-go checkpoint for live trading.

Evaluates sm5_logreg_clean paper trades against go-live criteria:
  - Win rate >= 55%
  - P&L total > 0
  - N trades >= 100
  - Max drawdown <= 30%
  - AUC rolling 7d >= 0.58
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from src.data.db.models import PaperTrade
from src.data.db.session import SessionLocal

MODEL_NAME = "sm5_logreg_clean"
STARTING_BANKROLL = 1000.0

# Go-live thresholds
THRESH_WIN_RATE = 0.55
THRESH_PNL = 0.0
THRESH_N_TRADES = 100
THRESH_MAX_DRAWDOWN = 0.30
THRESH_AUC_7D = 0.58


def fetch_trades(session, model_name: str, days: int) -> list:
    """Fetch settled paper trades for the given model in the last N days."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    stmt = (
        select(PaperTrade)
        .where(
            PaperTrade.model_name == model_name,
            PaperTrade.created_at >= cutoff,
            PaperTrade.outcome.isnot(None),
        )
        .order_by(PaperTrade.created_at.asc())
    )
    return list(session.execute(stmt).scalars().all())


def compute_max_drawdown(trades: list, starting_bankroll: float) -> float:
    """Compute max drawdown as fraction of peak equity."""
    equity = starting_bankroll
    peak = equity
    max_dd = 0.0
    for t in trades:
        if t.pnl is not None:
            equity += t.pnl
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
    return max_dd


def compute_auc_rolling_7d(trades: list) -> float | None:
    """Compute AUC from model_prob vs outcome for trades in the last 7 days.

    Returns None if fewer than 10 trades available.
    """
    cutoff = datetime.now(UTC) - timedelta(days=7)
    recent = [
        t for t in trades if t.settled_at and t.settled_at >= cutoff and t.outcome is not None
    ]
    if len(recent) < 10:
        return None

    # Build predictions: model predicts P(up), outcome 1=up, 0=down
    y_true = []
    y_score = []
    for t in recent:
        y_true.append(1 if t.outcome == 1 else 0)
        y_score.append(t.model_prob)

    # Manual AUC computation (avoid sklearn dependency)
    return _auc_manual(y_true, y_score)


def _auc_manual(y_true: list[int], y_score: list[float]) -> float:
    """Compute AUC-ROC using the Wilcoxon-Mann-Whitney statistic."""
    positives = [s for y, s in zip(y_true, y_score) if y == 1]
    negatives = [s for y, s in zip(y_true, y_score) if y == 0]
    if not positives or not negatives:
        return 0.5  # undefined, return chance
    concordant = 0
    tied = 0
    total = len(positives) * len(negatives)
    for p in positives:
        for n in negatives:
            if p > n:
                concordant += 1
            elif p == n:
                tied += 1
    return (concordant + 0.5 * tied) / total


def evaluate_criteria(trades: list) -> list[dict]:
    """Evaluate all go-live criteria. Returns list of criterion results."""
    results = []

    n_trades = len(trades)
    settled = [t for t in trades if t.pnl is not None]
    wins = [t for t in settled if t.pnl > 0]

    # 1. Win rate
    win_rate = len(wins) / len(settled) if settled else 0.0
    results.append(
        {
            "criterion": "Win rate",
            "threshold": f">= {THRESH_WIN_RATE:.0%}",
            "actual": f"{win_rate:.1%}" if settled else "N/A",
            "pass": win_rate >= THRESH_WIN_RATE if settled else False,
        }
    )

    # 2. P&L total
    total_pnl = sum(t.pnl for t in settled if t.pnl is not None)
    results.append(
        {
            "criterion": "P&L total",
            "threshold": f"> ${THRESH_PNL:.2f}",
            "actual": f"${total_pnl:.2f}",
            "pass": total_pnl > THRESH_PNL if settled else False,
        }
    )

    # 3. N trades
    results.append(
        {
            "criterion": "N trades",
            "threshold": f">= {THRESH_N_TRADES}",
            "actual": str(n_trades),
            "pass": n_trades >= THRESH_N_TRADES,
        }
    )

    # 4. Max drawdown
    max_dd = compute_max_drawdown(trades, STARTING_BANKROLL)
    results.append(
        {
            "criterion": "Max drawdown",
            "threshold": f"<= {THRESH_MAX_DRAWDOWN:.0%}",
            "actual": f"{max_dd:.1%}",
            "pass": max_dd <= THRESH_MAX_DRAWDOWN,
        }
    )

    # 5. AUC rolling 7d
    auc = compute_auc_rolling_7d(trades)
    results.append(
        {
            "criterion": "AUC rolling 7d",
            "threshold": f">= {THRESH_AUC_7D:.2f}",
            "actual": f"{auc:.3f}" if auc is not None else "N/A (< 10 trades)",
            "pass": auc >= THRESH_AUC_7D if auc is not None else False,
        }
    )

    return results


def print_report(results: list[dict], n_trades: int, days: int) -> bool:
    """Print the validation report. Returns True if GO."""
    print("=" * 60)
    print(f"  PAPER TRADING VALIDATION REPORT — {MODEL_NAME}")
    print(f"  Period: last {days} days | Settled trades: {n_trades}")
    print("=" * 60)

    if n_trades == 0:
        print("\n  ⚠️  INSUFFICIENT DATA — no settled trades found.")
        print("  Cannot evaluate go-live criteria.")
        print("  Wait for trades to settle and re-run.\n")
        return False

    print(f"\n  {'Criterion':<20} {'Threshold':<15} {'Actual':<20} {'Result'}")
    print("  " + "-" * 70)

    all_pass = True
    for r in results:
        icon = "PASS ✅" if r["pass"] else "FAIL ❌"
        if not r["pass"]:
            all_pass = False
        print(f"  {r['criterion']:<20} {r['threshold']:<15} {r['actual']:<20} {icon}")

    print()
    if all_pass:
        print("  ✅ VERDICT: GO — all criteria met!")
        print()
        print("  To activate live trading:")
        print("  1. Deposit $500 USDC to the Polygon wallet")
        print("  2. Run: docker compose exec ml-api python scripts/setup_wallet.py")
        print("  3. Set LIVE_TRADING_ENABLED=true in docker-compose.yml")
        print("  4. Run: docker compose restart ml-api")
        print("  5. Monitor the first 10 trades manually")
    else:
        failing = [r for r in results if not r["pass"]]
        print(f"  ❌ VERDICT: NO-GO — {len(failing)} criteria not met.")
        print()
        for r in failing:
            print(f"  - {r['criterion']}: {r['actual']} (need {r['threshold']})")
        if n_trades < THRESH_N_TRADES:
            trades_per_day = max(n_trades / max(days, 1), 1)
            remaining = THRESH_N_TRADES - n_trades
            est_days = int(remaining / trades_per_day) + 1
            print(f"\n  Estimated ~{est_days} more days needed for sufficient trades")
        print("  Extend paper trading and re-run this report.")

    print()
    print("=" * 60)
    return all_pass


def main(days: int = 14) -> bool:
    """Run the validation report. Returns True if GO."""
    session = SessionLocal()
    try:
        trades = fetch_trades(session, MODEL_NAME, days)
        results = evaluate_criteria(trades)
        return print_report(results, len(trades), days)
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Paper trading validation report")
    parser.add_argument("--days", type=int, default=14, help="Lookback period in days")
    args = parser.parse_args()
    go = main(args.days)
    sys.exit(0 if go else 1)
