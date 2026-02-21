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
import { useOpenInterest } from "@/hooks/use-data-derivatives";
import { cn } from "@/lib/utils";

const ranges = ["7d", "30d", "all"];

function formatOI(v: number): string {
  if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(0)}K`;
  return v.toFixed(0);
}

export function OIChart() {
  const [range, setRange] = useState("7d");
  const [unit, setUnit] = useState<"usd" | "btc">("usd");
  const { data, isLoading, error } = useOpenInterest(range);

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-32 bg-muted rounded mb-4" />
        <div className="h-64 bg-muted/30 rounded" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">Failed to load open interest data</p>
      </div>
    );
  }

  const points = data.data;
  if (points.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No open interest data available</p>
      </div>
    );
  }

  const dataKey = unit === "usd" ? "value" : "open_interest";
  const latest = points[points.length - 1];
  const latestVal = unit === "usd" ? latest.value : latest.open_interest;

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-medium text-muted-foreground">Open Interest</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Currently{" "}
            <span className="font-mono font-medium text-chart-2">
              {unit === "usd" ? "$" : ""}
              {formatOI(latestVal)}
              {unit === "btc" ? " BTC" : ""}
            </span>
          </p>
        </div>
        <div className="flex items-center gap-4">
          <div className="flex gap-1 rounded-lg bg-muted p-1">
            {(["usd", "btc"] as const).map((u) => (
              <button
                key={u}
                onClick={() => setUnit(u)}
                className={cn(
                  "px-3 py-1 text-sm rounded-md transition-colors uppercase",
                  unit === u
                    ? "bg-accent text-accent-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {u}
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
      </div>

      <ResponsiveContainer width="100%" height={280}>
        <AreaChart data={points} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id="oiGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--chart-2)" stopOpacity={0.3} />
              <stop offset="100%" stopColor="var(--chart-2)" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis
            dataKey="timestamp"
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            axisLine={false}
            tickLine={false}
            interval="preserveStartEnd"
            tickFormatter={(v: string) =>
              new Date(v).toLocaleDateString([], { month: "short", day: "numeric" })
            }
          />
          <YAxis
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(v: number) => (unit === "usd" ? `$${formatOI(v)}` : formatOI(v))}
            width={70}
          />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof points)[0];
              return (
                <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                  <p className="text-muted-foreground">{new Date(d.timestamp).toLocaleString()}</p>
                  <p className="font-mono">OI: {formatOI(d.open_interest)} BTC</p>
                  <p className="font-mono">Value: ${formatOI(d.value)}</p>
                </div>
              );
            }}
          />
          <Area
            type="monotone"
            dataKey={dataKey}
            stroke="var(--chart-2)"
            strokeWidth={2}
            fill="url(#oiGrad)"
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
