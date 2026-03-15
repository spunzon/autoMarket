import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func


class Base(DeclarativeBase):
    pass


class RawKline(Base):
    __tablename__ = "raw_klines"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    symbol = Column(String, default="BTCUSDT", primary_key=True)
    interval = Column(String, default="5m", primary_key=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    quote_volume = Column(Float)
    taker_buy_volume = Column(Float)
    taker_sell_volume = Column(Float)
    num_trades = Column(Integer)


class RawFunding(Base):
    __tablename__ = "raw_funding"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    symbol = Column(String, default="BTCUSDT", primary_key=True)
    funding_rate = Column(Float, nullable=False)
    mark_price = Column(Float)
    index_price = Column(Float)


class RawPolymarket(Base):
    __tablename__ = "raw_polymarket"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    contract_id = Column(String, primary_key=True)
    yes_price = Column(Float, nullable=False)
    no_price = Column(Float, nullable=False)
    volume = Column(Float)
    spread = Column(Float)
    liquidity = Column(Float)


class RawOpenInterest(Base):
    __tablename__ = "raw_open_interest"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    symbol = Column(String, default="BTCUSDT", primary_key=True)
    open_interest = Column(Float, nullable=False)
    sum_open_interest_value = Column(Float)


class RawLiquidation(Base):
    __tablename__ = "raw_liquidations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    symbol = Column(String, nullable=False)
    side = Column(String, nullable=False)  # "BUY" or "SELL"
    qty = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    notional = Column(Float)

    __table_args__ = (
        UniqueConstraint("timestamp", "symbol", "side", "price", name="uq_liquidation"),
        Index("ix_raw_liquidations_timestamp", "timestamp"),
    )


class RawGoogleTrends(Base):
    __tablename__ = "raw_google_trends"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    keyword = Column(String, primary_key=True)
    interest = Column(Integer, nullable=False)


class Feature(Base):
    __tablename__ = "features"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    feature_data = Column(JSONB, nullable=False)
    target = Column(Integer, nullable=True)


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    model_name = Column(String, nullable=False)
    probability = Column(Float, nullable=False)
    uncertainty = Column(Float)
    regime = Column(String, nullable=True)
    polymarket_price = Column(Float)
    edge = Column(Float)
    actual_outcome = Column(Integer, nullable=True)
    features_snapshot = Column(JSONB)


class ModelRegistry(Base):
    __tablename__ = "model_registry"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_name = Column(String, nullable=False)
    version = Column(Integer, nullable=False)
    trained_at = Column(DateTime(timezone=True), server_default=func.now())
    training_samples = Column(Integer)
    train_brier_score = Column(Float)
    val_brier_score = Column(Float)
    artifact_path = Column(String)
    config = Column(JSONB)
    is_active = Column(Boolean, default=False)

    __table_args__ = (UniqueConstraint("model_name", "version", name="uq_model_version"),)


class RawOrderbook(Base):
    __tablename__ = "raw_orderbook"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    symbol = Column(String(20), nullable=False, default="BTCUSDT")
    mid_price = Column(Float, nullable=False)
    bid_vol_05pct = Column(Float)
    ask_vol_05pct = Column(Float)
    imbalance_05pct = Column(Float)
    bid_vol_1pct = Column(Float)
    ask_vol_1pct = Column(Float)
    imbalance_1pct = Column(Float)
    bid_vol_2pct = Column(Float)
    ask_vol_2pct = Column(Float)
    imbalance_2pct = Column(Float)
    bid_levels_05pct = Column(Integer)
    ask_levels_05pct = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("idx_raw_orderbook_ts", "timestamp"),)


class RawDeribitOptions(Base):
    __tablename__ = "raw_deribit_options"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False)
    currency = Column(String(10), nullable=False, default="BTC")
    put_call_ratio = Column(Float)
    iv_skew_25d = Column(Float)
    atm_iv = Column(Float)
    total_open_interest = Column(Float)
    put_volume = Column(Float)
    call_volume = Column(Float)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("idx_raw_deribit_ts", "timestamp"),)


