"use client";

import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, CartesianGrid, Cell } from "recharts";

interface Candle {
  timestamp: string;
  open: number;
  close: number;
  volume: number;
}

export function VolumeChart({ candles }: { candles: Candle[] }) {
  if (candles.length === 0) return null;

  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <h2 className="mb-4 text-sm font-medium text-muted-foreground">Volume</h2>
      <ResponsiveContainer width="100%" height={120}>
        <BarChart data={candles} margin={{ top: 0, right: 4, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis dataKey="timestamp" hide />
          <YAxis
            tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(v: number) => {
              if (v >= 1e9) return `${(v / 1e9).toFixed(1)}B`;
              if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
              if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
              return v.toString();
            }}
            width={50}
          />
          <Bar dataKey="volume" radius={[2, 2, 0, 0]}>
            {candles.map((c, i) => (
              <Cell
                key={i}
                fill={c.close >= c.open ? "var(--chart-1)" : "var(--destructive)"}
                fillOpacity={0.6}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
