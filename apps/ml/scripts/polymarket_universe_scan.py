"""
Polymarket Universe Scan — comprehensive market analysis.

Scans ALL active Polymarket series/markets to find opportunities for:
  A) Directional prediction (hold to expiration)
  B) Intraday price trading
  C) Market making
  D) Arbitrage

Usage:
    python scripts/polymarket_universe_scan.py
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import statistics
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

GAMMA_BASE = "https://gamma-api.polymarket.com"
CLOB_BASE = "https://clob.polymarket.com"

REPORT_DIR = Path(__file__).resolve().parents[1] / "docs" / "analysis"
RAW_DATA_PATH = REPORT_DIR / "raw_scan_data.json"
REPORT_PATH = REPORT_DIR / "polymarket_universe_scan_2026-03-15.md"

# Rate-limit helper
RATE_DELAY = 0.15  # seconds between requests


async def gamma_get(
    client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None
) -> Any:
    """GET from Gamma API with rate limiting."""
    await asyncio.sleep(RATE_DELAY)
    resp = await client.get(f"{GAMMA_BASE}{path}", params=params or {})
    resp.raise_for_status()
    return resp.json()


async def clob_get(
    client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None
) -> Any:
    """GET from CLOB API with rate limiting."""
    await asyncio.sleep(RATE_DELAY)
    resp = await client.get(f"{CLOB_BASE}{path}", params=params or {})
    resp.raise_for_status()
    return resp.json()


# ── Part 1: Fetch all active series ──────────────────────────────────────


async def fetch_all_series(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Fetch all active series, paginating."""
    all_series: list[dict[str, Any]] = []
    offset = 0
    while True:
        logger.info("Fetching series offset=%d", offset)
        batch = await gamma_get(
            client, "/series", {"limit": 200, "active": "true", "offset": offset}
        )
        if not batch:
            break
        all_series.extend(batch)
        if len(batch) < 200:
            break
        offset += 200
    logger.info("Total series fetched: %d", len(all_series))
    return all_series


def _series_volume(s: dict[str, Any]) -> float:
    """Extract numeric volume from a series entry."""
    v = s.get("volume") or s.get("totalVolume") or 0
    try:
        return float(v)
    except (ValueError, TypeError):
        return 0.0


async def fetch_markets_for_series(
    client: httpx.AsyncClient, series_id: str
) -> list[dict[str, Any]]:
    """Fetch active, open markets for a series."""
    try:
        events = await gamma_get(
            client,
            "/events",
            {
                "series_id": series_id,
                "active": "true",
                "closed": "false",
                "limit": "50",
            },
        )
    except httpx.HTTPStatusError as e:
        logger.warning("Failed to fetch events for series %s: %s", series_id, e)
        return []

    markets: list[dict[str, Any]] = []
    for event in events:
        for m in event.get("markets", []):
            m["_series_id"] = series_id
            m["_event_title"] = event.get("title", "")
            markets.append(m)
    return markets


# ── Part 2: Categorize markets ───────────────────────────────────────────


def _parse_json_field(v: Any) -> list[Any]:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except (json.JSONDecodeError, TypeError):
            return []
    return v if isinstance(v, list) else []


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v) if v else default
    except (ValueError, TypeError):
        return default


