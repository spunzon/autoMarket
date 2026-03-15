#!/usr/bin/env python3
"""Build BTC touch market dataset — series 10016 (Bitcoin Hit Price Monthly).

Fetches resolved + active markets from Gamma API, computes enriched features
(BS prob with drift, vol regime, BTC momentum, Deribit IV), saves to
btc_touch_markets table, and prints analysis report.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from datetime import datetime, timedelta

import numpy as np
from scipy.stats import spearmanr
from sqlalchemy import select, text

from src.data.collectors.touch_markets import TouchMarketCollector
from src.data.db.models import RawDeribitOptions, RawKline
from src.data.db.models_touch import BtcTouchMarket
from src.data.db.session import SessionLocal
from src.features.touch_model import bs_touch_probability, compute_volatility

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _get_btc_context_enriched(session, snapshot_time: datetime) -> dict:
    """Get BTC price, vol, returns, and Deribit IV at snapshot_time.

    Uses raw_klines 1h for price/vol/returns.
    Uses raw_deribit_options for ATM IV (nearest before snapshot).
    """
    lookback = snapshot_time - timedelta(days=35)
    stmt = (
        select(RawKline.timestamp, RawKline.close)
        .where(
            RawKline.symbol == "BTCUSDT",
            RawKline.interval == "1h",
            RawKline.timestamp >= lookback,
            RawKline.timestamp <= snapshot_time,
        )
        .order_by(RawKline.timestamp.asc())
    )
    rows = session.execute(stmt).all()

    none_ctx = {
        "btc_price": None,
        "vol_24h": None,
        "vol_7d": None,
        "vol_30d": None,
        "btc_return_7d": None,
        "btc_return_30d": None,
        "deribit_iv": None,
    }
    if not rows:
        return none_ctx

    closes = [float(r.close) for r in rows]
    btc_price = closes[-1]

    vol_24h = compute_volatility(closes, 24)
    vol_7d = compute_volatility(closes, 168)
    vol_30d = compute_volatility(closes, 720)

    # BTC returns
    btc_return_7d = None
    if len(closes) > 168:
        price_7d_ago = closes[-(168 + 1)]
        if price_7d_ago > 0:
            btc_return_7d = (btc_price - price_7d_ago) / price_7d_ago

    btc_return_30d = None
    if len(closes) > 720:
        price_30d_ago = closes[-(720 + 1)]
        if price_30d_ago > 0:
            btc_return_30d = (btc_price - price_30d_ago) / price_30d_ago

    # Deribit IV at snapshot
    deribit_iv = None
    deribit_stmt = (
        select(RawDeribitOptions.atm_iv)
        .where(RawDeribitOptions.timestamp <= snapshot_time)
        .order_by(RawDeribitOptions.timestamp.desc())
        .limit(1)
    )
    deribit_row = session.execute(deribit_stmt).scalar_one_or_none()
    if deribit_row is not None:
        deribit_iv = float(deribit_row)

    return {
        "btc_price": btc_price,
        "vol_24h": vol_24h,
        "vol_7d": vol_7d,
        "vol_30d": vol_30d,
        "btc_return_7d": btc_return_7d,
        "btc_return_30d": btc_return_30d,
        "deribit_iv": deribit_iv,
    }


def _build_record(mkt: dict, session) -> dict | None:
    """Build a single enriched btc_touch_markets record."""
    end_date_str = mkt["end_date"]
    try:
        end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None

    creation_date = None
    if mkt.get("creation_date"):
        with contextlib.suppress(ValueError, AttributeError):
            creation_date = datetime.fromisoformat(mkt["creation_date"].replace("Z", "+00:00"))

    # Snapshot at market creation (startDate), NOT endDate
    snapshot_time = creation_date or (end_date - timedelta(days=30))
    ctx = _get_btc_context_enriched(session, snapshot_time)
    btc_price = ctx["btc_price"]
    if btc_price is None:
        return None

    target_price = mkt["target_price"]
    distance_pct = (target_price - btc_price) / btc_price
    days_remaining = max((end_date - snapshot_time).total_seconds() / 86400, 1.0)
    t_years = days_remaining / 365.0
    is_upside = 1 if target_price > btc_price else 0

    vol_7d = ctx["vol_7d"]
    vol_30d = ctx["vol_30d"]
    vol = vol_7d or ctx["vol_24h"] or vol_30d

    # BS probability without drift (mu=0)
    bs_nodrift = bs_touch_probability(btc_price, target_price, t_years, vol) if vol else None

    # BS probability WITH drift (mu from 30d return)
    btc_return_7d = ctx["btc_return_7d"]
    btc_return_30d = ctx["btc_return_30d"]
    bs_withdrift = None
    if vol and btc_return_30d is not None:
        mu = btc_return_30d / 30 * 365  # annualized drift
        bs_withdrift = bs_touch_probability(btc_price, target_price, t_years, vol, mu=mu)

    # Derived features
    vol_ratio = (vol_7d / vol_30d) if vol_7d and vol_30d and vol_30d > 0 else None
    momentum = None
    if btc_return_7d is not None:
        sign = 1.0 if distance_pct > 0 else -1.0
        momentum = sign * btc_return_7d

    market_price = mkt.get("market_price")
    bs_edge = (bs_nodrift - market_price) if bs_nodrift and market_price else None

    return {
        "condition_id": mkt["condition_id"],
        "market_title": mkt.get("market_title", mkt.get("title", "")),
        "end_date": end_date,
        "target_price": target_price,
        "creation_date": creation_date,
        "resolved": mkt["resolved"],
        "outcome": mkt["outcome"],
        "market_price_at_snapshot": market_price,
        "btc_price_at_snapshot": btc_price,
        "btc_vol_24h": ctx["vol_24h"],
        "btc_vol_7d": vol_7d,
        "btc_vol_30d": vol_30d,
        "distance_pct": distance_pct,
        "abs_distance_pct": abs(distance_pct),
        "days_remaining": days_remaining,
        "bs_prob_nodrift": bs_nodrift,
        "bs_prob_withdrift": bs_withdrift or bs_nodrift,
        "bs_edge": bs_edge,
        # New enriched columns
        "btc_return_7d": btc_return_7d,
        "btc_return_30d": btc_return_30d,
        "btc_momentum_toward_target": momentum,
        "is_upside_touch": bool(is_upside),
        "fraction_elapsed": 0.0,  # always 0 at creation
        "vol_ratio": vol_ratio,
        "deribit_iv_at_snapshot": ctx["deribit_iv"],
        "bs_prob_withdrift_adjusted": bs_withdrift,
    }


def _print_report(records: list[dict]) -> None:
    """Print analysis report to stdout."""
    print("\n" + "=" * 60)
    print("BTC TOUCH MARKET ANALYSIS — Series 10016 (Enriched)")
    print("=" * 60)

    resolved = [r for r in records if r["resolved"]]
    with_outcome = [r for r in resolved if r["outcome"] is not None]
    with_bs = [r for r in with_outcome if r["bs_prob_nodrift"] is not None]

    print(f"\nTotal markets:         {len(records)}")
    print(f"Resolved w/ outcome:   {len(with_outcome)}")
    print(f"With BS probability:   {len(with_bs)}")

    if with_outcome:
        outcomes = [r["outcome"] for r in with_outcome]
        touch_rate = sum(outcomes) / len(outcomes)
        print(f"\nTouch rate: {sum(outcomes)}/{len(outcomes)} ({touch_rate:.1%})")
        for label, subset in [("touched", 1), ("not touched", 0)]:
            group = [r for r in with_outcome if r["outcome"] == subset]
            if group:
                avg = np.mean([r["abs_distance_pct"] for r in group])
                print(f"  Avg abs_distance ({label}): {avg:.4f}")

    if with_bs:
        rho, pval = spearmanr(
            [r["bs_prob_nodrift"] for r in with_bs],
            [r["outcome"] for r in with_bs],
        )
        print(f"\nBS prob (no drift) vs outcome: rho={rho:.4f}, p={pval:.4f}")

        # BS with drift correlation
        with_drift = [r for r in with_bs if r.get("bs_prob_withdrift_adjusted")]
        if with_drift:
            rho_d, pval_d = spearmanr(
                [r["bs_prob_withdrift_adjusted"] for r in with_drift],
                [r["outcome"] for r in with_drift],
            )
            print(f"BS prob (w/ drift) vs outcome: rho={rho_d:.4f}, p={pval_d:.4f}")

        print("\nCalibration:")
        print(f"  {'Bucket':<12} {'n':>5} {'Actual':>7} {'BS':>7}")
        for lo, hi in [(0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)]:
            b = [r for r in with_bs if lo <= (r["bs_prob_nodrift"] or 0) < hi]
            if b:
                act = np.mean([r["outcome"] for r in b])
                bs = np.mean([r["bs_prob_nodrift"] for r in b])
                print(f"  [{lo:.1f},{hi:.1f}) {len(b):>5} {act:>7.3f} {bs:>7.3f}")

    with_edge = [r for r in with_bs if r["bs_edge"] is not None]
    if with_edge:
        edges = [r["bs_edge"] for r in with_edge]
        print(
            f"\nEdge (bs_prob - mkt): mean={np.mean(edges):.4f} "
            f"std={np.std(edges):.4f} [{np.min(edges):.4f}, {np.max(edges):.4f}]"
        )
        rho_e, pval_e = spearmanr(edges, [r["outcome"] for r in with_edge])
        print(f"  Edge vs outcome: rho={rho_e:.4f}, p={pval_e:.4f}")

    # Direction breakdown
    for label, cond in [
        ("Up barriers", lambda r: (r.get("distance_pct") or 0) > 0),
        ("Down barriers", lambda r: (r.get("distance_pct") or 0) < 0),
    ]:
        group = [r for r in with_bs if cond(r)]
        if group:
            tr = np.mean([r["outcome"] for r in group])
            print(f"  {label}: n={len(group)}, touch_rate={tr:.3f}")

    # Feature coverage
    print("\nFeature coverage:")
    for feat in [
        "btc_return_7d",
        "btc_return_30d",
        "vol_ratio",
        "btc_momentum_toward_target",
        "deribit_iv_at_snapshot",
        "bs_prob_withdrift_adjusted",
    ]:
        n = sum(1 for r in with_bs if r.get(feat) is not None)
        print(f"  {feat}: {n}/{len(with_bs)} ({n / len(with_bs):.0%})")

    # Active markets
    active = [r for r in records if not r["resolved"]]
    if active:
        print(f"\nActive markets: {len(active)}")
        for a in sorted(active, key=lambda x: x["end_date"]):
            bs = f"{a['bs_prob_nodrift']:.3f}" if a["bs_prob_nodrift"] else "N/A"
            mp = f"{a['market_price_at_snapshot']:.3f}" if a["market_price_at_snapshot"] else "N/A"
            ed = f"{a['bs_edge']:+.3f}" if a["bs_edge"] is not None else "N/A"
            print(
                f"  ${a['target_price']:,.0f} dist={a['distance_pct']:+.2%} "
                f"bs={bs} mkt={mp} edge={ed}"
            )

    print("\n" + "=" * 60)


async def main() -> None:
    collector = TouchMarketCollector()

    logger.info("Fetching resolved markets (series 10016)...")
    resolved = await collector.fetch_resolved_markets()
    logger.info("Found %d resolved markets", len(resolved))

    logger.info("Fetching active markets...")
    active = await collector.fetch_active_markets()
    logger.info("Found %d active markets", len(active))

    all_markets = resolved + active
    if not all_markets:
        logger.error("No markets found. Exiting.")
        sys.exit(1)

    session = SessionLocal()
    try:
        kline_range = session.execute(
            text(
                "SELECT MIN(timestamp), MAX(timestamp) FROM raw_klines "
                "WHERE symbol='BTCUSDT' AND interval='1h'"
            )
        ).one()
        logger.info("Kline coverage: %s to %s", kline_range[0], kline_range[1])

        records, saved = [], 0
        for mkt in all_markets:
            rec = _build_record(mkt, session)
            if rec is None:
                continue
            records.append(rec)

            existing = session.execute(
                select(BtcTouchMarket).where(BtcTouchMarket.condition_id == rec["condition_id"])
            ).scalar_one_or_none()

            if existing:
                for k, v in rec.items():
                    if k != "condition_id":
                        setattr(existing, k, v)
            else:
                session.add(BtcTouchMarket(**rec))
            saved += 1

        session.commit()
        logger.info("Saved %d markets to btc_touch_markets", saved)

        _print_report(records)
    finally:
        session.close()


if __name__ == "__main__":
    asyncio.run(main())
