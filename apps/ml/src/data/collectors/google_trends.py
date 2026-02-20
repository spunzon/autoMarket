"""Google Trends collector for Bitcoin search interest.

Uses pytrends (unofficial Google Trends API wrapper).
Returns daily interest index (0-100) for a keyword.

Rate limiting: Google aggressively rate-limits requests. Strategy:
  - Poll at most every 6 hours (caller responsibility)
  - Retry up to 3 times with 30s wait on TooManyRequestsError (via tenacity)
  - On persistent failure: return empty list (best-effort)

Granularity: pytrends returns daily data for periods > 5 days.
Feature computation should forward-fill daily values to hourly.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

from tenacity import retry, stop_after_attempt, wait_fixed

from src.data.schemas import GoogleTrendsData

logger = logging.getLogger(__name__)

DEFAULT_KEYWORD = "Bitcoin"

# Import TooManyRequestsError at module level for tenacity decorator.
# Falls back to a dummy if pytrends is not installed (e.g. in ml-api tests).
try:
    from pytrends.exceptions import TooManyRequestsError as _RateLimitError
except ImportError:

    class _RateLimitError(Exception):  # type: ignore[no-redef]
        pass


def _is_rate_limited(retry_state) -> bool:  # type: ignore[no-untyped-def]
    """Tenacity retry predicate: only retry on rate-limit errors."""
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    return isinstance(exc, _RateLimitError)


def _parse_trends_df(df, keyword: str) -> list[GoogleTrendsData]:  # type: ignore[no-untyped-def]
    """Parse a pytrends interest_over_time DataFrame into GoogleTrendsData list."""
    if df is None or df.empty:
        return []
    result: list[GoogleTrendsData] = []
    for idx, row in df.iterrows():
        try:
            if hasattr(idx, "tzinfo") and idx.tzinfo is not None:
                ts = idx.to_pydatetime().replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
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


@retry(stop=stop_after_attempt(3), wait=wait_fixed(30), retry=_is_rate_limited, reraise=True)
def _fetch_interest_sync(keyword: str, days: int) -> list[GoogleTrendsData]:
    """Synchronous pytrends fetch with tenacity retry on rate limit."""
    from pytrends.request import TrendReq

    pt = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
    pt.build_payload([keyword], timeframe=f"now {days}-d")
    df = pt.interest_over_time()
    return _parse_trends_df(df, keyword)


def _fetch_interest_range_sync(
    keyword: str, start: datetime, end: datetime
) -> list[GoogleTrendsData]:
    """Fetch Google Trends data for a date range (for backfill).

    Fetches in 30-day chunks to avoid rate limits and maintain daily granularity.
    Each chunk retried via tenacity; inter-chunk sleep for politeness.
    """
    all_results: list[GoogleTrendsData] = []
    chunk_days = 30
    current = start

    while current < end:
        chunk_end = min(current + timedelta(days=chunk_days), end)
        try:
            chunk = _fetch_chunk_sync(keyword, current, chunk_end)
            all_results.extend(chunk)
        except Exception:
            logger.warning(
                "Chunk %s->%s failed after retries",
                current.date(),
                chunk_end.date(),
                exc_info=True,
            )

        current = chunk_end + timedelta(days=1)
        if current < end:
            time.sleep(5)

    return all_results


@retry(stop=stop_after_attempt(3), wait=wait_fixed(30), retry=_is_rate_limited, reraise=True)
def _fetch_chunk_sync(
    keyword: str, start: datetime, end: datetime
) -> list[GoogleTrendsData]:
    """Fetch a single chunk of Google Trends data with tenacity retry."""
    from pytrends.request import TrendReq

    timeframe = f"{start.strftime('%Y-%m-%d')} {end.strftime('%Y-%m-%d')}"
    pt = TrendReq(hl="en-US", tz=0, timeout=(10, 30))
    pt.build_payload([keyword], timeframe=timeframe)
    df = pt.interest_over_time()
    return _parse_trends_df(df, keyword)


class GoogleTrendsCollector:
    """Collects daily Bitcoin search interest from Google Trends."""

    def __init__(self, keyword: str = DEFAULT_KEYWORD) -> None:
        self.keyword = keyword

    async def fetch_interest(self, days: int = 7) -> list[GoogleTrendsData]:
        """Fetch recent daily Google Trends interest.

        Args:
            days: Number of past days to fetch (1-90).
                  > 5 days -> daily granularity (pytrends limitation).

        Returns:
            List of GoogleTrendsData sorted by date ascending.
            Returns empty list on any error (best-effort).
        """
        loop = asyncio.get_event_loop()
        try:
            return await loop.run_in_executor(
                None, _fetch_interest_sync, self.keyword, days
            )
        except Exception:
            logger.warning("Google Trends fetch failed", exc_info=True)
            return []

    async def fetch_interest_range(
        self, start: datetime, end: datetime
    ) -> list[GoogleTrendsData]:
        """Fetch Google Trends data for a date range (for backfill)."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, _fetch_interest_range_sync, self.keyword, start, end
        )
