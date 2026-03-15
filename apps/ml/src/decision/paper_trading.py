"""Paper trading core logic: trade decisions, P&L, summary."""

from __future__ import annotations

from src.decision.risk import RiskParams


def decide_trade(
    model_prob: float,
    market_up_price: float,
    market_down_price: float,
    risk_params: RiskParams,
    daily_pnl: float,
    bankroll: float,
) -> dict | None:
    """Decide whether to place a paper trade.

    Returns a trade dict or None if no trade should be placed.
    """
    edge = model_prob - market_up_price

    if abs(edge) < risk_params.edge_threshold:
        return None  # not enough edge

    if daily_pnl <= -risk_params.max_daily_loss:
        return None  # daily loss limit hit

    if bankroll <= 0:
        return None  # busted

    direction = "up" if edge > 0 else "down"
    entry_price = market_up_price if direction == "up" else market_down_price
    market_prob = market_up_price

    # Proper Kelly criterion for binary markets
    # f* = (p*b - q) / b where p=win prob, b=net payout odds, q=1-p
    # For binary market: b = (1 - entry_price) / entry_price (net odds)
    p = model_prob if direction == "up" else (1 - model_prob)
    b = (1 - entry_price) / entry_price if entry_price > 0 else 1.0
    q = 1 - p
    kelly_raw = max(0, (p * b - q) / b)  # never negative
    kelly_scaled = kelly_raw * risk_params.kelly_fraction
    bet_size = min(
        kelly_scaled * bankroll,
        risk_params.max_position_pct * bankroll,
    )
    bet_size = max(bet_size, 0.01)  # minimum bet

    return {
        "direction": direction,
        "entry_price": entry_price,
        "bet_size": round(bet_size, 4),
        "edge": round(edge, 6),
        "model_prob": round(model_prob, 6),
        "market_prob": round(market_prob, 6),
        "kelly_fraction": round(kelly_scaled, 6),
    }


def compute_pnl(direction: str, entry_price: float, bet_size: float, outcome: int) -> float:
    """Compute P&L for a settled trade.

    outcome: 1=Up won, 0=Down won.
    Polymarket payout: bet_size * (1/entry_price - 1) if won, else -bet_size.
    """
    won = (direction == "up" and outcome == 1) or (direction == "down" and outcome == 0)
    if won:
        return round(bet_size * (1.0 / entry_price - 1.0), 4)
    return round(-bet_size, 4)


def compute_summary(trades: list[dict], risk_params: RiskParams) -> dict:
    """Aggregate stats from a list of trade dicts (with optional pnl field)."""
    if not trades:
        return {
            "total_trades": 0,
            "settled": 0,
            "open": 0,
            "wins": 0,
            "losses": 0,
            "win_rate": None,
            "total_pnl": 0.0,
            "bankroll": risk_params.starting_bankroll,
        }

    settled = [t for t in trades if t.get("pnl") is not None]
    wins = [t for t in settled if t["pnl"] > 0]
    total_pnl = sum(t["pnl"] for t in settled)

    return {
        "total_trades": len(trades),
        "settled": len(settled),
        "open": len(trades) - len(settled),
        "wins": len(wins),
        "losses": len(settled) - len(wins),
        "win_rate": round(len(wins) / len(settled), 4) if settled else None,
        "total_pnl": round(total_pnl, 4),
        "bankroll": round(risk_params.starting_bankroll + total_pnl, 4),
    }
