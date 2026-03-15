"""
realistic_paper_trading_tick.py
Worker de paper trading realista para EXP-017 (sm5_logreg_clean).

Restricciones operativas aplicadas:
  - Bet sizing: min(Kelly, MAX_VOL_FRACTION x volumen_actual, MAX_BET_HARD)
  - Market impact: penalización de precio si bet > IMPACT_THRESH x volumen
  - Fee real: 2% sobre ganancias (taker fee Polymarket)
  - Entry via CLOB best_ask cuando disponible

Corre cada 30s. Busca mercados 5m que cierran en 8-12 minutos
(ventana pre-apertura donde precio ≈ 0.50 y hay liquidez emergente).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session

from src.data.db.paper_trade_queries import (
    get_unsettled_trades,
    insert_paper_trade,
    settle_trade,
)
from src.data.db.session import SessionLocal
from src.features.smart_money_5m import (
    FEATURE_NAMES,
    compute_btc_context_features,
    compute_holder_features,
    compute_market_features,
    compute_temporal_features_5m,
)
from src.models.logreg import LogRegPredictor
from src.models.registry import load_active_model

log = logging.getLogger(__name__)

# ── Parámetros de riesgo realistas ───────────────────────────────────────────
MODEL_NAME = "sm5_logreg_clean"
SERIES_ID = "10684"  # 5m BTC markets
EDGE_THRESHOLD = 0.04  # edge mínimo 4% para entrar
KELLY_FRACTION = 0.25
MAX_POSITION_PCT = 0.08  # máx 8% bankroll
MAX_BET_HARD = 50.0  # techo absoluto en $
MIN_BET = 1.0
MAX_VOL_FRACTION = 0.15  # máx 15% del volumen disponible
IMPACT_THRESH = 0.10  # market impact si bet > 10% vol
IMPACT_SPREAD = 0.015  # penalización precio +1.5%
FEE_PCT = 0.02  # 2% sobre ganancias
STARTING_BANKROLL = 1_000.0
WINDOW_MIN_MIN = 6  # mercados que cierran en mín 6 min
WINDOW_MAX_MIN = 14  # y máximo 14 min

# Features excluidas (leakage de PnL temporal)
EXCLUDED = {
    "sm5_pnl_weighted_lean",
    "sm5_avg_pnl_up",
    "sm5_avg_pnl_down",
    "sm5_pnl_divergence",
}
CLEAN_FEATURES = [f for f in FEATURE_NAMES if f not in EXCLUDED]


def _get_bankroll(db: Session) -> float:
    from sqlalchemy import text

    row = db.execute(
        text(
            "SELECT COALESCE(SUM(pnl), 0) FROM paper_trades "
            "WHERE model_name = :m AND settled_at IS NOT NULL"
        ),
        {"m": MODEL_NAME},
    ).fetchone()
    pnl = float(row[0]) if row else 0.0
    return STARTING_BANKROLL + pnl


def _load_model() -> LogRegPredictor | None:
    db = SessionLocal()
    try:
        model = load_active_model(db, MODEL_NAME, LogRegPredictor)
        if model is None:
            log.warning("No active model for %s", MODEL_NAME)
            return None
        return model
    finally:
        db.close()


def _fetch_active_markets(db: Session) -> list[dict]:
    """Mercados 5m que cierran en WINDOW_MIN_MIN - WINDOW_MAX_MIN minutos."""
    from sqlalchemy import text

    now = datetime.now(UTC)
    lo = now + timedelta(minutes=WINDOW_MIN_MIN)
    hi = now + timedelta(minutes=WINDOW_MAX_MIN)
    rows = db.execute(
        text("""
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


def _fetch_holders(db: Session, snapshot_id: int) -> list[dict]:
    from sqlalchemy import text

    rows = db.execute(
        text("""
        SELECT wallet, outcome_index, amount
        FROM polymarket_holder_snapshots
        WHERE snapshot_id = :sid
    """),
        {"sid": snapshot_id},
    ).fetchall()
    return [{"wallet": r[0], "outcome_index": r[1], "amount": float(r[2])} for r in rows]


