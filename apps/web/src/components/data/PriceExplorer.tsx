"use client";

import { useState } from "react";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { useDataKlines } from "@/hooks/use-data-klines";
import { cn } from "@/lib/utils";
import { VolumeChart } from "./VolumeChart";
import { PriceStats } from "./PriceStats";

const intervals = ["5m", "1h"];
const ranges = ["24h", "7d", "30d", "90d", "all"];

function PriceTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{
    payload: {
      timestamp: string;
      open: number;
      high: number;
      low: number;
      close: number;
    };
  }>;
}) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  const fmt = (v: number) => "$" + v.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return (
    <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
      <p className="text-muted-foreground mb-1">{new Date(d.timestamp).toLocaleString()}</p>
      <div className="grid grid-cols-2 gap-x-3 gap-y-0.5">
        <span className="text-muted-foreground">O:</span>
        <span className="font-mono">{fmt(d.open)}</span>
        <span className="text-muted-foreground">H:</span>
        <span className="font-mono">{fmt(d.high)}</span>
        <span className="text-muted-foreground">L:</span>
        <span className="font-mono">{fmt(d.low)}</span>
        <span className="text-muted-foreground">C:</span>
        <span className="font-mono font-medium">{fmt(d.close)}</span>
      </div>
    </div>
  );
}

export function PriceExplorer() {
  const [interval, setInterval] = useState("1h");
  const [range, setRange] = useState("7d");
  const { data, isLoading, error } = useDataKlines(interval, range);

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="flex gap-4">
          <div className="flex gap-1 rounded-lg bg-muted p-1">
            {intervals.map((i) => (
              <div key={i} className="px-3 py-1 text-sm rounded-md bg-muted animate-pulse w-10" />
            ))}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
          <div className="h-4 w-40 bg-muted rounded mb-4" />
          <div className="h-64 bg-muted/30 rounded" />
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">Failed to load price data</p>
      </div>
    );
  }

  const candles = data.candles;
  if (candles.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No candle data available for this range</p>
      </div>
    );
  }

  const firstClose = candles[0].close;
  const lastClose = candles[candles.length - 1].close;
  const isUp = lastClose >= firstClose;
  const strokeColor = isUp ? "var(--chart-1)" : "var(--destructive)";
  const prices = candles.map((c) => c.close);
  const minPrice = Math.min(...prices);
  const maxPrice = Math.max(...prices);
  const padding = (maxPrice - minPrice) * 0.1 || 1;

  return (
    <div className="space-y-4">
      {/* Selectors */}
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {intervals.map((i) => (
            <button
              key={i}
              onClick={() => setInterval(i)}
              className={cn(
                "px-3 py-1 text-sm rounded-md transition-colors",
                interval === i
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {i}
            </button>
          ))}
        </div>
        <div className="flex gap-1 rounded-lg bg-muted p-1">
          {ranges.map((r) => (
            <button
              key={r}
              onClick={() => setRange(r)}
              className={cn(
                "px-3 py-1 text-sm rounded-md transition-colors",
                range === r
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
        <div className="lg:col-span-3 space-y-4">
          {/* Price chart */}
          <div className="rounded-lg border border-border bg-card p-6">
            <h2 className="mb-4 text-sm font-medium text-muted-foreground">
              BTC Price — {interval} ({candles.length.toLocaleString()} candles)
            </h2>
            <ResponsiveContainer width="100%" height={300}>
              <AreaChart data={candles} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="explorerPriceGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={strokeColor} stopOpacity={0.2} />
                    <stop offset="100%" stopColor={strokeColor} stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                <XAxis
                  dataKey="timestamp"
                  tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
                  axisLine={false}
                  tickLine={false}
                  interval="preserveStartEnd"
                  tickFormatter={(v: string) => {
                    const d = new Date(v);
                    return interval === "5m"
                      ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
                      : d.toLocaleDateString([], { month: "short", day: "numeric" });
                  }}
                />
                <YAxis
                  domain={[minPrice - padding, maxPrice + padding]}
                  tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v: number) => `$${(v / 1000).toFixed(1)}k`}
                  width={60}
                />
                <Tooltip content={<PriceTooltip />} />
                <Area
                  type="monotone"
                  dataKey="close"
                  stroke={strokeColor}
                  strokeWidth={2}
                  fill="url(#explorerPriceGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          <VolumeChart candles={candles} />
        </div>

        <PriceStats candles={candles} stats={data.stats} interval={interval} />
      </div>
    </div>
  );
}
