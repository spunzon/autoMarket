"""Hypothesis scanner: statistically scan all data tables for predictive signals.

Usage:
    docker compose exec ml-api python scripts/scan_hypotheses.py [--tables all] [--min-corr 0.03]

Output:
    - Prints ranked table of candidates to stdout
    - Writes/updates docs/hypotheses/queue.json
    - Writes scan report to docs/hypotheses/scan_YYYY-MM-DD.md
"""

from __future__ import annotations

import argparse
import json
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.feature_selection import mutual_info_classif

from src.data.db.session import get_engine

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# Paths relative to project root (mounted at /app in Docker)
PROJECT_ROOT = Path("/app")
HYPOTHESES_DIR = PROJECT_ROOT / "docs" / "hypotheses"

SERIES_ID = "10684"
TOLERANCE_MINUTES = 5
MIN_SAMPLES = 200
MIN_SAMPLES_APPROVED = 500

# Tables to scan with their timestamp column and relevant numeric columns
TABLE_CONFIGS: dict[str, dict] = {
    "raw_klines": {
        "ts_col": "timestamp",
        "filter": "symbol = 'BTCUSDT' AND interval = '5m'",
        "columns": [
            "open",
            "high",
            "low",
            "close",
            "volume",
            "quote_volume",
            "taker_buy_volume",
            "taker_sell_volume",
            "num_trades",
        ],
    },
    "raw_orderbook": {
        "ts_col": "timestamp",
        "filter": "symbol = 'BTCUSDT'",
        "columns": [
            "mid_price",
            "imbalance_05pct",
            "imbalance_1pct",
            "imbalance_2pct",
            "bid_vol_05pct",
            "ask_vol_05pct",
            "bid_vol_1pct",
            "ask_vol_1pct",
            "bid_vol_2pct",
            "ask_vol_2pct",
        ],
    },
    "raw_deribit_options": {
        "ts_col": "timestamp",
        "filter": "currency = 'BTC'",
        "columns": ["iv_skew_25d", "put_call_ratio", "atm_iv", "total_open_interest"],
    },
    "raw_long_short": {
        "ts_col": "timestamp",
        "filter": "symbol = 'BTCUSDT'",
        "columns": ["long_ratio", "short_ratio", "ls_ratio"],
        "group_by": "source",
    },
    "raw_open_interest": {
        "ts_col": "timestamp",
        "filter": "symbol = 'BTCUSDT'",
        "columns": ["open_interest", "sum_open_interest_value"],
    },
    "raw_funding": {
        "ts_col": "timestamp",
        "filter": "symbol = 'BTCUSDT'",
        "columns": ["funding_rate", "mark_price", "index_price"],
    },
}

# Leakage risk assessment by table
LEAKAGE_RISK: dict[str, str] = {
    "raw_klines": "LOW",  # fixed-interval candles, independent of market close
    "raw_orderbook": "LOW",  # periodic snapshots
    "raw_deribit_options": "LOW",  # periodic snapshots
    "raw_long_short": "LOW",  # fixed-interval API data
    "raw_open_interest": "LOW",  # fixed-interval API data
    "raw_funding": "MEDIUM",  # updates at funding intervals, may lag
}

# Known experiments (signal names already tested)
KNOWN_EXPERIMENTS: set[str] = {
    "funding_rate",
    "funding_rate_zscore",
    "funding_rate_ma",
    "funding_rate_change",
    "funding_extreme",
    "funding_cumulative_3d",
    "oi_change_1h",
    "oi_change_4h",
    "oi_change_24h",
    "oi_current",
    "ofi_5m",
    "ofi_15m",
    "ofi_30m",
    "ofi_60m",
    "ofi_momentum",
    "ofi_extreme",
    "volume_spike",
    "buy_sell_divergence",
    "buy_sell_ratio",
    "regime_transition_prob",
    "regime_max_prob",
    "hurst_168h",
    "hurst_336h",
    "hurst_720h",
    "ls_global_ratio",
    "ls_top_account_ratio",
    "ls_top_position_ratio",
    "ls_top_vs_global",
    "ls_top_ratio_change_3h",
    "btc_basis",
    "btc_basis_change_15m",
    "btc_funding_premium",
}