def _market_info(m: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized info from a Gamma market object."""
    outcomes = _parse_json_field(m.get("outcomes", "[]"))
    prices = _parse_json_field(m.get("outcomePrices", "[]"))
    best_bid = _safe_float(m.get("bestBid"))
    best_ask = _safe_float(m.get("bestAsk"))
    spread = round(best_ask - best_bid, 4) if (best_bid > 0 and best_ask > 0) else 0.0
    volume = _safe_float(m.get("volume"))
    volume_24h = _safe_float(m.get("volume24hr"))
    liquidity = _safe_float(m.get("liquidity"))

    end_date_str = m.get("endDate") or m.get("end_date_iso") or ""
    end_date = None
    if end_date_str:
        with contextlib.suppress(ValueError, TypeError):
            end_date = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))

    return {
        "condition_id": m.get("conditionId", ""),
        "question": m.get("question", m.get("_event_title", "")),
        "series_id": m.get("_series_id", ""),
        "outcomes": outcomes,
        "outcome_prices": [_safe_float(p) for p in prices],
        "num_outcomes": len(outcomes),
        "is_binary": len(outcomes) == 2,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread": spread,
        "spread_pct": round(spread / best_ask * 100, 2) if best_ask > 0 else 0.0,
        "volume": volume,
        "volume_24h": volume_24h,
        "liquidity": liquidity,
        "end_date": end_date.isoformat() if end_date else "",
        "end_date_dt": end_date,
        "min_tick_size": _safe_float(m.get("minTickSize"), 0.01),
        "clob_token_ids": _parse_json_field(m.get("clobTokenIds", "[]")),
    }


def categorize_market(info: dict[str, Any], series_title: str) -> list[str]:
    """Return list of categories (A1-A5, B, C, D) this market fits."""
    cats: list[str] = []
    title_lower = (info["question"] + " " + series_title).lower()
    now = datetime.now(UTC)

    # Category A: Prediction model (hold to expiration)
    if info["is_binary"] and info["volume"] > 10_000:
        if any(k in title_lower for k in ["btc", "bitcoin", "eth", "ethereum", "crypto", "sol "]):
            cats.append("A1")
        elif any(
            k in title_lower
            for k in ["cpi", "nfp", "fed", "fomc", "rate", "unemployment", "gdp", "inflation"]
        ):
            cats.append("A2")
        elif any(k in title_lower for k in ["weather", "earthquake", "temperature", "hurricane"]):
            cats.append("A3")
        elif any(
            k in title_lower
            for k in ["earnings", "eps", "revenue", "nvda", "msft", "aapl", "tsla", "stock"]
        ):
            cats.append("A4")
        elif any(
            k in title_lower for k in ["game", "nba", "nfl", "mlb", "nhl", "score", "win", "match"]
        ):
            cats.append("A5")

    # Category B: Intraday price trading
    end_dt = info["end_date_dt"]
    if (
        end_dt
        and (end_dt - now) > timedelta(hours=24)
        and info["volume_24h"] > 1_000
        and info["spread_pct"] < 5.0
    ):
        cats.append("B")

    # Category C: Market making
    if info["volume_24h"] > 50_000 and info["spread_pct"] < 2.0:
        cats.append("C")

    # Category D: Arbitrage — checked at series level, not individual market
    # We'll do a separate pass

    return cats


# ── Part 3: CLOB trade history ───────────────────────────────────────────


async def fetch_clob_trades(
    client: httpx.AsyncClient, token_id: str, limit: int = 500
) -> list[dict[str, Any]]:
    """Fetch recent trades for a CLOB token."""
    try:
        data = await clob_get(client, "/trades", {"market": token_id, "limit": limit})
        if isinstance(data, list):
            return data
        return data.get("trades", data.get("data", []))
    except Exception as e:
        logger.warning("Failed to fetch trades for %s: %s", token_id, e)
        return []


async def fetch_price_history(client: httpx.AsyncClient, token_id: str) -> list[dict[str, Any]]:
    """Fetch price history from CLOB prices-history endpoint."""
    try:
        data = await clob_get(
            client,
            "/prices-history",
            {"market": token_id, "interval": "1h", "fidelity": 60},
        )
        return data.get("history", []) if isinstance(data, dict) else []
    except Exception as e:
        logger.warning("Failed to fetch price history for %s: %s", token_id, e)
        return []


def analyze_trades(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute trade-level statistics."""
    if not trades:
        return {"trade_count": 0}
    prices = []
    for t in trades:
        p = _safe_float(t.get("price"))
        if p > 0:
            prices.append(p)
    if not prices:
        return {"trade_count": len(trades)}

    return {
        "trade_count": len(trades),
        "price_min": min(prices),
        "price_max": max(prices),
        "price_mean": round(statistics.mean(prices), 4),
        "price_stdev": round(statistics.stdev(prices), 4) if len(prices) > 1 else 0.0,
        "price_range_pct": round((max(prices) - min(prices)) / statistics.mean(prices) * 100, 2),
    }


# ── Part 4: Opportunity scoring ──────────────────────────────────────────


def _subcategory_label(cat: str) -> str:
    labels = {
        "A1": "Crypto price",
        "A2": "Economic data",
        "A3": "Weather/physical",
        "A4": "Earnings/financial",
        "A5": "Sports",
        "B": "Intraday trading",
        "C": "Market making",
        "D": "Arbitrage",
    }
    return labels.get(cat, cat)


def score_series(
    series: dict[str, Any],
    markets: list[dict[str, Any]],
    all_cats: dict[str, list[str]],
) -> dict[str, Any]:
    """Score a series 0-10 across 5 dimensions."""
    series_title = series.get("title", "").lower()
    total_volume = sum(m["volume"] for m in markets)
    avg_liquidity = statistics.mean([m["liquidity"] for m in markets]) if markets else 0
    market_count = len(markets)
    cats_flat = [c for cid in [all_cats.get(m["condition_id"], []) for m in markets] for c in cid]

    # Edge potential (0-10): crypto/econ data are most quantifiable
    edge = 2  # baseline
    if any(c.startswith("A1") for c in cats_flat):
        edge = 8  # crypto = very quantifiable
    elif any(c.startswith("A2") for c in cats_flat):
        edge = 7
    elif any(c.startswith("A4") for c in cats_flat):
        edge = 6
    elif any(c.startswith("A5") for c in cats_flat):
        edge = 5
    elif any(c.startswith("A3") for c in cats_flat):
        edge = 4

    # Frequency (0-10): based on how many markets per week
    freq = min(10, market_count)

    # Liquidity (0-10): log scale
    liq = min(10, int(avg_liquidity / 10_000)) if avg_liquidity > 0 else 0

    # Data availability (0-10)
    data_avail = 3
    if any(c.startswith("A1") for c in cats_flat):
        data_avail = 10  # Binance etc
    elif any(c.startswith("A2") for c in cats_flat):
        data_avail = 8  # FRED, BLS
    elif any(c.startswith("A4") for c in cats_flat):
        data_avail = 7
    elif any(c.startswith("A5") for c in cats_flat):
        data_avail = 8

    # Competition (0=high competition, 10=low competition) — inverse of volume
    comp = max(0, 10 - int(total_volume / 500_000)) if total_volume > 0 else 8

    total = round((edge + freq + liq + data_avail + comp) / 5, 1)

    return {
        "series_id": series.get("id"),
        "title": series.get("title", "Unknown"),
        "market_count": market_count,
        "total_volume": total_volume,
        "avg_liquidity": round(avg_liquidity, 0),
        "categories": list(set(cats_flat)),
        "scores": {
            "edge": edge,
            "frequency": freq,
            "liquidity": liq,
            "data_availability": data_avail,
            "competition": comp,
            "total": total,
        },
    }


# ── Part 5: Arbitrage detection ──────────────────────────────────────────


def detect_arbitrage(
    all_markets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Find potential arbitrage: related binary markets whose Yes prices sum != 1.0."""
    arbs: list[dict[str, Any]] = []

    # Group markets by series
    by_series: dict[str, list[dict[str, Any]]] = {}
    for m in all_markets:
        sid = m.get("series_id", "")
        if sid:
            by_series.setdefault(sid, []).append(m)

    for sid, ms in by_series.items():
        if len(ms) < 2:
            continue
        # Look for complementary markets (price of Yes outcomes should sum to ~1)
        binary_markets = [m for m in ms if m["is_binary"] and m["outcome_prices"]]
        for i, m1 in enumerate(binary_markets):
            for m2 in binary_markets[i + 1 :]:
                p1_yes = m1["outcome_prices"][0] if m1["outcome_prices"] else 0
                p2_yes = m2["outcome_prices"][0] if m2["outcome_prices"] else 0
                total = p1_yes + p2_yes
                # If two related markets' Yes prices sum significantly != 1.0
                if 0.1 < p1_yes < 0.9 and 0.1 < p2_yes < 0.9:
                    deviation = abs(total - 1.0)
                    if deviation > 0.03:  # >3% deviation
                        arbs.append(
                            {
                                "market_1": m1["question"][:80],
                                "market_2": m2["question"][:80],
                                "price_1": p1_yes,
                                "price_2": p2_yes,
                                "sum": round(total, 4),
                                "deviation_pct": round(deviation * 100, 2),
                                "series_id": sid,
                            }
                        )
    # Sort by deviation desc
    arbs.sort(key=lambda x: x["deviation_pct"], reverse=True)
    return arbs[:20]


# ── Report generation ────────────────────────────────────────────────────


def generate_report(
    series_scores: list[dict[str, Any]],
    cat_b_markets: list[dict[str, Any]],
    arbs: list[dict[str, Any]],
    trade_analyses: dict[str, dict[str, Any]],
    total_series: int,
    total_markets: int,
) -> str:
    """Generate markdown report."""
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# Polymarket Universe Scan — {now}",
        "",
        "## Overview",
        "",
        f"- **Total active series scanned:** {total_series}",
        f"- **Total active markets analyzed:** {total_markets}",
        f"- **Series with markets fetched (top 50 by volume):** {len(series_scores)}",
        "",
        "## Top 10 Series by Opportunity Score",
        "",
        "| Rank | Series | Score | Edge | Freq | Liq | Data | Comp | Markets | Volume | Categories |",
        "|------|--------|-------|------|------|-----|------|------|---------|--------|------------|",
    ]

    top10 = sorted(series_scores, key=lambda s: s["scores"]["total"], reverse=True)[:10]
    for i, s in enumerate(top10, 1):
        sc = s["scores"]
        cats = ", ".join(sorted(set(s["categories"])))
        lines.append(
            f"| {i} | {s['title'][:50]} | **{sc['total']}** | {sc['edge']} | "
            f"{sc['frequency']} | {sc['liquidity']} | {sc['data_availability']} | "
            f"{sc['competition']} | {s['market_count']} | ${s['total_volume']:,.0f} | {cats} |"
        )

    lines.extend(["", "### Scoring Dimensions (0-10 each)", ""])
    lines.append(
        "- **Edge**: How predictable with quantitative data (crypto=8, econ=7, earnings=6)"
    )
    lines.append("- **Frequency**: Markets per week (more = better)")
    lines.append("- **Liquidity**: Average market liquidity (log scale)")
    lines.append("- **Data availability**: Can we get the required prediction data?")
    lines.append("- **Competition**: Inverse of total volume (lower volume = less competition)")

    # Top 5 intraday tradeable
    lines.extend(["", "## Top 5 Markets for Intraday Trading (Category B)", ""])
    lines.append("| Market | Vol 24h | Spread % | Liquidity | End Date |")
    lines.append("|--------|---------|----------|-----------|----------|")
    cat_b_sorted = sorted(cat_b_markets, key=lambda m: m["volume_24h"], reverse=True)[:5]
    for m in cat_b_sorted:
        lines.append(
            f"| {m['question'][:60]} | ${m['volume_24h']:,.0f} | {m['spread_pct']:.2f}% | "
            f"${m['liquidity']:,.0f} | {m['end_date'][:10] if m['end_date'] else 'N/A'} |"
        )

    if not cat_b_sorted:
        lines.append("| _No markets met Category B criteria_ | | | | |")

    # CLOB trade analysis
    if trade_analyses:
        lines.extend(["", "## CLOB Trade Analysis (Top Candidates)", ""])
        lines.append("| Market | Trades | Price Range % | Mean | StDev |")
        lines.append("|--------|--------|--------------|------|-------|")
        for cid, analysis in trade_analyses.items():
            if analysis.get("trade_count", 0) > 0:
                lines.append(
                    f"| {cid[:30]}... | {analysis['trade_count']} | "
                    f"{analysis.get('price_range_pct', 0):.1f}% | "
                    f"{analysis.get('price_mean', 0):.4f} | {analysis.get('price_stdev', 0):.4f} |"
                )

    # Arbitrage
    lines.extend(["", "## Arbitrage Opportunities", ""])
    if arbs:
        lines.append("| Market 1 | Market 2 | P1 | P2 | Sum | Dev % |")
        lines.append("|----------|----------|----|----|-----|-------|")
        for a in arbs[:10]:
            lines.append(
                f"| {a['market_1'][:40]} | {a['market_2'][:40]} | "
                f"{a['price_1']:.3f} | {a['price_2']:.3f} | {a['sum']:.3f} | {a['deviation_pct']:.1f}% |"
            )
    else:
        lines.append("No significant arbitrage opportunities detected (>3% deviation threshold).")

    # Recommendations
    lines.extend(
        [
            "",
            "## Recommended Next Experiments (Priority Order)",
            "",
            "1. **Expand BTC hourly model** (A1, series 10114) — Already have pipeline, 4,252 samples."
            " Run EXP-021-025 to improve AUC with more data + new features.",
            "2. **ETH hourly markets** (A1) — Same structure as BTC hourly."
            " Can reuse pipeline with minimal changes.",
            "3. **Crypto daily/weekly markets** (A1) — Longer horizons may be more predictable."
            " Higher volume per market, fewer markets.",
            "4. **Economic data markets** (A2) — CPI/NFP/Fed rate very quantifiable."
            " Needs new data sources (FRED API) but high edge potential.",
            "5. **Intraday mean-reversion** (B) — For high-volume markets,"
            " build price monitoring + reversion signals. Requires real-time infra.",
            "6. **Market making** (C) — Only viable for highest-liquidity markets."
            " Needs careful inventory management.",
            "",
            "## Strategy Assessment",
            "",
            "### Most Promising: Crypto Price Prediction (A1)",
            "- We already have a working pipeline for BTC hourly",
            "- Rich quantitative data (Binance klines, funding, L/S, OI, liquidations)",
            "- High frequency (24 markets/day for hourly, 7/week for daily)",
            "- Main challenge: competition from sophisticated quant traders",
            "",
            "### High Potential: Economic Data (A2)",
            "- CPI, NFP, Fed rate decisions are highly predictable from leading indicators",
            "- Lower frequency but potentially higher edge per trade",
            "- Less competition from automated traders",
            "- Needs: FRED API integration, economic feature engineering",
            "",
            "### Risky but Interesting: Intraday Trading (B)",
            "- Does NOT require predicting the final outcome",
            "- Exploits short-term price dislocations",
            "- Needs: real-time price feed, fast execution, order management",
            "- Higher infrastructure complexity",
        ]
    )

    return "\n".join(lines)


# ── Main ─────────────────────────────────────────────────────────────────


async def main() -> None:
    logger.info("=== Polymarket Universe Scan ===")
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(timeout=30.0) as client:
        # ── Part 1: Fetch all series ──
        all_series = await fetch_all_series(client)

        # Sort by volume desc, take top 50
        all_series.sort(key=_series_volume, reverse=True)
        top_series = all_series[:50]

        logger.info(
            "Top 50 series by volume (first 5): %s",
            [s.get("title", "?")[:40] for s in top_series[:5]],
        )

        # Fetch markets for each top series
        series_markets: dict[str, list[dict[str, Any]]] = {}
        all_market_infos: list[dict[str, Any]] = []
        all_cats: dict[str, list[str]] = {}

        for s in top_series:
            sid = str(s.get("id", ""))
            if not sid:
                continue
            raw_markets = await fetch_markets_for_series(client, sid)
            infos = [_market_info(m) for m in raw_markets]
            series_markets[sid] = infos
            all_market_infos.extend(infos)

            for info in infos:
                cats = categorize_market(info, s.get("title", ""))
                if cats:
                    all_cats[info["condition_id"]] = cats

            logger.info("Series %s (%s): %d markets", sid, s.get("title", "?")[:30], len(infos))

        total_markets = len(all_market_infos)
        logger.info("Total markets fetched: %d", total_markets)

        # ── Part 2: Categorize ──
        cat_b_markets = [m for m in all_market_infos if "B" in all_cats.get(m["condition_id"], [])]
        cat_c_markets = [m for m in all_market_infos if "C" in all_cats.get(m["condition_id"], [])]

        logger.info("Category B (intraday): %d markets", len(cat_b_markets))
        logger.info("Category C (market making): %d markets", len(cat_c_markets))

        # ── Part 3: CLOB trade history for top B+C candidates ──
        trade_analyses: dict[str, dict[str, Any]] = {}
        top_clob_candidates = sorted(
            cat_b_markets + cat_c_markets, key=lambda m: m["volume_24h"], reverse=True
        )[:10]

        for m in top_clob_candidates:
            token_ids = m.get("clob_token_ids", [])
            if token_ids:
                token_id = token_ids[0]
                trades = await fetch_clob_trades(client, token_id)
                analysis = analyze_trades(trades)
                trade_analyses[m["condition_id"]] = analysis
                logger.info(
                    "CLOB trades for %s: %d trades, range=%.1f%%",
                    m["question"][:30],
                    analysis.get("trade_count", 0),
                    analysis.get("price_range_pct", 0),
                )

        # Also try price history endpoint for a sample
        if top_clob_candidates and top_clob_candidates[0].get("clob_token_ids"):
            sample_token = top_clob_candidates[0]["clob_token_ids"][0]
            ph = await fetch_price_history(client, sample_token)
            logger.info("Price history endpoint returned %d data points", len(ph))

    # ── Part 4: Score series ──
    series_scores: list[dict[str, Any]] = []
    for s in top_series:
        sid = str(s.get("id", ""))
        markets = series_markets.get(sid, [])
        if markets:
            score = score_series(s, markets, all_cats)
            series_scores.append(score)

    series_scores.sort(key=lambda x: x["scores"]["total"], reverse=True)

    # ── Arbitrage detection ──
    arbs = detect_arbitrage(all_market_infos)
    logger.info("Arbitrage opportunities found: %d", len(arbs))

    # ── Part 5: Generate report ──
    report = generate_report(
        series_scores,
        cat_b_markets,
        arbs,
        trade_analyses,
        len(all_series),
        total_markets,
    )
    REPORT_PATH.write_text(report, encoding="utf-8")
    logger.info("Report written to %s", REPORT_PATH)

    # Save raw data
    raw_data = {
        "scan_date": datetime.now(UTC).isoformat(),
        "total_series": len(all_series),
        "total_markets": total_markets,
        "series_scores": series_scores,
        "category_b_markets": [
            {k: v for k, v in m.items() if k != "end_date_dt"} for m in cat_b_markets
        ],
        "arbitrage": arbs,
        "trade_analyses": trade_analyses,
        "all_series_summary": [
            {
                "id": s.get("id"),
                "title": s.get("title"),
                "volume": _series_volume(s),
            }
            for s in all_series[:100]
        ],
    }
    RAW_DATA_PATH.write_text(json.dumps(raw_data, indent=2, default=str), encoding="utf-8")
    logger.info("Raw data saved to %s", RAW_DATA_PATH)

    # ── Print summary table ──
    print("\n" + "=" * 80)
    print("POLYMARKET UNIVERSE SCAN — SUMMARY")
    print("=" * 80)
    print(f"\nTotal series: {len(all_series)} | Total markets: {total_markets}")
    print(f"Category B (intraday): {len(cat_b_markets)} | Category C (MM): {len(cat_c_markets)}")
    print(f"Arbitrage opportunities: {len(arbs)}")
    print()

    print("TOP 10 SERIES BY OPPORTUNITY SCORE:")
    print("-" * 80)
    print(f"{'#':<3} {'Series':<40} {'Score':<7} {'Mkts':<6} {'Volume':<15} {'Categories'}")
    print("-" * 80)
    for i, s in enumerate(series_scores[:10], 1):
        cats = ", ".join(sorted(set(s["categories"]))) or "—"
        print(
            f"{i:<3} {s['title'][:39]:<40} {s['scores']['total']:<7} "
            f"{s['market_count']:<6} ${s['total_volume']:>12,.0f}  {cats}"
        )

    if cat_b_markets:
        print("\nTOP INTRADAY TRADEABLE:")
        for m in sorted(cat_b_markets, key=lambda x: x["volume_24h"], reverse=True)[:5]:
            print(
                f"  • {m['question'][:55]} — vol24h=${m['volume_24h']:,.0f} spread={m['spread_pct']:.1f}%"
            )

    if arbs:
        print("\nARBITRAGE OPPORTUNITIES:")
        for a in arbs[:5]:
            print(
                f"  • {a['market_1'][:40]} vs {a['market_2'][:40]} — dev={a['deviation_pct']:.1f}%"
            )

    print("\n" + "=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
