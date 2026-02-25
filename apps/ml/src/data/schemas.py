"""Pydantic schemas for data layer."""

from datetime import datetime

from pydantic import BaseModel, Field


class OHLCVData(BaseModel):
    """Single OHLCV candlestick from Binance."""

    timestamp: datetime
    symbol: str = "BTCUSDT"
    interval: str = "5m"
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float = 0.0
    taker_buy_volume: float = 0.0
    taker_sell_volume: float = 0.0
    num_trades: int = 0


class FundingRateData(BaseModel):
    """Funding rate snapshot from Binance futures."""

    timestamp: datetime
    symbol: str = "BTCUSDT"
    funding_rate: float
    mark_price: float = 0.0
    index_price: float = 0.0


class PolymarketData(BaseModel):
    """Polymarket contract price snapshot."""

    timestamp: datetime
    contract_id: str
    yes_price: float
    no_price: float
    volume: float = 0.0
    spread: float | None = None
    liquidity: float | None = None


class OpenInterestData(BaseModel):
    """Open interest snapshot from Binance futures."""

    timestamp: datetime
    symbol: str = "BTCUSDT"
    open_interest: float
    sum_open_interest_value: float = 0.0


class LiquidationData(BaseModel):
    """Single forced liquidation order from Binance futures."""

    timestamp: datetime
    symbol: str = "BTCUSDT"
    side: str  # "BUY" or "SELL"
    qty: float
    price: float
    notional: float = 0.0


class GoogleTrendsData(BaseModel):
    """Daily Google Trends interest snapshot."""

    timestamp: datetime
    keyword: str = "Bitcoin"
    interest: int  # 0-100


class LongShortData(BaseModel):
    """Long/Short account ratio snapshot."""

    timestamp: datetime
    symbol: str = "BTCUSDT"
    source: str  # 'global', 'top_account', 'top_position', 'bybit_account'
    long_ratio: float
    short_ratio: float
    ls_ratio: float  # long_ratio / short_ratio


class MarketSnapshotData(BaseModel):
    """Snapshot of a Polymarket BTC market (hourly or 5-minute)."""

    condition_id: str
    market_title: str
    end_date: datetime
    snapshot_time: datetime
    hours_before_close: float
    up_price: float
    down_price: float
    volume: float
    outcome: int | None = None
    series_id: str = "10114"


class HolderSnapshotData(BaseModel):
    """Position of a holder in a market snapshot."""

    wallet: str
    outcome_index: int  # 0=Up, 1=Down
    amount: float
    name: str = ""
    pseudonym: str = ""


class TraderStatsData(BaseModel):
    """Trader stats from the Polymarket leaderboard."""

    wallet: str
    pnl: float
    vol: float
    rank: int | None = None
    verified_badge: bool = False


class FeatureVector(BaseModel):
    """Computed feature vector for a single timestamp."""

    timestamp: datetime
    features: dict = Field(default_factory=dict)
    target: int | None = None  # 1=up, 0=down, None=unresolved
