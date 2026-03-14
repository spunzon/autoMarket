"""Pre-market paper trading tick — runs every 1 minute.

Predicts BEFORE the 5-minute market window opens using only BTC context +
temporal features (7 features from klines). Places trades 0-60s before market
open, so we enter at the opening orderbook when liquidity is fresh.

Coexists with the existing paper_trading_tick (sm5_lightgbm) via distinct
MODEL_NAME — the DB unique constraint is on (condition_id, model_name).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import numpy as np

from src.data.collectors.polymarket import PolymarketCollector
from src.data.collectors.smart_money import BTC_5M_SERIES_ID, SmartMoneyCollector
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
from src.features.premarket_5m import PREMARKET_FEATURE_NAMES, compute_premarket_features
from src.models.gradient_boost import GradientBoostPredictor
from src.models.registry import load_active_model

logger = logging.getLogger(__name__)

MODEL_NAME = "premarket_5m"
PRE_OPEN_WINDOW_S = 60  # bet within 60s before market opens


async def premarket_paper_trading_tick() -> None:
    """Every 1 min: predict on markets about to open, settle resolved."""
    session = SessionLocal()
    try:
        model_or_none = load_active_model(session, MODEL_NAME, GradientBoostPredictor)
    finally:
        session.close()

    if model_or_none is None:
        logger.debug("premarket_tick: no active model '%s', skipping", MODEL_NAME)
        return

    model: GradientBoostPredictor = model_or_none  # type: ignore[assignment]

    collector = SmartMoneyCollector(series_id=BTC_5M_SERIES_ID)
    try:
        markets = await collector.fetch_active_markets()
    except Exception:
        logger.exception("premarket_tick: failed to fetch active markets")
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
            logger.exception("premarket_tick: error on market %s", market.get("conditionId", "?"))

    # Settle open trades (reuse same pattern as paper_trading_tick)
    await _settle_trades(collector)

    logger.info("premarket_tick: done — %d markets, %d traded", len(markets), traded)


async def _process_market(
    market: dict,
    model: GradientBoostPredictor,
    now: datetime,
    risk_params: RiskParams,
) -> bool:
    """Evaluate a single market for pre-market paper trading.

    Returns True if a trade was placed.
    """
    end_date_str = market.get("endDate", "")
    if not end_date_str:
        return False

    end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
    market_open_time = end_date - timedelta(minutes=5)
    time_until_open = (market_open_time - now).total_seconds()

    if not (0 <= time_until_open <= PRE_OPEN_WINDOW_S):
        return False

    condition_id = market["conditionId"]

    session = SessionLocal()
    try:
        if trade_exists(session, condition_id, MODEL_NAME):
            return False

        # Use `now` for features since we're before market open
        features = compute_premarket_features(now, session, condition_id=condition_id)
        if features is None:
            logger.debug("premarket_tick: no features for %s", condition_id)
            return False

        x_input = np.array([[features[name] for name in PREMARKET_FEATURE_NAMES]])
        proba = model.predict_proba(x_input)[0]

        # CLOB prices only — skip if unavailable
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
                logger.debug("premarket_tick: no CLOB asks for %s", condition_id)
                return False
        except Exception:
            logger.warning("premarket_tick: CLOB fetch failed for %s, skip", condition_id)
            return False

        # Risk check — isolated per model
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
                "series_id": BTC_5M_SERIES_ID,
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
            "premarket_tick: placed %s trade on %s (edge=%.4f, size=%.2f)",
            trade["direction"],
            condition_id,
            trade["edge"],
            trade["bet_size"],
        )
        return True
    finally:
        session.close()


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
                    str(trade.direction), float(trade.entry_price), float(trade.bet_size), outcome
                )
                from src.data.db.paper_trade_queries import settle_trade

                settle_trade(session, str(trade.id), outcome, pnl)
                logger.info(
                    "premarket_tick: settled %s -> outcome=%d, pnl=%.4f",
                    trade.condition_id,
                    outcome,
                    pnl,
                )
            except Exception:
                logger.warning("premarket_tick: failed to settle %s", trade.condition_id)
    finally:
        session.close()
