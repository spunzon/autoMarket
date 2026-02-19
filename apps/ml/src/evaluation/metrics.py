"""Evaluation metrics for BTC direction prediction models."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def accuracy(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Fraction of correct binary predictions."""
    return float(np.mean(y_true == y_pred))


def brier_score(y_true: np.ndarray, y_proba: np.ndarray) -> float:
    """Mean squared error of probability estimates. Lower is better."""
    return float(np.mean((y_true - y_proba) ** 2))


def log_loss(y_true: np.ndarray, y_proba: np.ndarray, eps: float = 1e-15) -> float:
    """Binary cross-entropy loss."""
    p = np.clip(y_proba, eps, 1 - eps)
    return float(-np.mean(y_true * np.log(p) + (1 - y_true) * np.log(1 - p)))


def roc_auc(y_true: np.ndarray, y_proba: np.ndarray) -> float:
    """Area under the ROC curve via the Wilcoxon-Mann-Whitney statistic."""
    from sklearn.metrics import roc_auc_score

    if len(np.unique(y_true)) < 2:
        return 0.5
    return float(roc_auc_score(y_true, y_proba))


@dataclass
class CalibrationBin:
    """Single bin in a calibration curve."""

    predicted_mean: float
    actual_mean: float
    count: int


def calibration_curve(
    y_true: np.ndarray, y_proba: np.ndarray, n_bins: int = 10
) -> list[CalibrationBin]:
    """Compute calibration curve bins."""
    from itertools import pairwise

    bins: list[CalibrationBin] = []
    edges = np.linspace(0, 1, n_bins + 1)
    for lo, hi in pairwise(edges):
        mask = (y_proba >= lo) & (y_proba < hi) if hi < 1.0 else (y_proba >= lo) & (y_proba <= hi)
        count = int(mask.sum())
        if count == 0:
            continue
        bins.append(
            CalibrationBin(
                predicted_mean=float(y_proba[mask].mean()),
                actual_mean=float(y_true[mask].mean()),
                count=count,
            )
        )
    return bins


@dataclass
class EdgeAnalysis:
    """Result of edge analysis vs market probabilities."""

    mean_edge: float
    edge_when_positive: float
    pct_positive_edge: float
    edge_by_bucket: dict[str, float]


def edge_analysis(y_proba: np.ndarray, market_proba: np.ndarray) -> EdgeAnalysis:
    """Analyze model edge relative to market (Polymarket) probabilities."""
    edge = y_proba - market_proba
    pos_mask = edge > 0

    buckets = {"low": (0.0, 0.02), "medium": (0.02, 0.05), "high": (0.05, 1.0)}
    edge_by_bucket = {}
    for name, (lo, hi) in buckets.items():
        bucket_mask = (np.abs(edge) >= lo) & (np.abs(edge) < hi)
        if bucket_mask.sum() > 0:
            edge_by_bucket[name] = float(edge[bucket_mask].mean())

    return EdgeAnalysis(
        mean_edge=float(edge.mean()),
        edge_when_positive=float(edge[pos_mask].mean()) if pos_mask.sum() > 0 else 0.0,
        pct_positive_edge=float(pos_mask.mean()),
        edge_by_bucket=edge_by_bucket,
    )


@dataclass
class ProfitResult:
    """Simulated profit/loss result."""

    total_return: float
    n_bets: int
    win_rate: float
    avg_edge_on_bets: float


def simulate_profit(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    market_proba: np.ndarray,
    kelly_fraction: float = 0.25,
    edge_threshold: float = 0.02,
) -> ProfitResult:
    """Simulate theoretical P&L using fractional Kelly criterion.

    Only bets when model edge > edge_threshold. Assumes binary payout.
    """
    edge = y_proba - market_proba
    bankroll = 1.0
    n_bets = 0
    wins = 0

    edges_on_bets: list[float] = []

    for i in range(len(y_true)):
        if edge[i] < edge_threshold:
            continue

        # Kelly fraction of bankroll
        bet_size = kelly_fraction * edge[i] * bankroll
        bet_size = min(bet_size, bankroll * 0.1)  # Cap at 10% of bankroll

        n_bets += 1
        edges_on_bets.append(float(edge[i]))

        # Binary outcome: bet on up
        if y_true[i] == 1:
            payout = bet_size * (1.0 / market_proba[i] - 1)
            bankroll += payout
            wins += 1
        else:
            bankroll -= bet_size

    return ProfitResult(
        total_return=bankroll - 1.0,
        n_bets=n_bets,
        win_rate=wins / n_bets if n_bets > 0 else 0.0,
        avg_edge_on_bets=float(np.mean(edges_on_bets)) if edges_on_bets else 0.0,
    )


@dataclass
class MetricsSummary:
    """All metrics for a single model evaluation."""

    accuracy: float
    brier_score: float
    log_loss: float
    roc_auc: float


def compute_all_metrics(y_true: np.ndarray, y_proba: np.ndarray) -> MetricsSummary:
    """Compute all standard metrics at once."""
    y_pred = (y_proba > 0.5).astype(int)
    return MetricsSummary(
        accuracy=accuracy(y_true, y_pred),
        brier_score=brier_score(y_true, y_proba),
        log_loss=log_loss(y_true, y_proba),
        roc_auc=roc_auc(y_true, y_proba),
    )
