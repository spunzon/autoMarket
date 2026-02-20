"""Google Trends collector for Bitcoin search interest.

Uses pytrends (unofficial Google Trends API wrapper).
Returns daily interest index (0-100) for a keyword.

Rate limiting: Google aggressively rate-limits requests. Strategy:
  - Poll at most every 6 hours (caller responsibility)
  - Retry up to 2 times with 30s wait on TooManyRequestsError
  - On persistent failure: return empty list (best-effort)

Granularity: pytrends returns daily data for periods > 5 days.
Feature computation should forward-fill daily values to hourly.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

from src.data.schemas import GoogleTrendsData

logger = logging.getLogger(__name__)

DEFAULT_KEYWORD = "Bitcoin"
MAX_RETRIES = 2
RETRY_WAIT_S = 30.0


def _fetch_interest_sync(keyword: str, days: int) -> list[GoogleTrendsData]:
    """Synchronous pytrends fetch. Runs in thread pool."""
    from pytrends.exceptions import TooManyRequestsError
    from pytrends.request import TrendReq

    timeframe = f"now {days}-d"

    for attempt in range(MAX_RETRIES + 1):
        try:
            pt = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
            pt.build_payload([keyword], timeframe=timeframe)
            df = pt.interest_over_time()

            if df is None or df.empty:
                return []

            result: list[GoogleTrendsData] = []
            for idx, row in df.iterrows():
                try:
                    # idx is a pandas Timestamp; normalize to UTC midnight
                    if hasattr(idx, "tzinfo") and idx.tzinfo is not None:
                        ts = idx.to_pydatetime().replace(hour=0, minute=0, second=0, microsecond=0)
                        ts = ts.astimezone(UTC).replace(tzinfo=UTC)
                    else:
                        ts = datetime(idx.year, idx.month, idx.day, tzinfo=UTC)

                    interest = int(row.get(keyword, row.iloc[0]))
                    result.append(
                        GoogleTrendsData(timestamp=ts, keyword=keyword, interest=interest)
                    )
                except (ValueError, TypeError, IndexError):
                    continue

            return result

        except TooManyRequestsError:
            if attempt < MAX_RETRIES:
                logger.warning(
                    "Google Trends rate limited (attempt %d/%d), waiting %ds",
                    attempt + 1,
                    MAX_RETRIES + 1,
                    RETRY_WAIT_S,
                )
                time.sleep(RETRY_WAIT_S)
            else:
                logger.warning(
                    "Google Trends rate limited after %d attempts, giving up",
                    MAX_RETRIES + 1,
                )
                return []
        except Exception:
            logger.warning("Google Trends fetch failed", exc_info=True)
            return []

    return []


def _fetch_interest_range_sync(
    keyword: str, start: datetime, end: datetime
) -> list[GoogleTrendsData]:
    """Fetch Google Trends data for a date range (for backfill).

    Fetches in 30-day chunks to avoid rate limits and maintain daily granularity.
    Sleeps 60s between chunks to respect rate limits.
    """
    from pytrends.exceptions import TooManyRequestsError
    from pytrends.request import TrendReq

    all_results: list[GoogleTrendsData] = []
    chunk_days = 30
    current = start

    while current < end:
        chunk_end = min(current + timedelta(days=chunk_days), end)
        timeframe = f"{current.strftime('%Y-%m-%d')} {chunk_end.strftime('%Y-%m-%d')}"

        for attempt in range(MAX_RETRIES + 1):
            try:
                pt = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
                pt.build_payload([keyword], timeframe=timeframe)
                df = pt.interest_over_time()

                if df is not None and not df.empty:
                    for idx, row in df.iterrows():
                        try:
                            ts = datetime(idx.year, idx.month, idx.day, tzinfo=UTC)
                            interest = int(row.get(keyword, row.iloc[0]))
                            all_results.append(
                                GoogleTrendsData(timestamp=ts, keyword=keyword, interest=interest)
                            )
                        except (ValueError, TypeError, IndexError):
                            continue
                break

            except TooManyRequestsError:
                if attempt < MAX_RETRIES:
                    logger.warning(
                        "Google Trends rate limited chunk %s, waiting %ds", timeframe, RETRY_WAIT_S
                    )
                    time.sleep(RETRY_WAIT_S)
                else:
                    logger.warning("Skipping chunk %s after %d retries", timeframe, MAX_RETRIES + 1)
                    break
            except Exception:
                logger.warning("Chunk %s failed", timeframe, exc_info=True)
                break

        current = chunk_end + timedelta(days=1)

        if current < end:
            # Polite wait between chunks
            time.sleep(5)

    return all_results


class GoogleTrendsCollector:
    """Collects daily Bitcoin search interest from Google Trends."""

    def __init__(self, keyword: str = DEFAULT_KEYWORD) -> None:
        self.keyword = keyword

    async def fetch_interest(self, days: int = 7) -> list[GoogleTrendsData]:
        """Fetch recent daily Google Trends interest.

        Args:
            days: Number of past days to fetch (1-90).
                  > 5 days → daily granularity (pytrends limitation).

        Returns:
            List of GoogleTrendsData sorted by date ascending.
            Returns empty list on any error (best-effort).
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _fetch_interest_sync, self.keyword, days)

    async def fetch_interest_range(self, start: datetime, end: datetime) -> list[GoogleTrendsData]:
        """Fetch Google Trends data for a date range (for backfill).

        Chunks into 30-day windows with 5s sleep between chunks.
        """
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, _fetch_interest_range_sync, self.keyword, start, end
        )