# Theoretical basis auto-generation
SIGNAL_DESCRIPTIONS: dict[str, str] = {
    "imbalance": "Order book imbalance reflects supply/demand pressure at given depth",
    "bid_vol": "Bid-side volume at depth reflects buy-side liquidity/support",
    "ask_vol": "Ask-side volume at depth reflects sell-side liquidity/resistance",
    "mid_price": "Order book mid price reflects current fair value consensus",
    "iv_skew": "IV skew reflects directional sentiment in options market",
    "put_call_ratio": "Put/call ratio reflects hedging demand and bearish sentiment",
    "atm_iv": "ATM implied volatility reflects expected future price movement",
    "total_open_interest": "Options OI reflects total derivative market exposure",
    "long_ratio": "Long ratio reflects bullish positioning of traders",
    "short_ratio": "Short ratio reflects bearish positioning of traders",
    "ls_ratio": "Long/short ratio reflects net directional positioning",
    "open_interest": "Futures OI reflects total leveraged exposure",
    "sum_open_interest_value": "OI value reflects total notional derivative exposure",
    "funding_rate": "Funding rate reflects premium between perp and spot price",
    "mark_price": "Mark price reflects fair value used for liquidation",
    "index_price": "Index price reflects aggregate spot price across exchanges",
    "volume": "Trading volume reflects market activity and conviction",
    "quote_volume": "Quote volume reflects total value traded",
    "taker_buy_volume": "Taker buy volume reflects aggressive buying pressure",
    "taker_sell_volume": "Taker sell volume reflects aggressive selling pressure",
    "num_trades": "Number of trades reflects market participation breadth",
    "close": "Closing price reflects end-of-period consensus",
    "open": "Opening price reflects start-of-period consensus",
    "high": "High price reflects maximum buying pressure in period",
    "low": "Low price reflects maximum selling pressure in period",
    "basis": "Perp/spot basis reflects leveraged demand premium",
}


@dataclass
class HypothesisCandidate:
    signal_name: str
    source_table: str
    source_column: str
    formula: str
    correlation: float
    p_value: float
    mutual_info: float
    n_samples: int
    data_available_since: str
    theoretical_basis: str
    leakage_risk: str
    status: str = "approved"
    rejection_reason: str | None = None
    ready_date: str | None = None
    id: str = ""


def _generate_basis(signal_name: str) -> str:
    """Auto-generate theoretical basis from signal name."""
    for key, desc in SIGNAL_DESCRIPTIONS.items():
        if key in signal_name.lower():
            return desc
    return f"Statistical signal from {signal_name}"


def load_outcomes(engine) -> pd.DataFrame:
    """Load all resolved outcomes from polymarket_market_snapshots."""
    query = f"""
        SELECT snapshot_time, outcome
        FROM polymarket_market_snapshots
        WHERE outcome IS NOT NULL
          AND series_id = '{SERIES_ID}'
        ORDER BY snapshot_time
    """
    df = pd.read_sql(query, engine, parse_dates=["snapshot_time"])
    logger.info("Loaded %d outcomes", len(df))
    return df


def load_table_data(engine, table: str, config: dict) -> pd.DataFrame:
    """Load data from a signal table."""
    ts_col = config["ts_col"]
    columns = config["columns"]
    filt = config.get("filter", "1=1")
    group_by = config.get("group_by")

    cols = ", ".join([ts_col] + columns + ([group_by] if group_by else []))
    query = f"SELECT {cols} FROM {table} WHERE {filt} ORDER BY {ts_col}"

    df = pd.read_sql(query, engine, parse_dates=[ts_col])
    logger.info("Loaded %d rows from %s", len(df), table)
    return df


