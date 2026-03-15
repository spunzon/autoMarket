"""
live_trading_tick.py
Worker de trading real (o dry-run) para sm5_logreg_clean.

Runs every 60s. Steps:
  1. Settle resolved trades (outcome known)
  2. Update fills for open orders (CLOB polling, live only)
  3. Risk check
  4. Detect markets in window (8-13 min before close)
  5. Predict, size, and place (or dry-run log) trades
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

from sqlalchemy import text as sqlt
from sqlalchemy.orm import Session

from src.data.db.session import SessionLocal
from src.models.logreg import LogRegPredictor
from src.models.registry import load_active_model
from src.trading.notifier import TelegramNotifier
from src.trading.order_tracker import (
    get_open_trades,
    get_unsettled_trades,
    insert_live_trade,
    settle_live_trade,
    update_fill_status,
)
from src.trading.risk_manager import RiskManager
from src.workers.trading_helpers import (
    SERIES_ID,
    compute_bet,
    compute_features,
    fetch_active_markets,
    fetch_btc_klines,
    fetch_holders,
    fetch_trader_stats,
    get_outcome_token_ids,
    try_clob_price,
)

log = logging.getLogger(__name__)

MODEL_NAME = "sm5_logreg_clean"
MAX_BET_HARD = float(os.getenv("LIVE_TRADING_MAX_BET_USD", "25"))
FEE_PCT = 0.02
STARTING_BANKROLL = 1_000.0


def _is_live_enabled() -> bool:
    return os.environ.get("LIVE_TRADING_ENABLED", "false").lower() == "true"


def _get_bankroll(_db: Session) -> float:
    """Return actual USDC balance from on-chain wallet via CLOB API."""
    try:
        from py_clob_client.clob_types import AssetType, BalanceAllowanceParams

        from src.trading import clob_client

        client = clob_client.get_client()
        params = BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
        result = client.get_balance_allowance(params=params)
        # Balance is in USDC units with 6 decimals
        raw = int(result.get("balance", 0))
        balance = raw / 1_000_000
        log.info("[live_tick] On-chain USDC balance: $%.2f", balance)
        return balance if balance > 0 else STARTING_BANKROLL
    except Exception as exc:
        log.warning("[live_tick] Could not fetch on-chain balance: %s — using fallback", exc)
        row = _db.execute(
            sqlt(
                "SELECT COALESCE(:s + SUM(pnl), :s) FROM live_trades "
                "WHERE is_dry_run = false AND settled_at IS NOT NULL"
            ),
            {"m": MODEL_NAME, "s": STARTING_BANKROLL},
        ).fetchone()
        return float(row[0]) if row else STARTING_BANKROLL


def _load_model() -> LogRegPredictor | None:
    db = SessionLocal()
    try:
        model = load_active_model(db, MODEL_NAME, LogRegPredictor)
        if model is None:
            log.warning("No active model for %s", MODEL_NAME)
        return model
    finally:
        db.close()


def _fetch_outcome_from_clob(condition_id: str) -> int | None:
    """Query CLOB API directly for market outcome. Returns 1 (Up) / 0 (Down) / None."""
    import httpx

    try:
        resp = httpx.get(f"https://clob.polymarket.com/markets/{condition_id}", timeout=5)
        resp.raise_for_status()
        market = resp.json()
        if not market.get("closed"):
            return None
        tokens = market.get("tokens", [])
        winner_map = {t["outcome"].lower(): t.get("winner") for t in tokens}
        if winner_map.get("up") is True:
            return 1
        if winner_map.get("down") is True:
            return 0
    except Exception as exc:
        log.debug("[live_tick] CLOB outcome fetch failed for %s: %s", condition_id, exc)
    return None


def _settle_resolved(db: Session, notifier: TelegramNotifier) -> int:
    """Settle live trades whose market has ended and outcome is known."""
    unsettled = get_unsettled_trades(db)
    now = datetime.now(UTC)
    settled_count = 0
    for trade in unsettled:
        if trade.model_name != MODEL_NAME:
            continue
        if trade.market_end_date and trade.market_end_date > now:
            continue

        # Try CLOB API first (immediate, no snapshot delay)
        outcome = _fetch_outcome_from_clob(str(trade.condition_id))

        # Fallback to snapshot DB if CLOB didn't return result
        if outcome is None:
            row = db.execute(
                sqlt(
                    "SELECT outcome FROM polymarket_market_snapshots "
                    "WHERE condition_id=:cid AND series_id=:sid "
                    "AND outcome IS NOT NULL LIMIT 1"
                ),
                {"cid": str(trade.condition_id), "sid": SERIES_ID},
            ).fetchone()
            if row is None:
                continue
            outcome = int(row[0])
        direction = str(trade.direction)
        entry_price = float(trade.entry_price)
        bet_size = float(trade.requested_size)
        won = (direction == "up" and outcome == 1) or (direction == "down" and outcome == 0)
        if won:
            gross = bet_size * ((1.0 / entry_price) - 1)
            pnl = gross * (1 - FEE_PCT)
        else:
            pnl = -bet_size
        settle_live_trade(db, str(trade.id), outcome, pnl)
        settled_count += 1
        if not trade.is_dry_run:
            notifier.notify_settlement(
                {
                    "condition_id": trade.condition_id,
                    "pnl": pnl,
                    "outcome": outcome,
                }
            )
    return settled_count


def _update_open_fills(db: Session) -> None:
    """Poll CLOB for fill updates on open orders (live only)."""
    if not _is_live_enabled():
        return
    from src.trading import clob_client

    for trade in get_open_trades(db, model_name=MODEL_NAME):
        if trade.is_dry_run or not trade.order_id:
            continue
        try:
            status = clob_client.get_order_status(trade.order_id)
            new_status = status.get("status", "unknown")
            filled = status.get("filled", 0.0)
            if new_status in ("matched", "filled"):
                new_status = "filled"
            elif new_status in ("cancelled", "expired"):
                new_status = "cancelled"
            elif filled > 0:
                new_status = "open"
            update_fill_status(db, trade.order_id, filled, filled, new_status)
        except Exception:
            log.exception("[live_tick] Failed to update order %s", trade.order_id)


def _place_trades(
    db: Session,
    notifier: TelegramNotifier,
    risk_mgr: RiskManager,
    model: LogRegPredictor,
    live_enabled: bool,
) -> int:
    """Detect markets in window, predict, size, and place/dry-run trades."""
    bankroll = _get_bankroll(db)
    markets = fetch_active_markets(db)
    if not markets:
        return 0

    log.info("[live_tick] %d markets in window, bankroll=$%.2f", len(markets), bankroll)

    placed = 0
    for market in markets:
        cid = market["condition_id"]
        # Dedup: skip if live trade already exists for this market
        existing = db.execute(
            sqlt("SELECT 1 FROM live_trades WHERE condition_id=:cid AND model_name=:m LIMIT 1"),
            {"cid": cid, "m": MODEL_NAME},
        ).fetchone()
        if existing:
            continue

        holders = fetch_holders(db, market["snapshot_id"])
        if len(holders) < 2:
            continue
        wallets = [h["wallet"] for h in holders]
        trader_stats = fetch_trader_stats(db, wallets)
        klines = fetch_btc_klines(db, market["snapshot_time"])

        features = compute_features(market, holders, trader_stats, klines, db=db)
        if features is None:
            continue

        model_prob = float(model.predict_proba(features)[0])
        volume = market.get("volume") or 0.0
        clob_price = try_clob_price(cid)
        entry_price_raw = clob_price if clob_price else market["up_price"]

        result = compute_bet(
            model_prob,
            entry_price_raw,
            volume,
            bankroll,
            max_bet_hard=MAX_BET_HARD,
        )
        if result is None:
            continue

        direction, actual_price, edge, bet_size = result
        is_dry_run = not live_enabled
        order_id = f"dry-{cid[:16]}-{int(datetime.now(UTC).timestamp())}"

        if live_enabled:
            can_bet, bet_reason = risk_mgr.can_place_trade(db, bet_size)
            if not can_bet:
                log.info("[live_tick] Skip %s: %s", cid[:8], bet_reason)
                continue
            # Get correct outcome token ID for CLOB
            token_ids = get_outcome_token_ids(cid)
            if token_ids is None:
                log.warning("[live_tick] Could not get token IDs for %s, skipping", cid[:8])
                continue
            up_token_id, down_token_id = token_ids
            trade_token_id = up_token_id if direction == "up" else down_token_id
            try:
                from src.trading import clob_client

                order_id = clob_client.place_order(trade_token_id, "BUY", actual_price, bet_size)
                log.info(
                    "[live_tick] Order placed: %s %s p=%.3f bet=$%.2f edge=%.3f",
                    cid[:8],
                    direction,
                    actual_price,
                    bet_size,
                    edge,
                )
            except Exception as e:
                log.exception("[live_tick] CLOB order failed for %s: %s", cid[:8], e)
                continue
        else:
            log.info(
                "[live_tick] DRY RUN: would place %s %s p=%.3f bet=$%.2f edge=%.3f",
                cid[:8],
                direction,
                model_prob,
                bet_size,
                edge,
            )

        trade_data = {
            "condition_id": cid,
            "series_id": SERIES_ID,
            "order_id": order_id,
            "direction": direction,
            "model_name": MODEL_NAME,
            "model_version": 1,
            "model_prob": model_prob,
            "edge": edge,
            "entry_price": actual_price,
            "requested_size": bet_size,
            "status": "pending" if live_enabled else "filled",
            "market_end_date": market["end_date"],
            "is_dry_run": is_dry_run,
        }
        insert_live_trade(db, trade_data)
        placed += 1
        if not is_dry_run:
            notifier.notify_trade(trade_data)

    return placed


def run_tick() -> None:
    """One cycle of the live trading worker."""
    db = SessionLocal()
    notifier = TelegramNotifier()
    risk_mgr = RiskManager()
    live_enabled = _is_live_enabled()

    try:
        settled = _settle_resolved(db, notifier)
        if settled:
            log.info("[live_tick] Settled %d trades", settled)

        _update_open_fills(db)

        can_trade, reason = risk_mgr.can_place_trade(db, 0)
        if not can_trade and live_enabled:
            log.info("[live_tick] Risk check blocked: %s", reason)

        model = _load_model()
        if model is None:
            return

        placed = _place_trades(db, notifier, risk_mgr, model, live_enabled)
        if placed:
            log.info("[live_tick] Placed %d trades (dry_run=%s)", placed, not live_enabled)
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_tick()
