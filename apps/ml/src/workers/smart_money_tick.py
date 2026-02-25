"""Smart money tick — runs every 1 minute for BTC hourly markets.

Evaluates each active BTC hourly market (series_id=10114) and captures
holder positioning snapshots at specific times before market close.
"""

from __future__ import annotations

from src.data.collectors.smart_money import SmartMoneyCollector
from src.workers.smart_money_tick_base import run_tick

# Offsets before market close when we take snapshots (seconds).
SNAPSHOT_OFFSETS_SECONDS: list[int] = [
    18000,  # 5h
    14400,  # 4h
    10800,  # 3h
    7200,  # 2h
    6300,  # 1h45m
    5400,  # 1h30m
    4500,  # 1h15m
    4200,  # 1h10m
    3900,  # 1h5m
    60,  # 1m
]

SNAPSHOT_TOLERANCE_SECONDS = 30


async def smart_money_tick() -> None:
    """Tick every 1 minute for hourly BTC markets."""
    collector = SmartMoneyCollector()  # default series_id="10114"
    await run_tick(
        collector,
        offsets=SNAPSHOT_OFFSETS_SECONDS,
        tolerance=SNAPSHOT_TOLERANCE_SECONDS,
        label="smart_money_hourly",
    )
