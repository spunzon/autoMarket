"use client";

import { HealthBar } from "@/components/data/HealthBar";
import { DataSourceCard } from "@/components/data/DataSourceCard";
import { useDataHealth } from "@/hooks/use-data-health";
import { CandlestickChart, GitBranch, Brain, Activity, TrendingUp, BarChart2 } from "lucide-react";

function getSourceStatus(
  sources: { source: string; status: string }[] | undefined,
  ...names: string[]
): string {
  if (!sources) return "unknown";
  const relevant = sources.filter((s) => names.includes(s.source));
  if (relevant.length === 0) return "unknown";
  if (relevant.every((s) => s.status === "healthy")) return "healthy";
  if (relevant.some((s) => s.status === "unhealthy" || s.status === "missing")) return "unhealthy";
  return "stale";
}

export default function DataHubPage() {
  const { data } = useDataHealth();
  const sources = data?.sources;

  const cards = [
    {
      title: "Price",
      description: "OHLCV explorer for BTC 5m and 1h candles",
      href: "/data/price",
      status: getSourceStatus(sources, "btc_klines_1h", "btc_klines_5m"),
      icon: CandlestickChart,
      stats: sources
        ? `${sources.find((s) => s.source === "btc_klines_1h")?.total_records?.toLocaleString() ?? "—"} (1h) / ${sources.find((s) => s.source === "btc_klines_5m")?.total_records?.toLocaleString() ?? "—"} (5m)`
        : undefined,
    },
    {
      title: "Derivatives",
      description: "Funding rate and open interest",
      href: "/data/derivatives",
      status: getSourceStatus(sources, "funding", "open_interest"),
      icon: GitBranch,
      stats: sources
        ? `${sources.find((s) => s.source === "funding")?.total_records?.toLocaleString() ?? "—"} funding / ${sources.find((s) => s.source === "open_interest")?.total_records?.toLocaleString() ?? "—"} OI`
        : undefined,
    },
    {
      title: "Macro",
      description: "S&P 500, Gold, US Dollar Index vs BTC",
      href: "/data/macro",
      status: getSourceStatus(sources, "macro_klines"),
      icon: BarChart2,
      stats: sources
        ? `${sources.find((s) => s.source === "macro_klines")?.total_records?.toLocaleString() ?? "—"} records`
        : undefined,
    },
    {
      title: "Sentiment",
      description: "Google Trends and Polymarket contracts",
      href: "/data/sentiment",
      status: getSourceStatus(sources, "google_trends", "polymarket"),
      icon: TrendingUp,
      stats: sources
        ? `${sources.find((s) => s.source === "polymarket")?.total_records?.toLocaleString() ?? "—"} polymarket / ${sources.find((s) => s.source === "google_trends")?.total_records?.toLocaleString() ?? "—"} trends`
        : undefined,
    },
    {
      title: "Features",
      description: "ML feature inspector and correlation analysis",
      href: "/data/features",
      status: data?.feature_count ? "healthy" : "unknown",
      icon: Brain,
      stats: data?.feature_count
        ? `${data.feature_count.toLocaleString()} feature rows`
        : undefined,
    },
    {
      title: "Health",
      description: "System monitoring, gaps, data quality",
      href: "/data/health",
      status: data?.overall_status ?? "unknown",
      icon: Activity,
      stats: data ? `Overall: ${data.overall_status}` : undefined,
    },
  ];

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Data Explorer</h1>
      <HealthBar />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map((card) => (
          <DataSourceCard key={card.href} {...card} />
        ))}
      </div>
    </div>
  );
}