def compute_cross_features(engine) -> pd.DataFrame | None:
    """Compute cross-table features like perp/spot basis."""
    try:
        spot_q = """
            SELECT timestamp, close as spot_close
            FROM raw_klines
            WHERE symbol = 'BTCUSDT' AND interval = '5m'
            ORDER BY timestamp
        """
        perp_q = """
            SELECT timestamp, close as perp_close
            FROM raw_klines
            WHERE symbol = 'BTCUSDT_PERP' AND interval = '5m'
            ORDER BY timestamp
        """
        spot = pd.read_sql(spot_q, engine, parse_dates=["timestamp"])
        perp = pd.read_sql(perp_q, engine, parse_dates=["timestamp"])

        if spot.empty or perp.empty:
            logger.info("No perp or spot data for basis computation")
            return None

        merged = pd.merge_asof(
            perp.sort_values("timestamp"),
            spot.sort_values("timestamp"),
            on="timestamp",
            tolerance=pd.Timedelta("1min"),
        )
        merged = merged.dropna(subset=["spot_close", "perp_close"])
        if merged.empty:
            return None

        merged["basis_pct"] = (merged["perp_close"] - merged["spot_close"]) / merged["spot_close"]
        return merged[["timestamp", "basis_pct"]]
    except Exception:
        logger.warning("Could not compute cross features (basis)")
        return None


def scan_signal(
    outcomes: pd.DataFrame,
    signal_df: pd.DataFrame,
    ts_col: str,
    col: str,
    table: str,
    min_corr: float,
    source_suffix: str = "",
) -> HypothesisCandidate | None:
    """Join a single signal column to outcomes and compute statistics."""
    sig = signal_df[[ts_col, col]].dropna(subset=[col]).copy()
    sig = sig.rename(columns={ts_col: "signal_time"})
    sig = sig.sort_values("signal_time")

    out = outcomes.copy().sort_values("snapshot_time")

    merged = pd.merge_asof(
        out,
        sig,
        left_on="snapshot_time",
        right_on="signal_time",
        tolerance=pd.Timedelta(f"{TOLERANCE_MINUTES}min"),
        direction="nearest",
    )
    merged = merged.dropna(subset=[col])

    n = len(merged)
    if n < MIN_SAMPLES:
        return None

    signal_values = merged[col].values
    outcome_values = merged["outcome"].values

    # Skip constant signals
    if np.std(signal_values) < 1e-12:
        return None

    # Spearman correlation + p-value
    corr, p_val = stats.spearmanr(signal_values, outcome_values)

    if abs(corr) < min_corr or p_val >= 0.05:
        return None

    # Mutual information
    try:
        mi = mutual_info_classif(
            signal_values.reshape(-1, 1),
            outcome_values.astype(int),
            discrete_features=False,
            random_state=42,
        )[0]
    except Exception:
        mi = 0.0

    signal_name = f"{col}{source_suffix}"
    formula = f"{col}" if not source_suffix else f"{col} (source={source_suffix.strip('_')})"
    first_date = sig["signal_time"].min()

    # Determine status
    leakage = LEAKAGE_RISK.get(table, "MEDIUM")
    already_tested = signal_name.lower().replace("_", "") in {
        s.lower().replace("_", "") for s in KNOWN_EXPERIMENTS
    }

    if already_tested:
        status = "rejected"
        reason = "Already tested in prior experiments"
    elif leakage == "HIGH":
        status = "rejected"
        reason = "High leakage risk"
    elif n < MIN_SAMPLES_APPROVED:
        status = "waiting_data"
        reason = None
    elif abs(corr) < min_corr:
        status = "rejected"
        reason = f"|correlation| {abs(corr):.4f} below threshold"
    else:
        status = "approved"
        reason = None

    return HypothesisCandidate(
        signal_name=signal_name,
        source_table=table,
        source_column=col,
        formula=formula,
        correlation=round(float(corr), 6),
        p_value=round(float(p_val), 8),
        mutual_info=round(float(mi), 6),
        n_samples=n,
        data_available_since=first_date.isoformat() if pd.notna(first_date) else "unknown",
        theoretical_basis=_generate_basis(signal_name),
        leakage_risk=leakage,
        status=status,
        rejection_reason=reason,
    )


