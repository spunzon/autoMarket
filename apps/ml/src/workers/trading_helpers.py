"""Shared helpers for paper/live trading workers (data fetching, features, bet sizing)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import text as sqlt
from sqlalchemy.orm import Session

from src.features.smart_money_5m import (
    FEATURE_NAMES,
    compute_basis_features,
    compute_btc_context_features,
    compute_holder_features,
    compute_interaction_features,
    compute_market_features,
    compute_oi_change_features,
    compute_rolling_taker_imbalance,
    compute_taker_volume_features,
    compute_temporal_features_5m,
    compute_vwap_deviation,
)

log = logging.getLogger(__name__)

SERIES_ID = "10684"
EXCLUDED = {
    "sm5_pnl_weighted_lean",
    "sm5_avg_pnl_up",
    "sm5_avg_pnl_down",
    "sm5_pnl_divergence",
}
CLEAN_FEATURES = [f for f in FEATURE_NAMES if f not in EXCLUDED]


def get_outcome_token_ids(condition_id: str) -> tuple[str, str] | None:
    """Fetch (up_token_id, down_token_id) from CLOB API for a condition_id."""
    import requests as _req

    try:
        url = f"https://clob.polymarket.com/markets/{condition_id}"
        r = _req.get(url, timeout=5)
        r.raise_for_status()
        data = r.json()
        tokens = data.get("tokens", [])
        up_token = next(
            (t["token_id"] for t in tokens if t.get("outcome", "").lower() == "up"), None
        )
        down_token = next(
            (t["token_id"] for t in tokens if t.get("outcome", "").lower() == "down"), None
        )
        if up_token and down_token:
            return str(up_token), str(down_token)
    except Exception as e:
        log.warning("Could not fetch token IDs for %s: %s", condition_id[:12], e)
    return None


def fetch_active_markets(
    db: Session,
    window_min: int = 6,
    window_max: int = 14,
) -> list[dict]:
    """Markets closing in window_min - window_max minutes."""
    now = datetime.now(UTC)
    lo = now + timedelta(minutes=window_min)
    hi = now + timedelta(minutes=window_max)
    rows = db.execute(
        sqlt("""
        SELECT DISTINCT ON (condition_id)
            condition_id, end_date,
            CAST(up_price AS float) as up_price,
            CAST(down_price AS float) as down_price,
            CAST(volume AS float) as volume,
            id as snapshot_id,
            snapshot_time
        FROM polymarket_market_snapshots
        WHERE series_id = :sid
          AND end_date BETWEEN :lo AND :hi
          AND outcome IS NULL
        ORDER BY condition_id, snapshot_time DESC
    """),
        {"sid": SERIES_ID, "lo": lo, "hi": hi},
    ).fetchall()
    return [dict(r._mapping) for r in rows]


def fetch_holders(db: Session, snapshot_id: int) -> list[dict]:
    rows = db.execute(
        sqlt("""
        SELECT wallet, outcome_index, amount
        FROM polymarket_holder_snapshots
        WHERE snapshot_id = :sid
    """),
        {"sid": snapshot_id},
    ).fetchall()
    return [{"wallet": r[0], "outcome_index": r[1], "amount": float(r[2])} for r in rows]


def fetch_trader_stats(db: Session, wallets: list[str]) -> dict:
    if not wallets:
        return {}
    rows = db.execute(
        sqlt("""
        SELECT wallet, pnl, vol, rank, verified_badge
        FROM polymarket_trader_stats
        WHERE wallet = ANY(:w)
    """),
        {"w": wallets},
    ).fetchall()
    return {
        r[0]: {
            "pnl": float(r[1]) if r[1] else None,
            "vol": float(r[2]) if r[2] else None,
            "rank": r[3],
            "verified_badge": bool(r[4]),
        }
        for r in rows
    }


def fetch_btc_klines(db: Session, end_time: datetime):
    import pandas as pd

    rows = db.execute(
        sqlt("""
        SELECT timestamp, close, volume, taker_buy_volume, taker_sell_volume FROM raw_klines
        WHERE symbol='BTCUSDT' AND interval='5m'
          AND timestamp <= :t
        ORDER BY timestamp DESC LIMIT 20
    """),
        {"t": end_time},
    ).fetchall()
    cols = ["timestamp", "close", "volume", "taker_buy_volume", "taker_sell_volume"]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows, columns=cols)
    return df.sort_values("timestamp").reset_index(drop=True)


def fetch_perp_klines(db: Session, end_time: datetime):
    import pandas as pd

    rows = db.execute(
        sqlt("""
        SELECT timestamp, close, volume FROM raw_klines
        WHERE symbol='BTCUSDT_PERP' AND interval='5m'
          AND timestamp <= :t
        ORDER BY timestamp DESC LIMIT 20
    """),
        {"t": end_time},
    ).fetchall()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "close", "volume"])
    df = pd.DataFrame(rows, columns=["timestamp", "close", "volume"])
    return df.sort_values("timestamp").reset_index(drop=True)


def try_clob_price(condition_id: str) -> float | None:
    """Attempt to get best_ask from Polymarket CLOB orderbook."""
    try:
        import json
        import urllib.request

        url = f"https://clob.polymarket.com/book?token_id={condition_id}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "automarket/1.0"},
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            data = json.loads(r.read())
        asks = data.get("asks", [])
        if asks:
            return float(min(asks, key=lambda x: float(x["price"]))["price"])
    except Exception:
        pass
    return None


def fetch_oi_data(db: Session, end_time: datetime):
    """Fetch recent open interest data for OI change features."""
    import pandas as pd

    rows = db.execute(
        sqlt("""
        SELECT timestamp, open_interest FROM raw_open_interest
        WHERE symbol='BTCUSDT'
          AND timestamp <= :t
        ORDER BY timestamp DESC LIMIT 60
    """),
        {"t": end_time},
    ).fetchall()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "open_interest"])
    df = pd.DataFrame(rows, columns=["timestamp", "open_interest"])
    return df.sort_values("timestamp").reset_index(drop=True)


def fetch_prev_snapshot(db: Session, condition_id: str, current_snapshot_id: int) -> dict | None:
    """Fetch the snapshot immediately before current_snapshot_id for a given market."""
    row = db.execute(
        sqlt("""
        SELECT id, up_price, volume
        FROM polymarket_market_snapshots
        WHERE condition_id = :cid
          AND id < :sid
        ORDER BY id DESC LIMIT 1
    """),
        {"cid": condition_id, "sid": current_snapshot_id},
    ).fetchone()
    if row is None:
        return None
    return {"id": row[0], "up_price": float(row[1]), "volume": float(row[2] or 0)}


def fetch_prev_holders(db: Session, snapshot_id: int) -> list[dict]:
    """Fetch holders for a previous snapshot."""
    return fetch_holders(db, snapshot_id)


def compute_features(
    market: dict,
    holders: list[dict],
    trader_stats: dict,
    klines,
    db: Session | None = None,
) -> np.ndarray | None:
    """Compute clean feature vector for a market."""
    if len(holders) < 2:
        return None
    feats: dict = {}
    feats.update(compute_holder_features(holders, trader_stats))
    feats.update(
        compute_market_features(
            market["up_price"],
            market["down_price"],
            market["volume"],
        )
    )
    feats.update(compute_btc_context_features(klines, market["snapshot_time"]))

    # Basis features (perp vs spot)
    perp_klines = fetch_perp_klines(db, market["snapshot_time"]) if db is not None else None
    feats.update(compute_basis_features(klines, perp_klines, market["snapshot_time"]))
    feats.update(compute_taker_volume_features(klines, market["snapshot_time"]))
    feats.update(compute_rolling_taker_imbalance(klines, market["snapshot_time"]))
    feats.update(compute_vwap_deviation(klines, market["snapshot_time"]))

    # OI change features
    oi_data = fetch_oi_data(db, market["snapshot_time"]) if db is not None else None
    feats.update(compute_oi_change_features(oi_data, market["snapshot_time"]))

    feats.update(compute_temporal_features_5m(market["snapshot_time"]))

    # Compute momentum features from previous snapshot when available
    price_momentum = 0.0
    conviction_change = 0.0
    holder_velocity = 0.0

    if db is not None:
        prev = fetch_prev_snapshot(db, market["condition_id"], market["snapshot_id"])
        if prev is not None:
            price_momentum = market["up_price"] - prev["up_price"]
            prev_holders = fetch_prev_holders(db, prev["id"])
            if prev_holders:
                prev_holder_feats = compute_holder_features(prev_holders, trader_stats)
                conviction_change = feats.get("sm5_up_concentration", 0.0) - prev_holder_feats.get(
                    "sm5_up_concentration", 0.0
                )
                holder_velocity = len(holders) - len(prev_holders)

    feats.update(
        {
            "sm5_price_momentum": price_momentum,
            "sm5_conviction_change": conviction_change,
            "sm5_holder_velocity": holder_velocity,
        }
    )
    feats.update(compute_interaction_features(feats))
    row = [feats.get(f, 0.0) or 0.0 for f in CLEAN_FEATURES]
    return np.array([row])


def compute_bet(
    model_prob: float,
    entry_price: float,
    volume: float,
    bankroll: float,
    *,
    edge_threshold: float = 0.04,
    kelly_fraction: float = 0.25,
    max_position_pct: float = 0.08,
    max_bet_hard: float = 50.0,
    min_bet: float = 1.0,
    max_vol_fraction: float = 0.15,
    impact_thresh: float = 0.10,
    impact_spread: float = 0.015,
) -> tuple | None:
    """Calculate bet size with realistic constraints. Returns None if no bet."""
    if model_prob > 0.5:
        direction, prob, price = "up", model_prob, entry_price
    else:
        direction, prob, price = "down", 1 - model_prob, 1 - entry_price

    if price <= 0 or price >= 1:
        return None

    payout = (1.0 / price) - 1
    edge = prob * payout - (1 - prob)
    if edge < edge_threshold:
        return None

    kelly = max(0, (prob - (1 - prob) / payout) / payout) * kelly_fraction
    kelly = min(kelly, max_position_pct)
    bet = bankroll * kelly

    if volume > 0:
        bet = min(bet, volume * max_vol_fraction)

    bet = min(bet, max_bet_hard)
    # Polymarket minimum is 5 tokens; convert to USD at current price
    # e.g. at price=0.495 → 5 * 0.495 = $2.475 minimum
    dynamic_min = max(min_bet, round(5 * price + 0.01, 2))
    if bet < dynamic_min:
        return None

    actual_price = price
    if volume > 0 and bet > volume * impact_thresh:
        actual_price = min(price + impact_spread, 0.99)

    return direction, actual_price, edge, bet
