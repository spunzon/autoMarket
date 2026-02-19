"""Tests for DB query helpers (upsert_klines, upsert_funding_rates, upsert_polymarket)."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.data.db.models import Base, RawFunding, RawKline, RawPolymarket
from src.data.db.queries import (
    get_latest_kline_timestamp,
    upsert_funding_rates,
    upsert_klines,
    upsert_polymarket,
)
from src.data.schemas import FundingRateData, OHLCVData, PolymarketData

# ---------------------------------------------------------------------------
# Fixtures — in-memory SQLite won't work (we need pg_insert), so we use
# the real PostgreSQL from Docker Compose but in a transaction that rolls back.
# ---------------------------------------------------------------------------

_DEFAULT_DB_URL = "postgresql+psycopg://user:pass@db:5432/predictor"
DB_URL = os.environ.get("DATABASE_URL", _DEFAULT_DB_URL)
# CI sets postgresql:// (no driver); SQLAlchemy needs postgresql+psycopg://
if DB_URL.startswith("postgresql://"):
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg://", 1)


@pytest.fixture(scope="module")
def engine():
    eng = create_engine(DB_URL)
    Base.metadata.create_all(eng)
    yield eng
    # Don't drop — other tests/services share the DB


@pytest.fixture()
def session(engine):
    """Provide a transactional session that rolls back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    sess = Session(bind=connection)
    yield sess
    sess.close()
    transaction.rollback()
    connection.close()


# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------

TS1 = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
TS2 = datetime(2024, 1, 1, 0, 5, tzinfo=UTC)


def _kline(ts: datetime, close: float = 42000.0) -> OHLCVData:
    return OHLCVData(
        timestamp=ts,
        symbol="BTCUSDT",
        open=41900.0,
        high=42100.0,
        low=41800.0,
        close=close,
        volume=100.0,
        quote_volume=4200000.0,
        taker_buy_volume=55.0,
        taker_sell_volume=45.0,
        num_trades=500,
    )


def _polymarket(ts: datetime, yes_price: float = 0.55) -> PolymarketData:
    return PolymarketData(
        timestamp=ts,
        contract_id="0xtest_condition_id",
        yes_price=yes_price,
        no_price=1.0 - yes_price,
        volume=10000.0,
        spread=0.02,
        liquidity=5000.0,
    )


def _funding(ts: datetime, rate: float = 0.0001) -> FundingRateData:
    return FundingRateData(
        timestamp=ts,
        symbol="BTCUSDT",
        funding_rate=rate,
        mark_price=42000.0,
        index_price=41990.0,
    )


# ---------------------------------------------------------------------------
# Upsert klines
# ---------------------------------------------------------------------------


class TestUpsertKlines:
    def test_insert_new_rows(self, session: Session):
        count = upsert_klines(session, [_kline(TS1), _kline(TS2)])
        assert count == 2

        rows = session.execute(select(RawKline).order_by(RawKline.timestamp)).scalars().all()
        assert len(rows) >= 2

    def test_upsert_updates_existing(self, session: Session):
        upsert_klines(session, [_kline(TS1, close=42000.0)])
        upsert_klines(session, [_kline(TS1, close=42500.0)])

        row = session.execute(
            select(RawKline).where(RawKline.timestamp == TS1, RawKline.symbol == "BTCUSDT")
        ).scalar_one()
        assert row.close == 42500.0

    def test_empty_list_returns_zero(self, session: Session):
        assert upsert_klines(session, []) == 0


# ---------------------------------------------------------------------------
# Upsert funding rates
# ---------------------------------------------------------------------------


class TestUpsertFundingRates:
    def test_insert_new_row(self, session: Session):
        count = upsert_funding_rates(session, [_funding(TS1)])
        assert count == 1

    def test_upsert_updates_existing(self, session: Session):
        upsert_funding_rates(session, [_funding(TS1, rate=0.0001)])
        upsert_funding_rates(session, [_funding(TS1, rate=0.0005)])

        row = session.execute(
            select(RawFunding).where(RawFunding.timestamp == TS1, RawFunding.symbol == "BTCUSDT")
        ).scalar_one()
        assert row.funding_rate == 0.0005

    def test_empty_list_returns_zero(self, session: Session):
        assert upsert_funding_rates(session, []) == 0


# ---------------------------------------------------------------------------
# Upsert Polymarket
# ---------------------------------------------------------------------------


class TestUpsertPolymarket:
    def test_insert_new_row(self, session: Session):
        count = upsert_polymarket(session, [_polymarket(TS1)])
        assert count == 1

    def test_upsert_updates_existing(self, session: Session):
        upsert_polymarket(session, [_polymarket(TS1, yes_price=0.55)])
        upsert_polymarket(session, [_polymarket(TS1, yes_price=0.60)])

        row = session.execute(
            select(RawPolymarket).where(
                RawPolymarket.timestamp == TS1,
                RawPolymarket.contract_id == "0xtest_condition_id",
            )
        ).scalar_one()
        assert row.yes_price == 0.60

    def test_empty_list_returns_zero(self, session: Session):
        assert upsert_polymarket(session, []) == 0


# ---------------------------------------------------------------------------
# Read helpers
# ---------------------------------------------------------------------------


class TestGetLatestKlineTimestamp:
    def test_returns_none_when_empty(self, session: Session):
        # Use a symbol that surely has no data
        result = get_latest_kline_timestamp(session, symbol="ZZZZZZ")
        assert result is None

    def test_returns_latest(self, session: Session):
        k1 = _kline(TS1)
        k1.symbol = "TESTUSDT"
        k2 = _kline(TS2)
        k2.symbol = "TESTUSDT"
        upsert_klines(session, [k1, k2])
        result = get_latest_kline_timestamp(session, symbol="TESTUSDT")
        assert result == TS2
