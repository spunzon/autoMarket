"""Tests for paper_validation_report — go/no-go evaluation logic."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from scripts.paper_validation_report import (
    _auc_manual,
    compute_max_drawdown,
    evaluate_criteria,
    print_report,
)


def _make_trade(
    pnl: float | None = None,
    outcome: int | None = None,
    model_prob: float = 0.65,
    settled_days_ago: int = 1,
) -> SimpleNamespace:
    """Create a fake trade object with the fields used by evaluation."""
    settled = datetime.now(UTC) - timedelta(days=settled_days_ago)
    return SimpleNamespace(
        pnl=pnl,
        outcome=outcome,
        model_prob=model_prob,
        settled_at=settled,
        created_at=settled - timedelta(minutes=5),
    )


class TestZeroTrades:
    def test_insufficient_data(self, capsys):
        results = evaluate_criteria([])
        go = print_report(results, 0, 14)
        assert go is False
        captured = capsys.readouterr()
        assert "INSUFFICIENT DATA" in captured.out


class TestAllCriteriaPass:
    def test_go_verdict(self, capsys):
        # 120 winning trades with good model probs
        trades = []
        for i in range(120):
            # 70 wins, 50 losses → 58.3% win rate, positive P&L
            if i < 70:
                trades.append(_make_trade(pnl=5.0, outcome=1, model_prob=0.70))
            else:
                trades.append(_make_trade(pnl=-3.0, outcome=0, model_prob=0.35))

        results = evaluate_criteria(trades)
        go = print_report(results, len(trades), 14)

        assert go is True
        captured = capsys.readouterr()
        assert "GO" in captured.out
        assert "LIVE_TRADING_ENABLED=true" in captured.out

        # Verify each criterion passed
        for r in results:
            assert r["pass"] is True, f"{r['criterion']} should pass"


class TestFailingWinRate:
    def test_nogo_verdict(self, capsys):
        # 120 trades but only 40% win rate
        trades = []
        for i in range(120):
            if i < 48:  # 40% wins
                trades.append(_make_trade(pnl=5.0, outcome=1, model_prob=0.60))
            else:
                trades.append(_make_trade(pnl=-3.0, outcome=0, model_prob=0.40))

        results = evaluate_criteria(trades)
        go = print_report(results, len(trades), 14)

        assert go is False
        captured = capsys.readouterr()
        assert "NO-GO" in captured.out

        # Win rate should fail
        wr = next(r for r in results if r["criterion"] == "Win rate")
        assert wr["pass"] is False


class TestMaxDrawdown:
    def test_high_drawdown_fails(self):
        # Sequence of losses causing > 30% drawdown
        trades = []
        for _ in range(40):
            trades.append(_make_trade(pnl=-10.0, outcome=0))
        # Drawdown = 400 / 1000 = 40% > 30%

        dd = compute_max_drawdown(trades, 1000.0)
        assert dd > 0.30

    def test_low_drawdown_passes(self):
        trades = []
        for _ in range(10):
            trades.append(_make_trade(pnl=-5.0, outcome=0))
        # Drawdown = 50 / 1000 = 5%

        dd = compute_max_drawdown(trades, 1000.0)
        assert dd <= 0.30


class TestAucManual:
    def test_perfect_separation(self):
        y_true = [1, 1, 1, 0, 0, 0]
        y_score = [0.9, 0.8, 0.7, 0.3, 0.2, 0.1]
        assert _auc_manual(y_true, y_score) == 1.0

    def test_random_gives_half(self):
        # Same scores for both classes → ~0.5
        y_true = [1, 0, 1, 0]
        y_score = [0.5, 0.5, 0.5, 0.5]
        assert _auc_manual(y_true, y_score) == 0.5

    def test_inverted(self):
        y_true = [0, 0, 0, 1, 1, 1]
        y_score = [0.9, 0.8, 0.7, 0.3, 0.2, 0.1]
        assert _auc_manual(y_true, y_score) == 0.0


class TestInsufficientTrades:
    def test_below_threshold(self, capsys):
        # Only 5 trades — below 100 threshold
        trades = [_make_trade(pnl=5.0, outcome=1, model_prob=0.70) for _ in range(5)]
        results = evaluate_criteria(trades)
        go = print_report(results, len(trades), 14)

        assert go is False
        n_trades = next(r for r in results if r["criterion"] == "N trades")
        assert n_trades["pass"] is False
