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
import { useGoogleTrends } from "@/hooks/use-data-sentiment";
import { cn } from "@/lib/utils";

const ranges = ["30d", "90d", "all"];

export function TrendsChart() {
  const [range, setRange] = useState("90d");
  const { data, isLoading, error } = useGoogleTrends(range);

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
        <p className="text-sm text-muted-foreground">Failed to load Google Trends data</p>
      </div>
    );
  }

  const points = data.data;
  if (points.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No trends data available</p>
      </div>
    );
  }

  const latest = points[points.length - 1];

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-medium text-muted-foreground">
            Google Trends — &quot;Bitcoin&quot;
          </h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Current interest:{" "}
            <span className="font-mono font-medium text-foreground">{latest.interest}/100</span>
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

      <ResponsiveContainer width="100%" height={250}>
        <AreaChart data={points} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id="trendsGrad" x1="0" y1="0" x2="0" y2="1">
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
            domain={[0, 100]}
            tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
            axisLine={false}
            tickLine={false}
            width={35}
          />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof points)[0];
              return (
                <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                  <p className="text-muted-foreground">
                    {new Date(d.timestamp).toLocaleDateString()}
                  </p>
                  <p className="font-mono font-medium">Interest: {d.interest}/100</p>
                </div>
              );
            }}
          />
          <Area
            type="monotone"
            dataKey="interest"
            stroke="var(--chart-2)"
            strokeWidth={2}
            fill="url(#trendsGrad)"
          />
        </AreaChart>
      </ResponsiveContainer>

      <p className="mt-3 text-xs text-muted-foreground">
        Relative search interest on Google. 100 = peak in the selected period.
      </p>
    </div>
  );
}
