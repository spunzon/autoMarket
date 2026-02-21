"""Data worker — daily batch: gap detection, auto-fill, feature computation, health."""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta

import pandas as pd
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from src.data.db.df_helpers import (
    FUNDING_COLS,
    KLINE_COLS,
    LIQ_COLS,
    OI_COLS,
    POLY_COLS,
    TRENDS_COLS,
    rows_to_df,
)
from src.data.db.health_queries import (
    ALL_SOURCES,
    detect_gaps,
    get_feature_stats,
    get_source_stats,
    upsert_data_health,
)
from src.data.db.queries import (
    get_funding_rates,
    get_google_trends,
    get_klines,
    get_liquidations,
    get_open_interest,
    get_polymarket_snapshots,
    upsert_feature,
)
from src.data.db.session import SessionLocal
from src.data.gap_filler import fill_gaps
from src.features.pipeline import FeaturePipeline
from src.features.target import compute_target

logger = logging.getLogger(__name__)

GAP_CHECK_DAYS = 30
FEATURE_LOOKBACK_DAYS = 7
MIN_LOOKBACK_HOURS = 168  # 7 days of 1h klines needed before computing features
MACRO_SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]


async def _compute_pending_features() -> int:
    """Compute features for hours with raw data but no feature row yet."""
    from sqlalchemy import distinct, select

    from src.data.db.models import RawKline

    session = SessionLocal()
    pipe = FeaturePipeline()
    computed = 0

    try:
        feat_stats = get_feature_stats(session)
        last_feat_ts = feat_stats["latest_at"]

        stmt = (
            select(distinct(RawKline.timestamp))
            .where(RawKline.interval == "1h", RawKline.symbol == "BTCUSDT")
            .order_by(RawKline.timestamp.asc())
        )
        if last_feat_ts is not None:
            stmt = stmt.where(RawKline.timestamp > last_feat_ts)

        new_timestamps = [row[0] for row in session.execute(stmt).all()]

        if not new_timestamps:
            logger.info("No new timestamps to compute features for")
            return 0

        first_kline_stmt = (
            select(RawKline.timestamp)
            .where(RawKline.interval == "1h", RawKline.symbol == "BTCUSDT")
            .order_by(RawKline.timestamp.asc())
            .limit(1)
        )
        first_kline = session.execute(first_kline_stmt).scalar_one_or_none()

        if first_kline is not None:
            min_ts = first_kline + timedelta(hours=MIN_LOOKBACK_HOURS)
            new_timestamps = [ts for ts in new_timestamps if ts >= min_ts]

        if not new_timestamps:
            logger.info("New timestamps lack sufficient lookback history")
            return 0

        all_klines_rows = get_klines(session, symbol="BTCUSDT", interval="1h")
        all_klines_df = rows_to_df(all_klines_rows, KLINE_COLS)

        logger.info("Computing features for %d new timestamps", len(new_timestamps))

        for ts in new_timestamps:
            since = ts - timedelta(days=FEATURE_LOOKBACK_DAYS)
            cutoff = ts - timedelta(hours=1)

            klines_1h = rows_to_df(
                get_klines(session, "BTCUSDT", "1h", since=since, until=cutoff),
                KLINE_COLS,
            )
            klines_5m = rows_to_df(
                get_klines(session, "BTCUSDT", "5m", since=since, until=cutoff),
                KLINE_COLS,
            )
            funding = rows_to_df(get_funding_rates(session, since=since), FUNDING_COLS)

            poly_rows = get_polymarket_snapshots(session, since=since)
            poly_df = rows_to_df(poly_rows, POLY_COLS) if poly_rows else None

            eth_rows = get_klines(session, "ETHUSDT", "1h", since=since, until=cutoff)
            eth_df = rows_to_df(eth_rows, KLINE_COLS) if eth_rows else None

            macro_klines: dict[str, pd.DataFrame] = {}
            for sym in MACRO_SYMBOLS:
                rows = get_klines(session, sym, "1h", since=since, until=cutoff)
                df = rows_to_df(rows, KLINE_COLS)
                if not df.empty:
                    macro_klines[sym] = df

            trends_rows = get_google_trends(session, since=since)
            google_trends = rows_to_df(trends_rows, TRENDS_COLS) if trends_rows else None

            oi_rows = get_open_interest(session, since=since)
            open_interest = rows_to_df(oi_rows, OI_COLS) if oi_rows else None

            liq_rows = get_liquidations(session, since=since)
            liquidations = rows_to_df(liq_rows, LIQ_COLS) if liq_rows else None

            features = pipe.compute_features_for_hour(
                timestamp=ts,
                klines_1h=klines_1h,
                klines_5m=klines_5m,
                funding_rates=funding,
                polymarket_data=poly_df,
                eth_klines_1h=eth_df,
                macro_klines=macro_klines if macro_klines else None,
                google_trends=google_trends,
                open_interest=open_interest,
                liquidations=liquidations,
            )

            ts_match = all_klines_df["timestamp"] == ts
            target = None
            if ts_match.any():
                idx = ts_match.values.argmax()
                target = compute_target(all_klines_df, idx)

            upsert_feature(session, timestamp=ts, features_json=features, target=target)
            computed += 1

        logger.info("Computed %d new feature rows", computed)
    finally:
        session.close()

    return computed


