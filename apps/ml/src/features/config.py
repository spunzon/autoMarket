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
    # Funding rate MA window in number of observations (8h intervals)
    funding_ma_window: int = 9  # 3 days of 8h funding rates
    # Funding extreme z-score threshold
    funding_extreme_threshold: float = 2.0

    # Regime (HMM) — H-001
    regime_n_states: int = 3
    regime_min_bars: int = 100  # minimum 1h bars to fit HMM
    regime_vol_window: int = 12  # rolling vol window (hours) for HMM observations
    regime_hmm_iter: int = 50  # max EM iterations

    # Polymarket — toggle inclusion
    include_polymarket: bool = True

    # Cross-asset (ETH)
    include_cross_asset: bool = True
    eth_return_windows: tuple[int, ...] = (1, 4, 24)

    # Macro (S&P 500, Gold, DXY via Yahoo Finance)
    include_macro: bool = True
    macro_symbols: tuple[str, ...] = ("ES=F", "GC=F", "DX-Y.NYB")

    # Sentiment (Google Trends)
    include_sentiment: bool = True

    # Derivatives (Open Interest + Liquidations)
    include_derivatives: bool = True

    # Minimum data requirements (in number of bars)
    min_5m_bars: int = 2016  # 7 days of 5m bars
    min_1h_bars: int = 168  # 7 days of 1h bars
