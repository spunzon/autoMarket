"""Unit tests for trading module — mocked, no real API calls."""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from src.trading.wallet import (
    WalletNotConfiguredError,
    _get_private_key,
    get_wallet_address,
    is_configured,
)

# ---------------------------------------------------------------
# Wallet tests
# ---------------------------------------------------------------


class TestWalletIsConfigured:
    def test_not_configured_when_empty(self):
        with patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": ""}, clear=False):
            assert is_configured() is False

    def test_not_configured_when_missing(self):
        env = os.environ.copy()
        env.pop("POLYMARKET_PRIVATE_KEY", None)
        with patch.dict(os.environ, env, clear=True):
            assert is_configured() is False

    def test_configured_when_set(self):
        with patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": "ab" * 32}, clear=False):
            assert is_configured() is True


class TestGetPrivateKey:
    def test_raises_when_not_set(self):
        with (
            patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": ""}, clear=False),
            pytest.raises(WalletNotConfiguredError),
        ):
            _get_private_key()

    def test_strips_0x_prefix(self):
        raw = "ab" * 32
        with patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": f"0x{raw}"}, clear=False):
            assert _get_private_key() == raw

    def test_returns_raw_key(self):
        raw = "cd" * 32
        with patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": raw}, clear=False):
            assert _get_private_key() == raw


class TestGetWalletAddress:
    def test_derives_address(self):
        # Known test key (DO NOT use in production)
        test_key = "ac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
        with patch.dict(os.environ, {"POLYMARKET_PRIVATE_KEY": test_key}, clear=False):
            addr = get_wallet_address()
            assert addr.startswith("0x")
            assert len(addr) == 42


# ---------------------------------------------------------------
# CLOB Client tests (fully mocked)
# ---------------------------------------------------------------


class TestClobClientPlaceOrder:
    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_place_order_returns_order_id(self, mock_build):
        from src.trading.clob_client import place_order, reset_client

        mock_client = MagicMock()
        mock_client.create_order.return_value = MagicMock()
        mock_client.post_order.return_value = {"orderID": "order-123"}
        mock_build.return_value = mock_client

        reset_client()
        order_id = place_order(
            token_id="token-abc",
            side="BUY",
            price=0.55,
            size=10.0,
        )
        assert order_id == "order-123"
        mock_client.create_order.assert_called_once()
        mock_client.post_order.assert_called_once()

    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_place_order_insufficient_funds(self, mock_build):
        from src.trading.clob_client import InsufficientFundsError, place_order, reset_client

        mock_client = MagicMock()
        mock_client.create_order.side_effect = Exception("insufficient balance")
        mock_build.return_value = mock_client

        reset_client()
        with pytest.raises(InsufficientFundsError):
            place_order(token_id="t", side="BUY", price=0.5, size=10.0)

    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_place_order_market_closed(self, mock_build):
        from src.trading.clob_client import MarketClosedError, place_order, reset_client

        mock_client = MagicMock()
        mock_client.create_order.side_effect = Exception("market closed")
        mock_build.return_value = mock_client

        reset_client()
        with pytest.raises(MarketClosedError):
            place_order(token_id="t", side="SELL", price=0.5, size=5.0)


class TestClobClientCancelOrder:
    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_cancel_order_success(self, mock_build):
        from src.trading.clob_client import cancel_order, reset_client

        mock_client = MagicMock()
        mock_client.cancel.return_value = True
        mock_build.return_value = mock_client

        reset_client()
        assert cancel_order("order-123") is True
        mock_client.cancel.assert_called_once_with("order-123")


class TestClobClientGetOrderStatus:
    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_get_order_status(self, mock_build):
        from src.trading.clob_client import get_order_status, reset_client

        mock_client = MagicMock()
        mock_client.get_order.return_value = {
            "status": "MATCHED",
            "size_matched": "5.0",
            "original_size": "10.0",
        }
        mock_build.return_value = mock_client

        reset_client()
        status = get_order_status("order-456")
        assert status["status"] == "MATCHED"
        assert status["filled"] == 5.0
        assert status["remaining"] == 5.0


class TestClobClientGetFills:
    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_get_fills_empty(self, mock_build):
        from src.trading.clob_client import get_fills, reset_client

        mock_client = MagicMock()
        mock_client.get_trades.return_value = []
        mock_build.return_value = mock_client

        reset_client()
        fills = get_fills("condition-xyz")
        assert fills == []

    @patch("src.trading.clob_client._cached_client", None)
    @patch("src.trading.clob_client._build_client")
    def test_get_fills_with_data(self, mock_build):
        from src.trading.clob_client import get_fills, reset_client

        mock_client = MagicMock()
        mock_client.get_trades.return_value = [
            {"price": "0.55", "size": "10", "created_at": "2026-01-01", "side": "BUY"},
        ]
        mock_build.return_value = mock_client

        reset_client()
        fills = get_fills("condition-xyz")
        assert len(fills) == 1
        assert fills[0]["price"] == 0.55
        assert fills[0]["size"] == 10.0