def run_scan(tables: list[str], min_corr: float) -> list[HypothesisCandidate]:
    """Run the full hypothesis scan."""
    engine = get_engine()
    outcomes = load_outcomes(engine)

    if outcomes.empty:
        logger.error("No outcomes found — cannot scan")
        return []

    candidates: list[HypothesisCandidate] = []

    for table in tables:
        config = TABLE_CONFIGS.get(table)
        if config is None:
            logger.warning("Unknown table: %s", table)
            continue

        try:
            data = load_table_data(engine, table, config)
        except Exception:
            logger.exception("Failed to load %s", table)
            continue

        if data.empty:
            logger.warning("No data in %s", table)
            continue

        ts_col = config["ts_col"]
        group_by = config.get("group_by")

        if group_by and group_by in data.columns:
            for source_val, group_df in data.groupby(group_by):
                for col in config["columns"]:
                    if col == group_by:
                        continue
                    candidate = scan_signal(
                        outcomes,
                        group_df,
                        ts_col,
                        col,
                        table,
                        min_corr,
                        source_suffix=f"_{source_val}",
                    )
                    if candidate:
                        candidates.append(candidate)
        else:
            for col in config["columns"]:
                candidate = scan_signal(outcomes, data, ts_col, col, table, min_corr)
                if candidate:
                    candidates.append(candidate)

    # Scan cross-features (basis)
    logger.info("Scanning cross-features (perp/spot basis)...")
    basis_df = compute_cross_features(engine)
    if basis_df is not None and not basis_df.empty:
        candidate = scan_signal(
            outcomes,
            basis_df,
            "timestamp",
            "basis_pct",
            "raw_klines (cross)",
            min_corr,
        )
        if candidate:
            candidate.formula = "(perp_close - spot_close) / spot_close"
            candidate.theoretical_basis = SIGNAL_DESCRIPTIONS["basis"]
            candidates.append(candidate)

    # Sort by |correlation| descending
    candidates.sort(key=lambda c: abs(c.correlation), reverse=True)

    # Assign IDs
    for i, c in enumerate(candidates, 1):
        c.id = f"AUTO-{i:03d}"

    return candidates


def write_queue_json(candidates: list[HypothesisCandidate]) -> None:
    """Write the structured queue to docs/hypotheses/queue.json."""
    HYPOTHESES_DIR.mkdir(parents=True, exist_ok=True)

    approved = sum(1 for c in candidates if c.status == "approved")
    waiting = sum(1 for c in candidates if c.status == "waiting_data")
    rejected = sum(1 for c in candidates if c.status == "rejected")

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "scan_summary": {
            "tables_scanned": len(TABLE_CONFIGS),
            "candidates_found": len(candidates),
            "approved": approved,
            "waiting_data": waiting,
            "rejected": rejected,
        },
        "hypotheses": [asdict(c) for c in candidates],
    }

    out_path = HYPOTHESES_DIR / "queue.json"
    out_path.write_text(json.dumps(payload, indent=2, default=str))
    logger.info("Wrote %s (%d candidates)", out_path, len(candidates))


def write_scan_report(candidates: list[HypothesisCandidate]) -> None:
    """Write a markdown scan report."""
    HYPOTHESES_DIR.mkdir(parents=True, exist_ok=True)

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    out_path = HYPOTHESES_DIR / f"scan_{today}.md"

    approved = [c for c in candidates if c.status == "approved"]
    waiting = [c for c in candidates if c.status == "waiting_data"]
    rejected = [c for c in candidates if c.status == "rejected"]

    lines = [
        f"# Hypothesis Scan Report — {today}",
        "",
        f"**Generated:** {datetime.now(UTC).isoformat()}",
        f"**Tables scanned:** {len(TABLE_CONFIGS)}",
        f"**Candidates found:** {len(candidates)}",
        f"**Approved:** {len(approved)} | **Waiting data:** {len(waiting)} | **Rejected:** {len(rejected)}",
        "",
        "## Approved Candidates",
        "",
    ]

    if approved:
        lines.append("| ID | Signal | Table | Corr | p-value | MI | N | Leakage |")
        lines.append("|----|--------|-------|------|---------|----|---|---------|")
        for c in approved:
            lines.append(
                f"| {c.id} | {c.signal_name} | {c.source_table} | "
                f"{c.correlation:+.4f} | {c.p_value:.2e} | {c.mutual_info:.4f} | "
                f"{c.n_samples} | {c.leakage_risk} |"
            )
    else:
        lines.append("*No approved candidates in this scan.*")

    lines.extend(["", "## Waiting for Data", ""])
    if waiting:
        lines.append("| ID | Signal | Table | Corr | N (need 500) |")
        lines.append("|----|--------|-------|------|-------------|")
        for c in waiting:
            lines.append(
                f"| {c.id} | {c.signal_name} | {c.source_table} | {c.correlation:+.4f} | {c.n_samples} |"
            )
    else:
        lines.append("*None.*")

    lines.extend(["", "## Rejected", ""])
    if rejected:
        lines.append("| ID | Signal | Reason |")
        lines.append("|----|--------|--------|")
        for c in rejected:
            lines.append(f"| {c.id} | {c.signal_name} | {c.rejection_reason} |")
    else:
        lines.append("*None.*")

    out_path.write_text("\n".join(lines) + "\n")
    logger.info("Wrote scan report: %s", out_path)


