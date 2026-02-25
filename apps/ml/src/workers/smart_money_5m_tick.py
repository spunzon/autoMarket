"""Smart money 5m tick — runs every 1 minute for BTC 5-minute markets.

Evaluates each active BTC 5-minute market (series_id=10684) and captures
holder positioning snapshots at specific times before market close.
"""

from __future__ import annotations

from src.data.collectors.smart_money import BTC_5M_SERIES_ID, SmartMoneyCollector
from src.workers.smart_money_tick_base import run_tick

# Offsets before market close when we take snapshots (seconds).
# Shorter than hourly because the market window is only 5 minutes.
SNAPSHOT_OFFSETS_SECONDS: list[int] = [
    600,  # T-10min
    300,  # T-5min
    240,  # T-4min
    180,  # T-3min
    120,  # T-2min
    60,  # T-1min
]

SNAPSHOT_TOLERANCE_SECONDS = 30


async def smart_money_5m_tick() -> None:
    """Tick every 1 minute for 5-minute BTC markets."""
    collector = SmartMoneyCollector(series_id=BTC_5M_SERIES_ID)
    await run_tick(
        collector,
        offsets=SNAPSHOT_OFFSETS_SECONDS,
        tolerance=SNAPSHOT_TOLERANCE_SECONDS,
        label="smart_money_5m",
    )
