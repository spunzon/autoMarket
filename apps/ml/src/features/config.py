"""Feature pipeline configuration — pure config, no imports from other src/ modules."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureConfig:
    """All feature pipeline parameters in one place."""

    # Returns — computed from 1h klines, windows in hours
    return_windows_hours: tuple[int, ...] = (1, 4, 12, 24, 168)

    # Volatility — computed from 5m klines, windows in number of 5m bars
    volatility_windows_bars: tuple[int, ...] = (12, 48, 288)

    # Moving averages — windows in hours (applied to 1h klines)
    sma_windows: tuple[int, ...] = (20, 50)
    ema_short: int = 12
    ema_long: int = 26

    # Volume — windows in hours
    volume_ma_window: int = 24
    volume_trend_window: int = 6

    # Buy/sell pressure — MA window in hours
    buy_sell_ma_window: int = 4

    # Funding rate — zscore lookback in days
    funding_zscore_days: int = 30

    # Polymarket — toggle inclusion
    include_polymarket: bool = True

    # Minimum data requirements (in number of bars)
    min_5m_bars: int = 2016  # 7 days of 5m bars
    min_1h_bars: int = 168  # 7 days of 1h bars