def print_summary(candidates: list[HypothesisCandidate]) -> None:
    """Print a ranked summary table to stdout."""
    approved = [c for c in candidates if c.status == "approved"]
    waiting = [c for c in candidates if c.status == "waiting_data"]
    rejected = [c for c in candidates if c.status == "rejected"]

    print("\n" + "=" * 80)
    print("HYPOTHESIS SCAN RESULTS")
    print("=" * 80)
    print(f"Total candidates: {len(candidates)}")
    print(f"  Approved: {len(approved)}")
    print(f"  Waiting for data: {len(waiting)}")
    print(f"  Rejected: {len(rejected)}")

    if approved:
        print(
            f"\n{'ID':<10} {'Signal':<35} {'Corr':>8} {'p-val':>10} {'MI':>8} {'N':>6} {'Table':<20}"
        )
        print("-" * 100)
        for c in approved:
            print(
                f"{c.id:<10} {c.signal_name:<35} {c.correlation:>+8.4f} "
                f"{c.p_value:>10.2e} {c.mutual_info:>8.4f} {c.n_samples:>6} {c.source_table:<20}"
            )

    if waiting:
        print(f"\nWaiting for data ({len(waiting)}):")
        for c in waiting:
            print(f"  {c.id} {c.signal_name} (n={c.n_samples}, need {MIN_SAMPLES_APPROVED})")

    print("=" * 80 + "\n")


