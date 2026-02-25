"""Tests for smart_money_tick — scheduling logic and snapshot orchestration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from src.data.schemas import HolderSnapshotData, TraderStatsData
from src.workers.smart_money_tick import (
    SNAPSHOT_OFFSETS_SECONDS,
    SNAPSHOT_TOLERANCE_SECONDS,
    smart_money_tick,
)
from src.workers.smart_money_tick_base import match_snapshot_offset

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

BASE = "src.workers.smart_money_tick_base"


def _async_return(value):
    async def _inner(*args, **kwargs):
        return value

    return _inner


def _async_raise(exc):
    async def _inner(*args, **kwargs):
        raise exc

    return _inner


def _make_market(end_date: datetime) -> dict:
    return {
        "conditionId": "0xtest123",
        "title": "Bitcoin Up or Down - Test",
        "endDate": end_date.isoformat(),
        "volume": 10000.0,
        "up_price": 0.55,
        "down_price": 0.45,
    }


def _sample_holders() -> list[HolderSnapshotData]:
    return [
        HolderSnapshotData(wallet="0xwallet1", outcome_index=0, amount=5000.0, name="alice"),
        HolderSnapshotData(wallet="0xwallet2", outcome_index=1, amount=3000.0, name="bob"),
    ]


def _sample_stats() -> list[TraderStatsData]:
    return [
        TraderStatsData(wallet="0xwallet1", pnl=15000.0, vol=120000.0, rank=42),
    ]


# ---------------------------------------------------------------------------
# Tests — match_snapshot_offset
# ---------------------------------------------------------------------------


class TestMatchSnapshotOffset:
    def test_exact_match(self):
        for offset in SNAPSHOT_OFFSETS_SECONDS:
            assert match_snapshot_offset(float(offset), SNAPSHOT_OFFSETS_SECONDS) == offset

    def test_within_tolerance(self):
        for offset in SNAPSHOT_OFFSETS_SECONDS:
            assert match_snapshot_offset(float(offset + 15), SNAPSHOT_OFFSETS_SECONDS) == offset
            assert match_snapshot_offset(float(offset - 15), SNAPSHOT_OFFSETS_SECONDS) == offset

    def test_at_tolerance_boundary(self):
        offset = SNAPSHOT_OFFSETS_SECONDS[0]
        assert (
            match_snapshot_offset(
                float(offset + SNAPSHOT_TOLERANCE_SECONDS),
                SNAPSHOT_OFFSETS_SECONDS,
                tolerance=SNAPSHOT_TOLERANCE_SECONDS,
            )
            == offset
        )

    def test_no_match(self):
        assert match_snapshot_offset(9999.0, SNAPSHOT_OFFSETS_SECONDS) is None
        assert match_snapshot_offset(0.0, SNAPSHOT_OFFSETS_SECONDS) is None

    def test_outside_tolerance(self):
        offset = SNAPSHOT_OFFSETS_SECONDS[0]
        assert match_snapshot_offset(float(offset + 60), SNAPSHOT_OFFSETS_SECONDS) is None


# ---------------------------------------------------------------------------
# Tests — smart_money_tick
# ---------------------------------------------------------------------------


class TestSmartMoneyTick:
    @pytest.mark.asyncio
    async def test_takes_snapshot(self):
        """Tick should take a snapshot when time_to_close matches an offset."""
        now = datetime.now(UTC)
        end_date = now + timedelta(seconds=18000)  # 5h from now
        market = _make_market(end_date)

        mock_session = MagicMock()
        holders = _sample_holders()
        stats = _sample_stats()

        with (
            patch("src.workers.smart_money_tick.SmartMoneyCollector") as MockCollector,
            patch(f"{BASE}.SessionLocal", return_value=mock_session),
            patch(f"{BASE}.snapshot_exists", return_value=False),
            patch(f"{BASE}.get_stale_wallets", return_value=["0xwallet1"]),
            patch(f"{BASE}.upsert_market_snapshot", return_value="uuid-1"),
            patch(f"{BASE}.insert_holder_snapshots") as mock_insert_h,
            patch(f"{BASE}.upsert_trader_stats") as mock_upsert_ts,
            patch(f"{BASE}.get_unresolved_markets", return_value=[]),
        ):
            instance = MockCollector.return_value
            instance.series_id = "10114"
            instance.fetch_active_markets = _async_return([market])
            instance.fetch_holders = _async_return(holders)
            instance.fetch_multiple_trader_stats = _async_return(stats)

            await smart_money_tick()

        mock_insert_h.assert_called_once()
        mock_upsert_ts.assert_called_once()

    @pytest.mark.asyncio
    async def test_skips_existing_snapshot(self):
        """Tick should skip if snapshot already exists."""
        now = datetime.now(UTC)
        end_date = now + timedelta(seconds=18000)
        market = _make_market(end_date)

        mock_session = MagicMock()

        with (
            patch("src.workers.smart_money_tick.SmartMoneyCollector") as MockCollector,
            patch(f"{BASE}.SessionLocal", return_value=mock_session),
            patch(f"{BASE}.snapshot_exists", return_value=True),
            patch(f"{BASE}.upsert_market_snapshot") as mock_upsert,
            patch(f"{BASE}.get_unresolved_markets", return_value=[]),
        ):
            instance = MockCollector.return_value
            instance.series_id = "10114"
            instance.fetch_active_markets = _async_return([market])

            await smart_money_tick()

        mock_upsert.assert_not_called()

    @pytest.mark.asyncio
    async def test_resolves_outcomes(self):
        """Tick should resolve outcomes for closed markets."""
        mock_session = MagicMock()

        with (
            patch("src.workers.smart_money_tick.SmartMoneyCollector") as MockCollector,
            patch(f"{BASE}.SessionLocal", return_value=mock_session),
            patch(f"{BASE}.get_unresolved_markets", return_value=["0xclosed"]),
            patch(f"{BASE}.update_market_outcome") as mock_update,
        ):
            instance = MockCollector.return_value
            instance.series_id = "10114"
            instance.fetch_active_markets = _async_return([])
            instance.fetch_market_outcome = _async_return(1)

            await smart_money_tick()

        mock_update.assert_called_once_with(mock_session, "0xclosed", 1)

    @pytest.mark.asyncio
    async def test_stale_wallets_refreshed(self):
        """Only stale wallets should trigger leaderboard fetch."""
        now = datetime.now(UTC)
        end_date = now + timedelta(seconds=18000)
        market = _make_market(end_date)

        mock_session = MagicMock()
        holders = _sample_holders()

        with (
            patch("src.workers.smart_money_tick.SmartMoneyCollector") as MockCollector,
            patch(f"{BASE}.SessionLocal", return_value=mock_session),
            patch(f"{BASE}.snapshot_exists", return_value=False),
            patch(f"{BASE}.get_stale_wallets", return_value=[]),
            patch(f"{BASE}.upsert_market_snapshot", return_value="uuid-1"),
            patch(f"{BASE}.insert_holder_snapshots"),
            patch(f"{BASE}.upsert_trader_stats") as mock_upsert_ts,
            patch(f"{BASE}.get_unresolved_markets", return_value=[]),
        ):
            instance = MockCollector.return_value
            instance.series_id = "10114"
            instance.fetch_active_markets = _async_return([market])
            instance.fetch_holders = _async_return(holders)
            instance.fetch_multiple_trader_stats = _async_return([])

            await smart_money_tick()

        # No stale wallets → upsert_trader_stats not called (empty list)
        mock_upsert_ts.assert_not_called()

    @pytest.mark.asyncio
    async def test_collector_failure_non_fatal(self):
        """Error in one market should not stop others."""
        now = datetime.now(UTC)
        end_date = now + timedelta(seconds=18000)
        market_ok = _make_market(end_date)
        market_ok["conditionId"] = "0xok"
        market_bad = _make_market(end_date)
        market_bad["conditionId"] = "0xbad"

        mock_session = MagicMock()

        async def _holders_side_effect(cid):
            if cid == "0xbad":
                raise RuntimeError("API down")
            return _sample_holders()

        with (
            patch("src.workers.smart_money_tick.SmartMoneyCollector") as MockCollector,
            patch(f"{BASE}.SessionLocal", return_value=mock_session),
            patch(f"{BASE}.snapshot_exists", return_value=False),
            patch(f"{BASE}.get_stale_wallets", return_value=[]),
            patch(f"{BASE}.upsert_market_snapshot", return_value="uuid-1"),
            patch(f"{BASE}.insert_holder_snapshots") as mock_insert,
            patch(f"{BASE}.upsert_trader_stats"),
            patch(f"{BASE}.get_unresolved_markets", return_value=[]),
        ):
            instance = MockCollector.return_value
            instance.series_id = "10114"
            instance.fetch_active_markets = _async_return([market_bad, market_ok])
            instance.fetch_holders = _holders_side_effect
            instance.fetch_multiple_trader_stats = _async_return([])

            # Should NOT raise
            await smart_money_tick()

        # The good market should still have been processed
        assert mock_insert.call_count == 1

    @pytest.mark.asyncio
    async def test_fetch_markets_failure_handled(self):
        """If fetching markets fails entirely, tick should not raise."""
        with patch("src.workers.smart_money_tick.SmartMoneyCollector") as MockCollector:
            instance = MockCollector.return_value
            instance.series_id = "10114"
            instance.fetch_active_markets = _async_raise(RuntimeError("network"))

            # Should NOT raise
            await smart_money_tick()
