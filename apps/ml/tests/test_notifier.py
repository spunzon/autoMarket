"""Tests for TelegramNotifier — graceful degradation and rate limiting."""

from __future__ import annotations

import time
from unittest.mock import patch

from src.trading.notifier import TelegramNotifier


class TestGracefulDegradation:
    def test_no_token_does_not_crash(self):
        n = TelegramNotifier(bot_token="", chat_id="")
        assert n.enabled is False
        assert n.notify_trade({"condition_id": "abc"}) is False

    def test_no_chat_id_does_not_crash(self):
        n = TelegramNotifier(bot_token="tok", chat_id="")
        assert n.enabled is False

    def test_all_methods_safe_without_token(self):
        n = TelegramNotifier(bot_token="", chat_id="")
        assert n.notify_trade({}) is False
        assert n.notify_settlement({}) is False
        assert n.notify_daily_summary({}) is False
        assert n.notify_circuit_breaker("test") is False

    def test_enabled_with_both(self):
        n = TelegramNotifier(bot_token="tok", chat_id="123")
        assert n.enabled is True


class TestRateLimiting:
    def test_rate_limit_blocks_after_max(self):
        n = TelegramNotifier(bot_token="tok", chat_id="123")
        # Simulate 5 recent sends
        now = time.monotonic()
        for i in range(5):
            n._send_times.append(now - i)
        assert n._rate_limited() is True

    def test_rate_limit_allows_after_window(self):
        n = TelegramNotifier(bot_token="tok", chat_id="123")
        # Simulate 5 sends > 60s ago
        old = time.monotonic() - 120
        for i in range(5):
            n._send_times.append(old - i)
        assert n._rate_limited() is False

    def test_rate_limit_allows_under_max(self):
        n = TelegramNotifier(bot_token="tok", chat_id="123")
        now = time.monotonic()
        for i in range(4):
            n._send_times.append(now - i)
        assert n._rate_limited() is False

    @patch("urllib.request.urlopen")
    def test_send_drops_when_rate_limited(self, mock_urlopen):
        n = TelegramNotifier(bot_token="tok", chat_id="123")
        now = time.monotonic()
        for _ in range(5):
            n._send_times.append(now)
        result = n.notify_trade({"condition_id": "abc"})
        assert result is False
        mock_urlopen.assert_not_called()
