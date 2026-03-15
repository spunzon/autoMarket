"""SQLAlchemy model for BTC touch markets (series 10016)."""

import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from src.data.db.models import Base


class BtcTouchMarket(Base):
    __tablename__ = "btc_touch_markets"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    condition_id = Column(String, nullable=False, unique=True)
    market_title = Column(String)
    end_date = Column(DateTime(timezone=True), nullable=False)
    target_price = Column(Float, nullable=False)
    creation_date = Column(DateTime(timezone=True))
    resolved = Column(Boolean, default=False)
    outcome = Column(Integer)  # 1=touched, 0=didn't touch
    market_price_at_snapshot = Column(Float)
    btc_price_at_snapshot = Column(Float)
    btc_vol_24h = Column(Float)
    btc_vol_7d = Column(Float)
    btc_vol_30d = Column(Float)
    distance_pct = Column(Float)
    abs_distance_pct = Column(Float)
    days_remaining = Column(Float)
    bs_prob_nodrift = Column(Float)
    bs_prob_withdrift = Column(Float)
    bs_edge = Column(Float)
    btc_return_7d = Column(Float)
    btc_return_30d = Column(Float)
    btc_momentum_toward_target = Column(Float)
    is_upside_touch = Column(Integer)
    fraction_elapsed = Column(Float)
    vol_ratio = Column(Float)
    deribit_iv_at_snapshot = Column(Float)
    bs_prob_withdrift_adjusted = Column(Float)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        Index("idx_btc_touch_end_date", "end_date"),
        Index("idx_btc_touch_resolved", "resolved"),
    )