def run_extended_scan(min_corr: float) -> list[HypothesisCandidate]:
    """Scan derived/computed signals (rolling stats, momentum, interactions)."""
    engine = get_engine()
    outcomes = load_outcomes(engine)

    if outcomes.empty:
        logger.error("No outcomes found — cannot run extended scan")
        return []

    candidates: list[HypothesisCandidate] = []

    # --- A. Rolling taker imbalance (multiple windows) ---
    logger.info("Extended: scanning rolling taker imbalance...")
    try:
        klines = pd.read_sql(
            "SELECT timestamp, taker_buy_volume, taker_sell_volume, volume, close "
            "FROM raw_klines WHERE symbol = 'BTCUSDT' AND interval = '5m' "
            "ORDER BY timestamp",
            engine,
            parse_dates=["timestamp"],
        )
        if not klines.empty and "taker_sell_volume" in klines.columns:
            total = klines["taker_buy_volume"] + klines["taker_sell_volume"]
            raw_imb = (klines["taker_buy_volume"] - klines["taker_sell_volume"]) / total.replace(
                0, np.nan
            )
            for window, name in [
                (3, "taker_imbalance_3c"),
                (5, "taker_imbalance_5c"),
                (10, "taker_imbalance_10c"),
            ]:
                klines[name] = raw_imb.rolling(window, min_periods=window).mean()
                c = scan_signal(
                    outcomes, klines, "timestamp", name, "raw_klines (derived)", min_corr
                )
                if c:
                    c.formula = f"rolling_{window}_mean((taker_buy - taker_sell) / (taker_buy + taker_sell))"
                    c.theoretical_basis = "Rolling taker imbalance smooths aggressive buy/sell pressure over multiple candles"
                    c.leakage_risk = "LOW"
                    candidates.append(c)
    except Exception:
        logger.exception("Failed to scan rolling taker imbalance")

    # --- B. Funding rate momentum ---
    logger.info("Extended: scanning funding rate momentum...")
    try:
        funding = pd.read_sql(
            "SELECT timestamp, funding_rate FROM raw_funding "
            "WHERE symbol = 'BTCUSDT' ORDER BY timestamp",
            engine,
            parse_dates=["timestamp"],
        )
        if not funding.empty:
            # funding_change_1h: delta over 12 candles (if 5m) or nearest 1h
            # Funding is recorded at 8h intervals typically, use shift-based
            funding["funding_change_1h"] = funding["funding_rate"] - funding["funding_rate"].shift(
                1
            )
            funding["funding_change_4h"] = funding["funding_rate"] - funding["funding_rate"].shift(
                4
            )
            # Z-score over rolling 24h window (3 records if 8h funding)
            roll_mean = funding["funding_rate"].rolling(3, min_periods=2).mean()
            roll_std = funding["funding_rate"].rolling(3, min_periods=2).std()
            funding["funding_zscore"] = (funding["funding_rate"] - roll_mean) / roll_std.replace(
                0, np.nan
            )

            for col in ["funding_change_1h", "funding_change_4h", "funding_zscore"]:
                c = scan_signal(
                    outcomes, funding, "timestamp", col, "raw_funding (derived)", min_corr
                )
                if c:
                    c.formula = col
                    c.theoretical_basis = (
                        "Funding rate momentum: change in funding signals shifting leveraged demand"
                    )
                    c.leakage_risk = "MEDIUM"
                    candidates.append(c)
    except Exception:
        logger.exception("Failed to scan funding momentum")

    # --- C. VWAP deviation ---
    logger.info("Extended: scanning VWAP deviation...")
    try:
        if not klines.empty:
            pv = klines["close"] * klines["volume"]
            klines["vwap_12"] = (
                pv.rolling(12, min_periods=6).sum()
                / klines["volume"].rolling(12, min_periods=6).sum()
            )
            klines["vwap_deviation"] = (klines["close"] - klines["vwap_12"]) / klines[
                "vwap_12"
            ].replace(0, np.nan)
            c = scan_signal(
                outcomes, klines, "timestamp", "vwap_deviation", "raw_klines (derived)", min_corr
            )
            if c:
                c.formula = "(close - VWAP_12) / VWAP_12"
                c.theoretical_basis = "VWAP deviation: distance from volume-weighted fair value signals mean reversion or continuation"
                c.leakage_risk = "LOW"
                candidates.append(c)
    except Exception:
        logger.exception("Failed to scan VWAP deviation")

    # --- D. ETH/BTC relative momentum ---
    logger.info("Extended: scanning ETH/BTC relative momentum...")
    try:
        eth_klines = pd.read_sql(
            "SELECT timestamp, close FROM raw_klines "
            "WHERE symbol = 'ETHUSDT' AND interval = '5m' ORDER BY timestamp",
            engine,
            parse_dates=["timestamp"],
        )
        if not eth_klines.empty and not klines.empty:
            eth_klines = eth_klines.rename(columns={"close": "eth_close"})
            merged = pd.merge_asof(
                klines[["timestamp", "close"]].sort_values("timestamp"),
                eth_klines.sort_values("timestamp"),
                on="timestamp",
                tolerance=pd.Timedelta("1min"),
            )
            merged = merged.dropna(subset=["eth_close"])
            if len(merged) > 10:
                btc_ret_1 = np.log(merged["close"] / merged["close"].shift(1))
                eth_ret_1 = np.log(merged["eth_close"] / merged["eth_close"].shift(1))
                merged["eth_btc_spread_5m"] = eth_ret_1 - btc_ret_1
                merged["eth_btc_spread_15m"] = np.log(
                    merged["eth_close"] / merged["eth_close"].shift(3)
                ) - np.log(merged["close"] / merged["close"].shift(3))
                for col in ["eth_btc_spread_5m", "eth_btc_spread_15m"]:
                    c = scan_signal(
                        outcomes, merged, "timestamp", col, "raw_klines (derived)", min_corr
                    )
                    if c:
                        c.formula = f"eth_return - btc_return ({col.split('_')[-1]})"
                        c.theoretical_basis = (
                            "ETH/BTC relative momentum: ETH sometimes leads BTC moves"
                        )
                        c.leakage_risk = "LOW"
                        candidates.append(c)
    except Exception:
        logger.exception("Failed to scan ETH/BTC spread")

    # --- E. Feature interactions ---
    logger.info("Extended: scanning feature interactions...")
    try:
        from src.features.smart_money_5m_loader import (
            build_feature_matrix,
            load_btc_klines_5m,
            load_perp_klines_5m,
            load_resolved_markets_batch,
        )

        bundles = load_resolved_markets_batch()
        if bundles:
            start_dt = bundles[0].end_date - pd.Timedelta(hours=2)
            end_dt = bundles[-1].end_date + pd.Timedelta(hours=1)
            bklines = load_btc_klines_5m(start_dt, end_dt)
            pklines = load_perp_klines_5m(start_dt, end_dt)
            X, y, fnames = build_feature_matrix(bundles, bklines, pklines)

            if len(X) > MIN_SAMPLES:
                interactions = [
                    ("holder_velocity", "btc_return_15m"),
                    ("btc_basis", "btc_return_15m"),
                    ("holder_count", "btc_return_15m"),
                ]
                for f1_short, f2_short in interactions:
                    f1 = f"sm5_{f1_short}"
                    f2 = f"sm5_{f2_short}"
                    if f1 in fnames and f2 in fnames:
                        i1, i2 = fnames.index(f1), fnames.index(f2)
                        interaction = X[:, i1] * X[:, i2]
                        int_name = f"{f1_short}_x_{f2_short}"
                        # Build a DataFrame for scan_signal
                        # Use bundle end_dates as timestamps
                        ts = [
                            b.end_date
                            for b in bundles
                            if b.snapshots
                            and len(b.holders_by_snapshot.get(b.snapshots[0]["id"], [])) >= 2
                        ]
                        if len(ts) == len(interaction):
                            int_df = pd.DataFrame(
                                {
                                    "timestamp": ts,
                                    int_name: interaction,
                                    "outcome": y,
                                }
                            )
                            # Direct correlation test (skip scan_signal merge since data is aligned)
                            valid = ~np.isnan(interaction) & (np.std(interaction) > 1e-12)
                            if valid.sum() >= MIN_SAMPLES:
                                corr, p_val = stats.spearmanr(interaction[valid], y[valid])
                                if abs(corr) >= min_corr and p_val < 0.05:
                                    try:
                                        mi = mutual_info_classif(
                                            interaction[valid].reshape(-1, 1),
                                            y[valid].astype(int),
                                            discrete_features=False,
                                            random_state=42,
                                        )[0]
                                    except Exception:
                                        mi = 0.0
                                    n = int(valid.sum())
                                    status = (
                                        "approved" if n >= MIN_SAMPLES_APPROVED else "waiting_data"
                                    )
                                    candidates.append(
                                        HypothesisCandidate(
                                            signal_name=int_name,
                                            source_table="feature_interaction",
                                            source_column=int_name,
                                            formula=f"{f1} × {f2}",
                                            correlation=round(float(corr), 6),
                                            p_value=round(float(p_val), 8),
                                            mutual_info=round(float(mi), 6),
                                            n_samples=n,
                                            data_available_since=str(ts[0]) if ts else "unknown",
                                            theoretical_basis=f"Interaction between {f1_short} and {f2_short} may capture nonlinear relationship",
                                            leakage_risk="LOW",
                                            status=status,
                                        )
                                    )
    except Exception:
        logger.exception("Failed to scan feature interactions")

    # --- F. OI change rate ---
    logger.info("Extended: scanning OI change rate...")
    try:
        oi = pd.read_sql(
            "SELECT timestamp, open_interest FROM raw_open_interest "
            "WHERE symbol = 'BTCUSDT' ORDER BY timestamp",
            engine,
            parse_dates=["timestamp"],
        )
        if not oi.empty:
            # 1h = 12 candles at 5m, but OI may be at different intervals
            for shift_n, name in [(12, "oi_change_rate_1h"), (48, "oi_change_rate_4h")]:
                prev = oi["open_interest"].shift(shift_n)
                oi[name] = (oi["open_interest"] - prev) / prev.replace(0, np.nan)
                c = scan_signal(
                    outcomes, oi, "timestamp", name, "raw_open_interest (derived)", min_corr
                )
                if c:
                    c.formula = (
                        f"(OI_now - OI_{name.split('_')[-1]}_ago) / OI_{name.split('_')[-1]}_ago"
                    )
                    c.theoretical_basis = (
                        "OI change rate: rapid OI increase may predict trend continuation"
                    )
                    c.leakage_risk = "LOW"
                    candidates.append(c)
    except Exception:
        logger.exception("Failed to scan OI change rate")

    # --- G. Long/short ratio momentum ---
    logger.info("Extended: scanning L/S ratio momentum...")
    try:
        ls = pd.read_sql(
            "SELECT timestamp, ls_ratio, source FROM raw_long_short "
            "WHERE symbol = 'BTCUSDT' ORDER BY timestamp",
            engine,
            parse_dates=["timestamp"],
        )
        if not ls.empty:
            for source_val, group in ls.groupby("source"):
                group = group.sort_values("timestamp").copy()
                group["ls_ratio_change_1h"] = group["ls_ratio"] - group["ls_ratio"].shift(12)
                c = scan_signal(
                    outcomes,
                    group,
                    "timestamp",
                    "ls_ratio_change_1h",
                    "raw_long_short (derived)",
                    min_corr,
                    source_suffix=f"_{source_val}",
                )
                if c:
                    c.formula = f"ls_ratio_now - ls_ratio_1h_ago (source={source_val})"
                    c.theoretical_basis = (
                        "L/S ratio momentum: change in positioning matters more than absolute level"
                    )
                    c.leakage_risk = "LOW"
                    candidates.append(c)
    except Exception:
        logger.exception("Failed to scan L/S ratio momentum")

    # Sort by |correlation| descending
    candidates.sort(key=lambda c: abs(c.correlation), reverse=True)

    # Assign IDs (continue from AUTO-100 series to distinguish from raw scan)
    for i, c in enumerate(candidates, 100):
        c.id = f"AUTO-{i:03d}"

    return candidates


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan data tables for predictive signals")
    parser.add_argument("--tables", default="all", help="Comma-separated table names or 'all'")
    parser.add_argument(
        "--min-corr", type=float, default=0.03, help="Minimum |correlation| threshold"
    )
    parser.add_argument(
        "--extended", action="store_true", help="Also scan derived/computed signals"
    )
    args = parser.parse_args()

    if args.tables == "all":
        tables = list(TABLE_CONFIGS.keys())
    else:
        tables = [t.strip() for t in args.tables.split(",")]

    logger.info("Scanning tables: %s (min_corr=%.3f)", tables, args.min_corr)

    candidates = run_scan(tables, args.min_corr)

    if args.extended:
        logger.info("Running extended scan (derived signals)...")
        extended = run_extended_scan(args.min_corr)
        candidates.extend(extended)
        # Re-sort all candidates together
        candidates.sort(key=lambda c: abs(c.correlation), reverse=True)
        # Re-assign IDs
        for i, c in enumerate(candidates, 1):
            c.id = f"AUTO-{i:03d}"

    print_summary(candidates)
    write_queue_json(candidates)
    write_scan_report(candidates)

    approved = [c for c in candidates if c.status == "approved"]
    if approved:
        logger.info("Found %d approved hypotheses ready for experimentation!", len(approved))
    else:
        logger.info("No approved hypotheses found in this scan.")


if __name__ == "__main__":
    main()
