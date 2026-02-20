"""Yahoo Finance collector for macro hourly klines (S&P 500, Gold, DXY).

Uses yfinance to fetch hourly OHLCV data. yfinance is synchronous so all
calls are wrapped in asyncio thread pool executor.

Symbols used:
  - "ES=F"      → S&P 500 E-mini futures (trades ~23h/day Mon-Fri)
  - "GC=F"      → Gold futures (trades ~23h/day Mon-Fri)
  - "DX-Y.NYB"  → US Dollar Index (trades ~23h/day Mon-Fri)

Gaps during market-closed periods (weekends, holidays) are expected.
Feature computation uses forward-fill for those gaps.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
from tenacity import retry, stop_after_attempt, wait_exponential

from src.data.schemas import OHLCVData

logger = logging.getLogger(__name__)

DEFAULT_SYMBOLS = ["ES=F", "GC=F", "DX-Y.NYB"]


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=30),
    reraise=True,
)
def _download_sync(symbol: str, period: str, interval: str) -> pd.DataFrame:
    """Synchronous yfinance download. Runs in thread pool. Retries on failure."""
    import yfinance as yf

    df = yf.download(
        symbol,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
    )
    return df


def _get_col(row: Any, col: str, symbol: str) -> float:
    """Get a column value from a yfinance row, handling MultiIndex columns.

    Tries the (col, symbol) tuple key first so we get a scalar on MultiIndex
    DataFrames (where row.get(col) would return a sub-Series, not a float).
    Falls back to plain string key for single-symbol non-MultiIndex DataFrames.
    """
    val = row.get((col, symbol), row.get(col, None))
    return float(val) if val is not None and not pd.isna(val) else 0.0


def _parse_df_to_ohlcv(df: pd.DataFrame, symbol: str) -> list[OHLCVData]:
    """Convert yfinance DataFrame to list of OHLCVData."""
    if df is None or df.empty:
        return []

    result: list[OHLCVData] = []
    for idx, row in df.iterrows():
        try:
            # yfinance index may be tz-aware or tz-naive
            if hasattr(idx, "tzinfo") and idx.tzinfo is not None:
                ts = idx.to_pydatetime().astimezone(UTC).replace(tzinfo=UTC)
            else:
                ts = idx.to_pydatetime().replace(tzinfo=UTC)

            open_ = _get_col(row, "Open", symbol)
            high = _get_col(row, "High", symbol)
            low = _get_col(row, "Low", symbol)
            close = _get_col(row, "Close", symbol)
            vol = _get_col(row, "Volume", symbol)

            if close <= 0:
                continue

            result.append(
                OHLCVData(
                    timestamp=ts,
                    symbol=symbol,
                    interval="1h",
                    open=open_,
                    high=high,
                    low=low,
                    close=close,
                    volume=vol,
                    quote_volume=0.0,
                    taker_buy_volume=0.0,
                    taker_sell_volume=0.0,
                    num_trades=0,
                )
            )
        except (ValueError, TypeError, AttributeError):
            continue

    return result


class YahooCollector:
    """Fetches hourly OHLCV data for macro assets from Yahoo Finance."""

    def __init__(self, symbols: list[str] | None = None) -> None:
        self.symbols = symbols or DEFAULT_SYMBOLS

    async def fetch_hourly_klines(
        self,
        symbol: str,
        period: str = "5d",
    ) -> list[OHLCVData]:
        """Fetch hourly klines for a single symbol.

        Args:
            symbol: Yahoo Finance ticker (e.g., "ES=F").
            period: Data range as yfinance period string ("5d", "30d", etc.).
                    For intervals up to 1h, yfinance supports up to 730d.

        Returns:
            List of OHLCVData sorted by timestamp ascending.
            Returns empty list on any error (best-effort).
        """
        try:
            loop = asyncio.get_event_loop()
            df = await loop.run_in_executor(None, _download_sync, symbol, period, "1h")
            klines = _parse_df_to_ohlcv(df, symbol)
            logger.debug(
                "Yahoo %s: fetched %d hourly klines (period=%s)", symbol, len(klines), period
            )
            return klines
        except Exception:
            logger.warning(
                "Yahoo Finance fetch failed for %s (period=%s)", symbol, period, exc_info=True
            )
            return []

    async def fetch_hourly_klines_bulk(
        self,
        period: str = "5d",
    ) -> dict[str, list[OHLCVData]]:
        """Fetch hourly klines for all symbols.

        Returns dict keyed by symbol. Failed symbols return empty list.
        """
        tasks = {symbol: self.fetch_hourly_klines(symbol, period) for symbol in self.symbols}
        results: dict[str, list[OHLCVData]] = {}
        for symbol, coro in tasks.items():
            results[symbol] = await coro
        return results

    async def fetch_hourly_klines_bulk_range(
        self,
        start: datetime,
        end: datetime,
    ) -> dict[str, list[OHLCVData]]:
        """Fetch hourly klines for all symbols over a specific date range.

        Used for backfill. yfinance supports up to 730d of 1h data.
        """

        def _download_range(symbol: str) -> pd.DataFrame:
            import yfinance as yf

            # Format dates as strings
            start_str = start.strftime("%Y-%m-%d")
            end_str = (end + timedelta(days=1)).strftime("%Y-%m-%d")  # end is exclusive in yfinance
            df = yf.download(
                symbol,
                start=start_str,
                end=end_str,
                interval="1h",
                auto_adjust=True,
                progress=False,
            )
            return df

        results: dict[str, list[OHLCVData]] = {}
        loop = asyncio.get_event_loop()

        for symbol in self.symbols:
            try:
                df = await loop.run_in_executor(None, _download_range, symbol)
                results[symbol] = _parse_df_to_ohlcv(df, symbol)
                logger.info(
                    "Yahoo %s: fetched %d klines (%s → %s)",
                    symbol,
                    len(results[symbol]),
                    start.date(),
                    end.date(),
                )
            except Exception:
                logger.warning("Yahoo range fetch failed for %s", symbol, exc_info=True)
                results[symbol] = []

        return results


def get_latest_known_closes(
    klines_by_symbol: dict[str, list[Any]],
    cutoff: datetime,
) -> dict[str, float | None]:
    """Get the most recent close price for each symbol at or before cutoff.

    Used for forward-fill in feature computation when market is closed.
    """
    result: dict[str, float | None] = {}
    for symbol, klines in klines_by_symbol.items():
        latest = None
        for k in reversed(klines):
            ts = k.timestamp if hasattr(k, "timestamp") else k["timestamp"]
            if ts <= cutoff:
                latest = k.close if hasattr(k, "close") else k["close"]
                break
        result[symbol] = latest
    return result
