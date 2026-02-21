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
  Legend,
} from "recharts";
import { useMacroData } from "@/hooks/use-data-macro";
import { cn } from "@/lib/utils";

const ranges = ["7d", "30d", "90d", "all"];

const series = [
  { key: "btc", label: "BTC", color: "var(--chart-1)" },
  { key: "sp500", label: "S&P 500", color: "var(--chart-2)" },
  { key: "gold", label: "Gold", color: "#f59e0b" },
  { key: "dxy", label: "DXY", color: "#a78bfa" },
] as const;

type SeriesKey = (typeof series)[number]["key"];

export function MacroChart() {
  const [range, setRange] = useState("30d");
  const { data, isLoading, error } = useMacroData(range);

  if (isLoading) {
    return (
      <div className="rounded-lg border border-border bg-card p-6 animate-pulse">
        <div className="h-4 w-40 bg-muted rounded mb-4" />
        <div className="h-64 bg-muted/30 rounded" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">Failed to load macro data</p>
      </div>
    );
  }

  const points = data.series;
  if (points.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No macro data available for this range</p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-medium text-muted-foreground">Macro Correlation</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Normalized % returns from start of range — macro markets closed on weekends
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

      <ResponsiveContainer width="100%" height={320}>
        <LineChart data={points} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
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
            tickFormatter={(v: number) => `${v.toFixed(1)}%`}
            width={60}
          />
          <ReferenceLine y={0} stroke="var(--muted-foreground)" strokeDasharray="3 3" />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof points)[0];
              return (
                <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                  <p className="text-muted-foreground mb-1">
                    {new Date(d.timestamp).toLocaleString()}
                  </p>
                  {series.map((s) => {
                    const val = d[s.key as SeriesKey];
                    if (val === null) return null;
                    return (
                      <p key={s.key} className="font-mono" style={{ color: s.color }}>
                        {s.label}: {val >= 0 ? "+" : ""}
                        {val.toFixed(2)}%
                      </p>
                    );
                  })}
                </div>
              );
            }}
          />
          <Legend
            formatter={(value) => series.find((s) => s.key === value)?.label ?? value}
            wrapperStyle={{ fontSize: 11 }}
          />
          {series.map((s) => (
            <Line
              key={s.key}
              type="monotone"
              dataKey={s.key}
              stroke={s.color}
              strokeWidth={2}
              dot={false}
              connectNulls={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
