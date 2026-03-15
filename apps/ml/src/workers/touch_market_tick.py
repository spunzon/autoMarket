"""Periodic sync of BTC touch markets (series 10016) to btc_touch_markets.

Called from collector.py every ~6 hours. Fetches active markets from
Gamma API, computes enriched features, and upserts to database.
"""

from __future__ import annotations

import contextlib
import logging
from datetime import datetime, timedelta

from sqlalchemy import select as sa_select

from src.data.collectors.touch_markets import TouchMarketCollector
from src.data.db.models import RawDeribitOptions, RawKline
from src.data.db.models_touch import BtcTouchMarket
from src.data.db.session import SessionLocal
from src.features.touch_model import bs_touch_probability, compute_volatility

logger = logging.getLogger(__name__)


def _compute_features(session, mkt: dict) -> dict | None:
    """Compute enriched features for an active touch market."""
    end_date_str = mkt["end_date"]
    try:
        end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None

    creation_str = mkt.get("creation_date", "")
    creation_date = None
    if creation_str:
        with contextlib.suppress(ValueError, AttributeError):
            creation_date = datetime.fromisoformat(creation_str.replace("Z", "+00:00"))

    snapshot_time = creation_date or (end_date - timedelta(days=30))

    # Fetch klines
    lookback = snapshot_time - timedelta(days=35)
    rows = session.execute(
        sa_select(RawKline.timestamp, RawKline.close)
        .where(
            RawKline.symbol == "BTCUSDT",
            RawKline.interval == "1h",
            RawKline.timestamp >= lookback,
            RawKline.timestamp <= snapshot_time,
        )
        .order_by(RawKline.timestamp.asc())
    ).all()

    if not rows:
        return None

    closes = [float(r.close) for r in rows]
    btc_price = closes[-1]
    target_price = mkt["target_price"]
    distance_pct = (target_price - btc_price) / btc_price
    days_remaining = max((end_date - snapshot_time).total_seconds() / 86400, 1.0)
    t_years = days_remaining / 365.0

    vol_7d = compute_volatility(closes, 168)
    vol_30d = compute_volatility(closes, 720)
    vol = vol_7d or compute_volatility(closes, 24) or vol_30d

    bs_nodrift = bs_touch_probability(btc_price, target_price, t_years, vol) if vol else None

    btc_return_7d = None
    if len(closes) > 168:
        p7 = closes[-(168 + 1)]
        if p7 > 0:
            btc_return_7d = (btc_price - p7) / p7

    btc_return_30d = None
    if len(closes) > 720:
        p30 = closes[-(720 + 1)]
        if p30 > 0:
            btc_return_30d = (btc_price - p30) / p30

    bs_withdrift = None
    if vol and btc_return_30d is not None:
        mu = btc_return_30d / 30 * 365
        bs_withdrift = bs_touch_probability(btc_price, target_price, t_years, vol, mu=mu)

    vol_ratio = (vol_7d / vol_30d) if vol_7d and vol_30d and vol_30d > 0 else None
    momentum = None
    if btc_return_7d is not None:
        sign = 1.0 if distance_pct > 0 else -1.0
        momentum = sign * btc_return_7d

    # Deribit IV
    deribit_iv = None
    dr = session.execute(
        sa_select(RawDeribitOptions.atm_iv)
        .where(RawDeribitOptions.timestamp <= snapshot_time)
        .order_by(RawDeribitOptions.timestamp.desc())
        .limit(1)
    ).scalar_one_or_none()
    if dr is not None:
        deribit_iv = float(dr)

    market_price = mkt.get("market_price")
    bs_edge = (bs_nodrift - market_price) if bs_nodrift and market_price else None

    return {
        "end_date": end_date,
        "creation_date": creation_date,
        "target_price": target_price,
        "market_title": mkt["title"],
        "market_price_at_snapshot": market_price,
        "btc_price_at_snapshot": btc_price,
        "btc_vol_24h": compute_volatility(closes, 24),
        "btc_vol_7d": vol_7d,
        "btc_vol_30d": vol_30d,
        "distance_pct": distance_pct,
        "abs_distance_pct": abs(distance_pct),
        "days_remaining": days_remaining,
        "bs_prob_nodrift": bs_nodrift,
        "bs_prob_withdrift": bs_withdrift or bs_nodrift,
        "bs_edge": bs_edge,
        "btc_return_7d": btc_return_7d,
        "btc_return_30d": btc_return_30d,
        "btc_momentum_toward_target": momentum,
        "is_upside_touch": 1 if target_price > btc_price else 0,
        "fraction_elapsed": 0.0,
        "vol_ratio": vol_ratio,
        "deribit_iv_at_snapshot": deribit_iv,
        "bs_prob_withdrift_adjusted": bs_withdrift,
    }


async def collect_touch_markets(now: datetime, report_tick=None) -> int:
    """Fetch active BTC touch markets, compute features, upsert. Returns count."""
    touch_collector = TouchMarketCollector()
    active = await touch_collector.fetch_active_markets()
    if not active:
        logger.info("Touch markets: 0 active")
        return 0

    session = SessionLocal()
    try:
        count = 0
        for mkt in active:
            cid = mkt["condition_id"]
            existing = session.execute(
                sa_select(BtcTouchMarket).where(BtcTouchMarket.condition_id == cid)
            ).scalar_one_or_none()

            feats = _compute_features(session, mkt)

            if existing:
                if feats:
                    for k, v in feats.items():
                        setattr(existing, k, v)
                elif mkt.get("market_price") is not None:
                    existing.market_price_at_snapshot = mkt["market_price"]
            else:
                if feats:
                    session.add(BtcTouchMarket(condition_id=cid, resolved=False, **feats))
                else:
                    end_date_str = mkt["end_date"]
                    try:
                        end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
                    except (ValueError, AttributeError):
                        continue

                    creation_date = None
                    cs = mkt.get("creation_date", "")
                    if cs:
                        with contextlib.suppress(ValueError, AttributeError):
                            creation_date = datetime.fromisoformat(cs.replace("Z", "+00:00"))

                    session.add(
                        BtcTouchMarket(
                            condition_id=cid,
                            market_title=mkt["title"],
                            end_date=end_date,
                            target_price=mkt["target_price"],
                            creation_date=creation_date,
                            resolved=False,
                            market_price_at_snapshot=mkt.get("market_price"),
                        )
                    )
            count += 1

        session.commit()
        if report_tick and count > 0:
            report_tick("touch_markets", count, now)
        logger.info("Touch markets: %d active markets synced (enriched)", count)
        return count
    finally:
        session.close()
