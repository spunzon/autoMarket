"""Risk parameters for paper trading."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RiskParams:
    """Configurable risk limits for paper trading."""

    edge_threshold: float = 0.03  # min |edge| to trade
    kelly_fraction: float = 0.25  # fractional Kelly multiplier
    max_position_pct: float = 0.05  # max 5% bankroll per trade (conservative for AUC ~0.52)
    max_daily_loss: float = 50.0  # stop after $50 daily loss
    starting_bankroll: float = 1000.0  # virtual dollars