async def daily_health_check() -> None:
    """Main daily job: gap detection, auto-fill, feature computation, health report."""
    now = datetime.now(UTC)
    since = now - timedelta(days=GAP_CHECK_DAYS)

    total_gaps = 0
    total_filled = 0

    logger.info("Starting daily health check (%d sources)", len(ALL_SOURCES))

    for source in ALL_SOURCES:
        session = SessionLocal()
        try:
            gaps = detect_gaps(session, source, since, now)
            gap_count = len(gaps)
            total_gaps += gap_count

            fill_count = 0
            fill_errors: list[str] = []
            if gaps and source.fillable:
                result = await fill_gaps(source, gaps)
                fill_count = result.filled
                fill_errors = result.errors[:5]  # Keep first 5 errors
                total_filled += fill_count

                gaps = detect_gaps(session, source, since, now)
                gap_count = len(gaps)

            stats = get_source_stats(session, source)
            last_data_at = stats["last_data_at"]
            is_stale = (
                last_data_at is None
                or (now - last_data_at).total_seconds() > source.freshness_hours * 3600
            )
            recent_gaps = [g for g in gaps if g >= now - timedelta(hours=48)]
            if is_stale:
                status = "stale"
            elif recent_gaps:
                status = "gaps_detected"
            else:
                status = "healthy"

            gap_hours_iso = [g.isoformat() for g in gaps[:100]]
            details: dict = {"total_records": stats["total_records"]}
            if gap_count > 0:
                details["recent_gap_count"] = len(recent_gaps)
                details["historical_gap_count"] = gap_count - len(recent_gaps)
            if fill_count > 0:
                details["last_fill_count"] = fill_count
            if fill_errors:
                details["fill_errors"] = fill_errors

            upsert_data_health(
                session,
                source=source.name,
                status=status,
                last_success_at=last_data_at,
                last_check_at=now,
                total_records=stats["total_records"],
                gap_count=gap_count,
                gap_hours=gap_hours_iso,
                details=details,
            )

            logger.info(
                "Source %s: status=%s, gaps=%d, filled=%d, total=%d",
                source.name,
                status,
                gap_count,
                fill_count,
                stats["total_records"],
            )
        except Exception:
            logger.exception("Health check failed for %s", source.name)
        finally:
            session.close()

    try:
        feature_count = await _compute_pending_features()
    except Exception:
        logger.exception("Feature computation failed")
        feature_count = 0

    logger.info(
        "Daily health check complete: %d sources, %d total gaps, %d filled, %d features",
        len(ALL_SOURCES),
        total_gaps,
        total_filled,
        feature_count,
    )


def run_data_worker() -> None:
    """Entry point: APScheduler with CronTrigger at 02:00 UTC."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Starting data-worker (daily at 02:00 UTC)")

    async def _main() -> None:
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            daily_health_check,
            trigger=CronTrigger(hour=2, minute=0, timezone="UTC"),
            id="daily_health_check",
            next_run_time=datetime.now(UTC),  # run immediately on start
        )

        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()

        def _shutdown() -> None:
            logger.info("Shutdown signal received")
            stop_event.set()

        loop.add_signal_handler(signal.SIGINT, _shutdown)
        loop.add_signal_handler(signal.SIGTERM, _shutdown)

        scheduler.start()
        try:
            await stop_event.wait()
        finally:
            try:
                if scheduler.running:
                    scheduler.shutdown(wait=False)
            except Exception:
                pass
            logger.info("Data worker stopped")

    asyncio.run(_main())


if __name__ == "__main__":
    run_data_worker()
