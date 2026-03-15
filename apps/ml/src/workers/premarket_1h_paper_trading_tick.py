"""Pre-market 1h paper trading tick — runs every 1 minute.

Predicts BEFORE the hourly market window opens using holder positioning,
BTC context, temporal features, and optional new features (funding, L/S,
basis, ETH/BTC). Places trades 2-15min before market open.

Coexists with premarket_5m and sm5_lightgbm via distinct MODEL_NAME.
Each model has independent bankroll and daily loss tracking.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.data.collectors.polymarket import PolymarketCollector
from src.data.collectors.smart_money import BTC_HOURLY_SERIES_ID, SmartMoneyCollector
from src.data.db.paper_trade_queries import (
    get_daily_pnl,
    get_total_settled_pnl,
    get_unsettled_trades,
    insert_paper_trade,
    trade_exists,
)
from src.data.db.session import SessionLocal
from src.decision.paper_trading import compute_pnl, decide_trade
from src.decision.risk import RiskParams
from src.features.premarket_1h import (
    compute_basis_1h_features,
    compute_eth_btc_features,
    compute_funding_features,
    compute_ls_features,
)
from src.features.premarket_5m import compute_premarket_features
from src.models.gradient_boost import GradientBoostPredictor
from src.models.registry import load_active_model

logger = logging.getLogger(__name__)

MODEL_NAME = "premarket_1h"
SERIES_ID = BTC_HOURLY_SERIES_ID
MARKET_DURATION_MIN = 60
PRE_OPEN_WINDOW_EARLY_S = 900  # 15 minutes before open
PRE_OPEN_WINDOW_LATE_S = 120  # 2 minutes before open


async def premarket_1h_paper_trading_tick() -> None:
    """Every 1 min: predict on hourly markets about to open, settle resolved."""
    session = SessionLocal()
    try:
        model_or_none = load_active_model(session, MODEL_NAME, GradientBoostPredictor)
    finally:
        session.close()

    if model_or_none is None:
        logger.debug("premarket_1h_tick: no active model '%s', skipping", MODEL_NAME)
        return

    model: GradientBoostPredictor = model_or_none  # type: ignore[assignment]

    collector = SmartMoneyCollector(series_id=SERIES_ID)
    try:
        markets = await collector.fetch_active_markets()
    except Exception:
        logger.exception("premarket_1h_tick: failed to fetch active markets")
        return

    now = datetime.now(UTC)
    risk_params = RiskParams()
    traded = 0

    for market in markets:
        try:
            placed = await _process_market(market, model, now, risk_params)
            if placed:
                traded += 1
        except Exception:
            logger.exception("premarket_1h_tick: error on %s", market.get("conditionId", "?"))

    await _settle_trades(collector)
    logger.info("premarket_1h_tick: done — %d markets, %d traded", len(markets), traded)


async def _process_market(
    market: dict,
    model: GradientBoostPredictor,
    now: datetime,
    risk_params: RiskParams,
) -> bool:
    """Evaluate a single hourly market for pre-market paper trading."""
    end_date_str = market.get("endDate", "")
    if not end_date_str:
        return False

    end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
    market_open_time = end_date - timedelta(minutes=MARKET_DURATION_MIN)
    time_until_open = (market_open_time - now).total_seconds()

    # Window: 2-15 min before open (CLOB has real prices)
    if not (PRE_OPEN_WINDOW_LATE_S <= time_until_open <= PRE_OPEN_WINDOW_EARLY_S):
        return False

    condition_id = market["conditionId"]

    session = SessionLocal()
    try:
        if trade_exists(session, condition_id, MODEL_NAME):
            return False

        # Base features (holder + market + BTC context + temporal)
        features = compute_premarket_features(
            now,
            session,
            condition_id=condition_id,
            series_id=SERIES_ID,
            market_duration_min=MARKET_DURATION_MIN,
        )
        if features is None:
            logger.debug("premarket_1h_tick: no features for %s", condition_id)
            return False

        # Compute new feature groups if model needs them
        model_feats = set(model.feature_names)
        features.update(_compute_extra_features(session, now, model_feats))

        x_input = np.array([[features.get(name, 0.0) for name in model.feature_names]])
        proba = model.predict_proba(x_input)[0]

        # CLOB prices only
        up_token_id = market.get("up_token_id", "")
        down_token_id = market.get("down_token_id", "")
        if not (up_token_id and down_token_id):
            return False
        try:
            poly = PolymarketCollector()
            up_book = await poly.fetch_orderbook(up_token_id)
            down_book = await poly.fetch_orderbook(down_token_id)
            market_up_price = up_book["best_ask"]
            market_down_price = down_book["best_ask"]
            if market_up_price <= 0 or market_down_price <= 0:
                return False
        except Exception:
            logger.warning("premarket_1h_tick: CLOB fetch failed for %s", condition_id)
            return False

        daily_pnl = get_daily_pnl(session, model_name=MODEL_NAME)
        total_settled = get_total_settled_pnl(session, model_name=MODEL_NAME)
        bankroll = risk_params.starting_bankroll + total_settled

        trade = decide_trade(
            model_prob=float(proba),
            market_up_price=market_up_price,
            market_down_price=market_down_price,
            risk_params=risk_params,
            daily_pnl=daily_pnl,
            bankroll=bankroll,
        )
        if trade is None:
            return False

        from src.data.db.models import ModelRegistry

        entry = (
            session.query(ModelRegistry)
            .filter(ModelRegistry.model_name == MODEL_NAME, ModelRegistry.is_active.is_(True))
            .first()
        )
        model_version = entry.version if entry else 0

        insert_paper_trade(
            session,
            {
                "condition_id": condition_id,
                "market_end_date": end_date,
                "series_id": SERIES_ID,
                "model_name": MODEL_NAME,
                "model_version": model_version,
                "model_prob": trade["model_prob"],
                "market_prob": trade["market_prob"],
                "edge": trade["edge"],
                "direction": trade["direction"],
                "entry_price": trade["entry_price"],
                "bet_size": trade["bet_size"],
                "kelly_fraction": trade["kelly_fraction"],
                "features_snapshot": features,
            },
        )
        logger.info(
            "premarket_1h_tick: placed %s on %s (edge=%.4f, size=%.2f)",
            trade["direction"],
            condition_id,
            trade["edge"],
            trade["bet_size"],
        )
        return True
    finally:
        session.close()


def _compute_extra_features(session, now: datetime, model_feats: set[str]) -> dict[str, float]:
    """Compute new 1h features only if the active model uses them."""
    extra: dict[str, float | None] = {}
    p = "p1h_"

    if any(f.startswith(f"{p}funding") for f in model_feats):
        rows = session.execute(
            text(
                "SELECT timestamp, funding_rate FROM raw_funding "
                "WHERE symbol='BTCUSDT' AND timestamp <= :t "
                "ORDER BY timestamp DESC LIMIT 50"
            ),
            {"t": now},
        ).fetchall()
        df = pd.DataFrame(rows[::-1], columns=["timestamp", "funding_rate"]) if rows else None
        extra.update(compute_funding_features(df, now))

    if any(f.startswith(f"{p}ls") for f in model_feats):
        rows = session.execute(
            text(
                "SELECT timestamp, ls_ratio as long_short_ratio FROM raw_long_short "
                "WHERE symbol='BTCUSDT' AND source='top_account' AND timestamp <= :t "
                "ORDER BY timestamp DESC LIMIT 50"
            ),
            {"t": now},
        ).fetchall()
        df = pd.DataFrame(rows[::-1], columns=["timestamp", "long_short_ratio"]) if rows else None
        extra.update(compute_ls_features(df, now))

    if any(f.startswith(f"{p}btc_basis") or f.startswith(f"{p}btc_funding") for f in model_feats):
        spot = _load_recent_1h("BTCUSDT", session, now)
        perp = _load_recent_1h("BTCUSDT_PERP", session, now)
        extra.update(compute_basis_1h_features(spot, perp, now))

    if any(f.startswith(f"{p}eth_btc") for f in model_feats):
        spot = _load_recent_1h("BTCUSDT", session, now)
        eth = _load_recent_1h("ETHUSDT", session, now)
        extra.update(compute_eth_btc_features(spot, eth, now))

    return {k: v or 0.0 for k, v in extra.items()}


def _load_recent_1h(symbol: str, session, now: datetime) -> pd.DataFrame:
    """Load last 30 1h klines for a symbol."""
    rows = session.execute(
        text(
            "SELECT timestamp, close, volume FROM raw_klines "
            "WHERE symbol=:s AND interval='1h' AND timestamp <= :t "
            "ORDER BY timestamp DESC LIMIT 30"
        ),
        {"s": symbol, "t": now},
    ).fetchall()
    if not rows:
        return pd.DataFrame(columns=["timestamp", "close", "volume"])
    return pd.DataFrame(rows[::-1], columns=["timestamp", "close", "volume"])


async def _settle_trades(collector: SmartMoneyCollector) -> None:
    """Settle open trades whose markets have ended."""
    session = SessionLocal()
    try:
        unsettled = get_unsettled_trades(session)
        if not unsettled:
            return

        for trade in unsettled:
            if str(trade.model_name) != MODEL_NAME:
                continue
            try:
                outcome = await collector.fetch_market_outcome(str(trade.condition_id))
                if outcome is None:
                    continue

                pnl = compute_pnl(
                    str(trade.direction),
                    float(trade.entry_price),
                    float(trade.bet_size),
                    outcome,
                )
                from src.data.db.paper_trade_queries import settle_trade

                settle_trade(session, str(trade.id), outcome, pnl)
                logger.info(
                    "premarket_1h_tick: settled %s -> outcome=%d, pnl=%.4f",
                    trade.condition_id,
                    outcome,
                    pnl,
                )
            except Exception:
                logger.warning("premarket_1h_tick: failed to settle %s", trade.condition_id)
    finally:
        session.close()
