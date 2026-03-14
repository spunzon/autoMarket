"""Telegram notifications for live trading alerts."""

from __future__ import annotations

import logging
import os
import time
from collections import deque

log = logging.getLogger(__name__)

# Rate limit: max messages per window
_RATE_LIMIT_MAX = 5
_RATE_LIMIT_WINDOW_S = 60


class TelegramNotifier:
    """Send trading alerts via Telegram. Degrades gracefully if unconfigured."""

    def __init__(
        self,
        bot_token: str | None = None,
        chat_id: str | None = None,
    ) -> None:
        self.bot_token = bot_token if bot_token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = chat_id if chat_id is not None else os.environ.get("TELEGRAM_ALERT_CHAT_ID", "")
        self.enabled = bool(self.bot_token and self.chat_id)
        self._send_times: deque[float] = deque()

        if not self.enabled:
            log.info("TelegramNotifier disabled: missing bot_token or chat_id")

    def _rate_limited(self) -> bool:
        """Return True if sending would exceed rate limit."""
        now = time.monotonic()
        # Purge timestamps older than the window
        while self._send_times and now - self._send_times[0] > _RATE_LIMIT_WINDOW_S:
            self._send_times.popleft()
        return len(self._send_times) >= _RATE_LIMIT_MAX

    def _send(self, text: str) -> bool:
        """Send a message via Telegram Bot API. Returns True on success."""
        if not self.enabled:
            log.info("[notifier] (no telegram) %s", text)
            return False

        if self._rate_limited():
            log.warning("[notifier] Rate limited, dropping message")
            return False

        try:
            import json
            import urllib.request

            url = (
                f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            )
            payload = json.dumps({
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "Markdown",
            }).encode()
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                resp.read()
            self._send_times.append(time.monotonic())
            return True
        except Exception:
            log.exception("[notifier] Failed to send Telegram message")
            return False

    def notify_trade(self, trade_data: dict) -> bool:
        """Notify about a new trade placement."""
        cid = trade_data.get("condition_id", "?")[:12]
        direction = trade_data.get("direction", "?")
        size = trade_data.get("requested_size", 0)
        price = trade_data.get("entry_price", 0)
        edge = trade_data.get("edge", 0)
        msg = (
            f"🔔 *New Trade*\n"
            f"Market: `{cid}`\n"
            f"Direction: *{direction}*\n"
            f"Size: ${size:.2f} @ {price:.3f}\n"
            f"Edge: {edge:.1%}"
        )
        return self._send(msg)

    def notify_settlement(self, trade_data: dict) -> bool:
        """Notify about a trade settlement (P&L result)."""
        cid = trade_data.get("condition_id", "?")[:12]
        pnl = trade_data.get("pnl", 0)
        outcome = trade_data.get("outcome", "?")
        icon = "✅" if pnl >= 0 else "❌"
        msg = (
            f"{icon} *Trade Settled*\n"
            f"Market: `{cid}`\n"
            f"Outcome: {outcome}\n"
            f"P&L: ${pnl:+.2f}"
        )
        return self._send(msg)

    def notify_daily_summary(self, metrics: dict) -> bool:
        """Send daily trading summary."""
        msg = (
            f"📊 *Daily Summary*\n"
            f"Trades: {metrics.get('trades', 0)}\n"
            f"Win rate: {metrics.get('win_rate', 0):.1%}\n"
            f"P&L: ${metrics.get('pnl', 0):+.2f}\n"
            f"Open: {metrics.get('open_trades', 0)}"
        )
        return self._send(msg)

    def notify_circuit_breaker(self, reason: str) -> bool:
        """Urgent alert: circuit breaker triggered."""
        msg = f"🚨 *CIRCUIT BREAKER*\nReason: {reason}"
        return self._send(msg)
