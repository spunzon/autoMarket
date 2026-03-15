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


class OrderbookData(BaseModel):
    """Order book snapshot with imbalance metrics at multiple depths."""

    timestamp: datetime
    symbol: str = "BTCUSDT"
    mid_price: float
    bid_vol_05pct: float = 0.0
    ask_vol_05pct: float = 0.0
    imbalance_05pct: float = 0.0
    bid_vol_1pct: float = 0.0
    ask_vol_1pct: float = 0.0
    imbalance_1pct: float = 0.0
    bid_vol_2pct: float = 0.0
    ask_vol_2pct: float = 0.0
    imbalance_2pct: float = 0.0
    bid_levels_05pct: int = 0
    ask_levels_05pct: int = 0


class DeribitOptionsData(BaseModel):
    """Deribit BTC options summary snapshot."""

    timestamp: datetime
    currency: str = "BTC"
    put_call_ratio: float | None = None
    iv_skew_25d: float | None = None
    atm_iv: float | None = None
    total_open_interest: float | None = None
    put_volume: float | None = None
    call_volume: float | None = None
    raw_json: dict | None = None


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


class TouchMarketData(BaseModel):
    """Parsed touch market from Gamma API (series 10016)."""

    condition_id: str
    title: str
    end_date: str
    creation_date: str = ""
    target_price: float
    resolved: bool = False
    outcome: int | None = None
    market_price: float | None = None
    volume: float = 0.0


class FeatureVector(BaseModel):
    """Computed feature vector for a single timestamp."""

    timestamp: datetime
    features: dict = Field(default_factory=dict)
    target: int | None = None  # 1=up, 0=down, None=unresolved