def _fetch_trader_stats(db: Session, wallets: list[str]) -> dict:
    from sqlalchemy import text

    if not wallets:
        return {}
    rows = db.execute(
        text("""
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


def _fetch_btc_klines(db: Session, end_time: datetime):
    import pandas as pd
    from sqlalchemy import text

    rows = db.execute(
        text("""
        SELECT timestamp, close, volume FROM raw_klines
        WHERE symbol='BTCUSDT' AND interval='5m'
          AND timestamp <= :t
        ORDER BY timestamp DESC LIMIT 20
    """),
        {"t": end_time},
    ).fetchall()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "close", "volume"])
    df = pd.DataFrame(rows, columns=["timestamp", "close", "volume"])
    return df.sort_values("timestamp").reset_index(drop=True)


def _try_clob_price(condition_id: str, direction: str) -> float | None:
    """Intenta obtener best_ask del CLOB de Polymarket."""
    try:
        import json
        import urllib.request

        url = f"https://clob.polymarket.com/book?token_id={condition_id}"
        req = urllib.request.Request(url, headers={"User-Agent": "automarket/1.0"})
        with urllib.request.urlopen(req, timeout=3) as r:
            data = json.loads(r.read())
        asks = data.get("asks", [])
        if asks:
            best_ask = float(min(asks, key=lambda x: float(x["price"]))["price"])
            return best_ask
    except Exception:
        pass
    return None


def compute_features(
    market: dict, holders: list[dict], trader_stats: dict, klines
) -> np.ndarray | None:
    """Computa el vector de features limpias para un mercado."""
    if len(holders) < 2:
        return None

    feats: dict = {}
    feats.update(compute_holder_features(holders, trader_stats))
    feats.update(
        compute_market_features(market["up_price"], market["down_price"], market["volume"])
    )
    feats.update(compute_btc_context_features(klines, market["snapshot_time"]))
    feats.update(compute_temporal_features_5m(market["snapshot_time"]))
    # Evolution: solo 1 snapshot disponible, zeros
    feats.update(
        {
            "sm5_price_momentum": 0.0,
            "sm5_conviction_change": 0.0,
            "sm5_holder_velocity": 0.0,
        }
    )

    row = [feats.get(f, 0.0) or 0.0 for f in CLEAN_FEATURES]
    return np.array([row])


def compute_bet(
    model_prob: float, entry_price: float, volume: float, bankroll: float
) -> tuple | None:
    """Calcula tamaño de apuesta con restricciones realistas."""
    if model_prob > 0.5:
        direction, prob, price = "up", model_prob, entry_price
    else:
        direction, prob, price = "down", 1 - model_prob, 1 - entry_price

    if price <= 0 or price >= 1:
        return None

    payout = (1.0 / price) - 1
    edge = prob * payout - (1 - prob)
    if edge < EDGE_THRESHOLD:
        return None

    # Kelly sizing
    kelly = max(0, (prob - (1 - prob) / payout) / payout) * KELLY_FRACTION
    kelly = min(kelly, MAX_POSITION_PCT)
    bet = bankroll * kelly

    # Límite por volumen
    if volume > 0:
        bet = min(bet, volume * MAX_VOL_FRACTION)

    bet = min(bet, MAX_BET_HARD)
    if bet < MIN_BET:
        return None

    # Market impact
    actual_price = price
    if volume > 0 and bet > volume * IMPACT_THRESH:
        actual_price = min(price + IMPACT_SPREAD, 0.99)

    return direction, actual_price, edge, bet


def run_tick():
    """Un ciclo del worker de paper trading realista."""
    db = SessionLocal()
    try:
        # 1. Liquidar trades resueltos (busca outcome en snapshots)
        unsettled = get_unsettled_trades(db)
        settled_count = 0
        for trade in unsettled:
            if trade.model_name != MODEL_NAME:
                continue
            from sqlalchemy import text as sqlt

            row = db.execute(
                sqlt(
                    "SELECT outcome FROM polymarket_market_snapshots "
                    "WHERE condition_id=:cid AND series_id=:sid AND outcome IS NOT NULL LIMIT 1"
                ),
                {"cid": str(trade.condition_id), "sid": SERIES_ID},
            ).fetchone()
            if row is None:
                continue
            outcome = int(row[0])
            direction = str(trade.direction)
            entry_price = float(trade.entry_price)
            bet_size = float(trade.bet_size)
            won = (direction == "up" and outcome == 1) or (direction == "down" and outcome == 0)
            if won:
                gross = bet_size * ((1.0 / entry_price) - 1)
                pnl = gross * (1 - FEE_PCT)
            else:
                pnl = -bet_size
            settle_trade(db, str(trade.id), outcome, pnl)
            settled_count += 1
        if settled_count:
            log.info("[realistic_pt] Settled %d trades", settled_count)

        # 2. Cargar modelo
        model = _load_model()
        if model is None:
            return

        # 3. Bankroll actual
        bankroll = _get_bankroll(db)

        # 4. Mercados activos en ventana pre-apertura
        markets = _fetch_active_markets(db)
        if not markets:
            return

        log.info("[realistic_pt] %d markets in window, bankroll=$%.2f", len(markets), bankroll)

        # 5. Para cada mercado, predecir y apostar
        placed = 0
        for market in markets:
            snap_id = market["snapshot_id"]
            cid = market["condition_id"]

            holders = _fetch_holders(db, snap_id)
            if len(holders) < 2:
                continue

            wallets = [h["wallet"] for h in holders]
            trader_stats = _fetch_trader_stats(db, wallets)
            klines = _fetch_btc_klines(db, market["snapshot_time"])

            features = compute_features(market, holders, trader_stats, klines)
            if features is None:
                continue

            model_prob = float(model.predict_proba(features)[0])
            volume = market.get("volume") or 0.0

            # Precio de entrada: CLOB si disponible, sino snapshot
            clob_price = _try_clob_price(cid, "up")
            entry_price_raw = clob_price if clob_price else market["up_price"]

            result = compute_bet(model_prob, entry_price_raw, volume, bankroll)
            if result is None:
                continue

            direction, actual_price, edge, bet_size = result
            market_prob = market["up_price"] if direction == "up" else market["down_price"]

            try:
                insert_paper_trade(
                    db,
                    {
                        "condition_id": cid,
                        "market_end_date": market["end_date"],
                        "series_id": SERIES_ID,
                        "model_name": MODEL_NAME,
                        "model_version": 1,
                        "model_prob": model_prob,
                        "market_prob": float(market_prob),
                        "edge": edge,
                        "direction": direction,
                        "entry_price": actual_price,
                        "bet_size": bet_size,
                        "kelly_fraction": KELLY_FRACTION,
                        "features_snapshot": {
                            f: float(features[0][i]) for i, f in enumerate(CLEAN_FEATURES)
                        },
                    },
                )
                placed += 1
                log.info(
                    "[realistic_pt] Trade: %s %s p=%.3f entry=%.3f bet=$%.2f edge=%.3f",
                    cid[:8],
                    direction,
                    model_prob,
                    actual_price,
                    bet_size,
                    edge,
                )
            except Exception as e:
                log.debug("[realistic_pt] Skip %s: %s", cid[:8], e)

        if placed:
            log.info("[realistic_pt] Placed %d trades", placed)

    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_tick()