class RawLongShort(Base):
    __tablename__ = "raw_long_short"

    timestamp = Column(DateTime(timezone=True), primary_key=True)
    symbol = Column(String, primary_key=True)
    source = Column(String, primary_key=True)  # global/top_account/top_position/bybit_account
    long_ratio = Column(Float)
    short_ratio = Column(Float)
    ls_ratio = Column(Float)


class PolymarketMarketSnapshot(Base):
    __tablename__ = "polymarket_market_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    condition_id = Column(String, nullable=False, index=True)
    market_title = Column(String)
    end_date = Column(DateTime(timezone=True), nullable=False)
    snapshot_time = Column(DateTime(timezone=True), nullable=False)
    hours_before_close = Column(Float, nullable=False)
    up_price = Column(Float)
    down_price = Column(Float)
    volume = Column(Float)
    outcome = Column(Integer, nullable=True)
    series_id = Column(String, nullable=False, default="10114", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("condition_id", "snapshot_time", name="uq_market_snapshot"),)


class PolymarketHolderSnapshot(Base):
    __tablename__ = "polymarket_holder_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    snapshot_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    wallet = Column(String, nullable=False)
    outcome_index = Column(Integer, nullable=False)
    amount = Column(Float, nullable=False)
    name = Column(String, default="")
    pseudonym = Column(String, default="")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PolymarketTraderStats(Base):
    __tablename__ = "polymarket_trader_stats"

    wallet = Column(String, primary_key=True)
    pnl = Column(Float)
    vol = Column(Float)
    rank = Column(Integer, nullable=True)
    verified_badge = Column(Boolean, default=False)
    last_updated = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    condition_id = Column(String, nullable=False, index=True)
    market_end_date = Column(DateTime(timezone=True), nullable=False)
    series_id = Column(String, nullable=False, default="10684")
    model_name = Column(String, nullable=False)
    model_version = Column(Integer, nullable=False)
    model_prob = Column(Float, nullable=False)
    market_prob = Column(Float, nullable=False)
    edge = Column(Float, nullable=False)
    direction = Column(String, nullable=False)  # "up" or "down"
    entry_price = Column(Float, nullable=False)
    bet_size = Column(Float, nullable=False)
    kelly_fraction = Column(Float, nullable=False)
    outcome = Column(Integer, nullable=True)  # NULL=open, 1=Up, 0=Down
    pnl = Column(Float, nullable=True)
    settled_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    features_snapshot = Column(JSONB, nullable=True)

    __table_args__ = (
        UniqueConstraint("condition_id", "model_name", name="uq_paper_trade_market_model"),
    )


class LiveTrade(Base):
    __tablename__ = "live_trades"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    condition_id = Column(String, nullable=False, index=True)
    series_id = Column(String, nullable=False)
    order_id = Column(String, nullable=False, unique=True)
    direction = Column(String(4), nullable=False)  # "up" or "down"
    model_name = Column(String, nullable=False)
    model_version = Column(Integer, nullable=False)
    model_prob = Column(Float, nullable=False)
    edge = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=False)
    requested_size = Column(Float, nullable=False)
    filled_size = Column(Float, nullable=True)
    avg_fill_price = Column(Float, nullable=True)
    status = Column(String(20), nullable=False, default="pending")
    market_end_date = Column(DateTime(timezone=True), nullable=False)
    outcome = Column(Integer, nullable=True)
    pnl = Column(Float, nullable=True)
    fee_paid = Column(Float, nullable=True)
    is_dry_run = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    settled_at = Column(DateTime(timezone=True), nullable=True)


class DataHealth(Base):
    __tablename__ = "data_health"

    source = Column(String, primary_key=True)
    status = Column(String, nullable=False, default="unknown")
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_check_at = Column(DateTime(timezone=True), nullable=True)
    total_records = Column(Integer, default=0)
    gap_count = Column(Integer, default=0)
    gap_hours = Column(JSONB, default=list)
    details = Column(JSONB, default=dict)
