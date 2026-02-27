"""Paper trading tick — runs every 1 minute.

Predicts on markets closing soon, places paper trades, settles resolved ones.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import numpy as np

from src.data.collectors.polymarket import PolymarketCollector
from src.data.collectors.smart_money import BTC_5M_SERIES_ID, SmartMoneyCollector
from src.data.db.paper_trade_queries import (
    get_daily_pnl,
    get_unsettled_trades,
    insert_paper_trade,
    trade_exists,
)
from src.data.db.session import SessionLocal
from src.decision.inference import compute_features_for_market
from src.decision.paper_trading import compute_pnl, decide_trade
from src.decision.risk import RiskParams
from src.features.smart_money_5m import FEATURE_NAMES
from src.models.gradient_boost import GradientBoostPredictor
from src.models.registry import load_active_model

logger = logging.getLogger(__name__)

MODEL_NAME = "sm5_lightgbm"
CLOSE_WINDOW_MIN_S = 30  # market closing in at least 30s
CLOSE_WINDOW_MAX_S = 90  # market closing in at most 90s


async def paper_trading_tick() -> None:
    """Every 1 min: predict markets closing soon, place paper trades, settle."""
    # 1) Load active model
    session = SessionLocal()
    try:
        model_or_none = load_active_model(session, MODEL_NAME, GradientBoostPredictor)
    finally:
        session.close()

    if model_or_none is None:
        logger.debug("paper_trading_tick: no active model '%s', skipping", MODEL_NAME)
        return

    model: GradientBoostPredictor = model_or_none  # type: ignore[assignment]

    # 2) Fetch active 5m markets
    collector = SmartMoneyCollector(series_id=BTC_5M_SERIES_ID)
    try:
        markets = await collector.fetch_active_markets()
    except Exception:
        logger.exception("paper_trading_tick: failed to fetch active markets")
        return

    now = datetime.now(UTC)
    risk_params = RiskParams()

    # 3) For each market closing in 30-90 seconds, predict and maybe trade
    for market in markets:
        try:
            await _process_market(market, model, now, risk_params)
        except Exception:
            logger.exception(
                "paper_trading_tick: error on market %s",
                market.get("conditionId", "?"),
            )

    # 4) Settle open trades
    await _settle_trades(collector)

    logger.info("paper_trading_tick: done — %d markets evaluated", len(markets))


async def _process_market(
    market: dict,
    model: GradientBoostPredictor,
    now: datetime,
    risk_params: RiskParams,
) -> None:
    """Evaluate a single market for paper trading."""
    end_date_str = market.get("endDate", "")
    if not end_date_str:
        return

    end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
    time_to_close = (end_date - now).total_seconds()

    if not (CLOSE_WINDOW_MIN_S <= time_to_close <= CLOSE_WINDOW_MAX_S):
        return

    condition_id = market["conditionId"]

    session = SessionLocal()
    try:
        if trade_exists(session, condition_id, MODEL_NAME):
            return

        # Compute features
        features = compute_features_for_market(condition_id, end_date, session)
        if features is None:
            logger.debug("paper_trading_tick: no features for %s", condition_id)
            return

        # Predict
        x_input = np.array([[features[name] for name in FEATURE_NAMES]])
        proba = model.predict_proba(x_input)[0]

        # Get market prices — prefer CLOB best_ask over Gamma mid-prices
        market_up_price = market.get("up_price", 0.5)
        market_down_price = market.get("down_price", 0.5)

        up_token_id = market.get("up_token_id", "")
        down_token_id = market.get("down_token_id", "")
        if up_token_id and down_token_id:
            try:
                poly = PolymarketCollector()
                up_book = await poly.fetch_orderbook(up_token_id)
                down_book = await poly.fetch_orderbook(down_token_id)
                if up_book["best_ask"] > 0:
                    market_up_price = up_book["best_ask"]
                if down_book["best_ask"] > 0:
                    market_down_price = down_book["best_ask"]
                logger.debug(
                    "CLOB prices for %s: up_ask=%.3f down_ask=%.3f (gamma: %.3f/%.3f)",
                    condition_id,
                    market_up_price,
                    market_down_price,
                    market.get("up_price", 0),
                    market.get("down_price", 0),
                )
            except Exception:
                logger.warning(
                    "CLOB orderbook fetch failed for %s, using Gamma prices", condition_id
                )

        # Risk check
        daily_pnl = get_daily_pnl(session)

        # Compute bankroll from starting + total settled pnl
        from sqlalchemy import func, select

        from src.data.db.models import PaperTrade

        total_settled = session.execute(
            select(func.coalesce(func.sum(PaperTrade.pnl), 0.0)).where(PaperTrade.pnl.isnot(None))
        ).scalar_one()
        bankroll = risk_params.starting_bankroll + float(total_settled)

        # Decide
        trade = decide_trade(
            model_prob=float(proba),
            market_up_price=market_up_price,
            market_down_price=market_down_price,
            risk_params=risk_params,
            daily_pnl=daily_pnl,
            bankroll=bankroll,
        )

        if trade is None:
            return

        # Get model version from registry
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
            "paper_trading_tick: placed %s trade on %s (edge=%.4f, size=%.2f)",
            trade["direction"],
            condition_id,
            trade["edge"],
            trade["bet_size"],
        )
    finally:
        session.close()


async def _settle_trades(collector: SmartMoneyCollector) -> None:
    """Settle open trades whose markets have ended."""
    session = SessionLocal()
    try:
        unsettled = get_unsettled_trades(session)
        if not unsettled:
            return

        logger.info("paper_trading_tick: settling %d trades", len(unsettled))
        for trade in unsettled:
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
                    "paper_trading_tick: settled %s → outcome=%d, pnl=%.4f",
                    trade.condition_id,
                    outcome,
                    pnl,
                )
            except Exception:
                logger.warning("paper_trading_tick: failed to settle %s", trade.condition_id)
    finally:
        session.close()
