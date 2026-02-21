"use client";

import { useState } from "react";
import {
  ComposedChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts";
import { useLiquidations } from "@/hooks/use-data-derivatives";
import { cn } from "@/lib/utils";

const ranges = ["7d", "30d", "all"];

function formatNotional(v: number): string {
  if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
  return `$${v.toFixed(0)}`;
}

export function LiquidationsChart() {
  const [range, setRange] = useState("30d");
  const { data, isLoading, error } = useLiquidations(range);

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
        <p className="text-sm text-muted-foreground">Failed to load liquidations data</p>
      </div>
    );
  }

  const liquidations = data.liquidations;
  if (liquidations.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-card p-6">
        <p className="text-sm text-muted-foreground">No liquidations data available</p>
      </div>
    );
  }

  const totalBuy = liquidations.reduce((s, r) => s + r.buy_notional, 0);
  const totalSell = liquidations.reduce((s, r) => s + r.sell_notional, 0);
  const total = totalBuy + totalSell;
  const buyPct = total > 0 ? ((totalBuy / total) * 100).toFixed(1) : "—";
  const sellPct = total > 0 ? ((totalSell / total) * 100).toFixed(1) : "—";

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-medium text-muted-foreground">Liquidations</h3>
          <p className="mt-1 text-xs text-muted-foreground">
            Total{" "}
            <span className="font-mono font-medium">{formatNotional(total)}</span>
            {" — "}
            <span className="text-chart-1">Shorts liq {buyPct}%</span>
            {" / "}
            <span className="text-destructive">Longs liq {sellPct}%</span>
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
        <ComposedChart data={liquidations} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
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
            tickFormatter={(v: number) => formatNotional(v)}
            width={70}
          />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as (typeof liquidations)[0];
              const rowTotal = d.buy_notional + d.sell_notional;
              return (
                <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-lg">
                  <p className="text-muted-foreground mb-1">
                    {new Date(d.timestamp).toLocaleString()}
                  </p>
                  <p className="font-mono text-chart-1">
                    Shorts liq: {formatNotional(d.buy_notional)}
                  </p>
                  <p className="font-mono text-destructive">
                    Longs liq: {formatNotional(d.sell_notional)}
                  </p>
                  <p className="font-mono text-muted-foreground">
                    Total: {formatNotional(rowTotal)} ({d.count} events)
                  </p>
                </div>
              );
            }}
          />
          <Legend
            formatter={(value) =>
              value === "buy_notional" ? "Shorts liquidated" : "Longs liquidated"
            }
            wrapperStyle={{ fontSize: 11 }}
          />
          <Bar
            dataKey="buy_notional"
            stackId="liq"
            fill="var(--chart-1)"
            name="buy_notional"
            radius={[0, 0, 0, 0]}
          />
          <Bar
            dataKey="sell_notional"
            stackId="liq"
            fill="var(--destructive)"
            name="sell_notional"
            radius={[2, 2, 0, 0]}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
