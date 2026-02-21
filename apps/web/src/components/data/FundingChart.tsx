"use client";

import { useState } from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  ReferenceLine,
} from "recharts";
import { useFundingRates } from "@/hooks/use-data-derivatives";
import { cn } from "@/lib/utils";

const ranges = ["7d", "30d", "all"];

export function FundingChart() {
  const [range, setRange] = useState("30d");
  const { data, isLoading, error } = useFundingRates(range);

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
        <p className="text-sm text-muted-foreground">Failed to load funding rates</p>
      </div>
    );
  }

  const rates = data.rates;
  if (rates.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No funding rate data available</p>
      </div>
    );
  }

  const latest = rates[rates.length - 1];
  const latestPct = (latest.funding_rate * 100).toFixed(4);
  const isPositive = latest.funding_rate >= 0;

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-medium text-muted-foreground">Funding Rate</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Currently{" "}
            <span
              className={cn(
                "font-mono font-medium",
                isPositive ? "text-primary" : "text-destructive"
              )}
            >
              {latestPct}%
            </span>
            {" — "}
            {isPositive
              ? "longs paying shorts (bullish positioning)"
              : "shorts paying longs (bearish positioning)"}
          </p>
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

      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={rates} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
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
            tickFormatter={(v: number) => `${(v * 100).toFixed(3)}%`}
            width={70}
          />
          <ReferenceLine y={0} stroke="var(--muted-foreground)" strokeDasharray="3 3" />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof rates)[0];
              return (
                <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                  <p className="text-muted-foreground">{new Date(d.timestamp).toLocaleString()}</p>
                  <p className="font-mono font-medium">
                    Rate: {(d.funding_rate * 100).toFixed(4)}%
                  </p>
                  <p className="font-mono text-muted-foreground">
                    Mark: ${d.mark_price.toLocaleString(undefined, { maximumFractionDigits: 2 })}
                  </p>
                </div>
              );
            }}
          />
          <Line
            type="monotone"
            dataKey="funding_rate"
            stroke={isPositive ? "var(--chart-1)" : "var(--destructive)"}
            strokeWidth={2}
            dot={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
